"""Read-only operational diagnostics outside the paper decision worker."""
import journal
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import time

from btc_stream import PRODUCTS
import paper
import timing


def decisions(db, now, book):
    """One hour of due pair windows. Count every bar/pair once, even on retries."""
    interval = paper.interval(book)
    pairs = paper.products_for(book)
    end = int((now - paper.GRACE) // interval) * interval
    regime_field, seen_field, at_field, version_field = journal.fields(db)
    rows = db.execute(f"""SELECT bar,pair,state,{regime_field},{seen_field}
        FROM {book} WHERE bar>? AND bar<=? AND {version_field}=?""",
        (end-3600,end,timing.VERSION))
    delays, waits = [], []
    count = missed = gaps = 0
    for bar,pair,state,regime,seen in rows:
        if pair not in pairs:
            continue
        count += 1
        if regime is not None:
            delays.append((timing.timestamp(seen)-bar)*1000)
        if state=='missed window':
            missed += 1
            if seen is not None:
                waits.append(timing.timestamp(seen)-bar)
        gaps += state=='data gap'
    times = timing.distribution(delays)
    return dict(event='lb_latency', max_missed_delay_s=round(max(waits),3) if waits else None, book=book, samples=times['n'], median_ms=times['median'],
                p95_ms=times['p95'], p99_ms=times['p99'],
                missed=missed, data_gaps=gaps, absent=len(pairs)*(3600//interval)-count)


def candles(db, now):
    # Allow 15 s for heartbeats. The archive can repair a gap after this sample.
    end = int((now-15)//60)*60
    bounds = (end-900, end)
    counts = dict(db.execute('''SELECT product,count(*) FROM crypto_minutes
        WHERE stamp>=? AND stamp<? AND v>0 GROUP BY product''', bounds))
    audit = {p: (n,g,e,r) for p,n,g,e,r in db.execute('''SELECT product,count(*),
        count(*) FILTER (WHERE status='gap'),count(*) FILTER (WHERE status='empty'),
        count(*) FILTER (WHERE status IN ('repaired','corrected'))
        FROM minute_audit WHERE stamp>=? AND stamp<? GROUP BY product''', bounds)}
    for pair in PRODUCTS:
        n, gaps, empty, repairs = audit.get(pair, (0,0,0,0))
        yield dict(event='lb_candles', pair=pair, missing=15-counts.get(pair,0),
                   unaudited=15-n, gaps=gaps, empty=empty, repairs=repairs)


def position_health(db, now, limit=120):
    """A quiet market or a stuck worker can leave an exit without a recent bid."""
    stalled, counts = {}, {}
    def check(label, row):
        last = row.get('last',row.get('at'))
        if last is not None and now-last>limit:
            key = label+' '+row['pair']
            stalled[key] = max(stalled.get(key,0),int(now-last))

    for book in paper.BOOKS + paper.challengers.BOOKS:
        rows = paper.records(db, "state='open'", book=book)
        counts[book] = len(rows)
        for row in rows:
            check(book,row)
    for payload, in db.execute("SELECT payload FROM exit_trials WHERE done=0"):
        check('Build 24',json.loads(payload))
    return stalled, counts


def window(db, now):
    """Check one settled minute. Quiet pairs can have valid empty stream audits."""
    close = int((now-15)//60)*60
    audited = {pair for pair, status in db.execute(
        'SELECT product,status FROM minute_audit WHERE stamp=?', (close-60,))
        if status in ('stream','confirmed','corrected','empty')}
    done = {r['pair'] for r in paper.records(db, 'bar=?', (close,), 'paper20')
            if r.get('version') == timing.VERSION and 'regime' in r}
    return dict(close=close, stream_missing=sorted(set(PRODUCTS)-audited),
                decision_missing=sorted(set(timing.COMMON)-done))


def startup(health, started):
    """Wait for a whole post-start minute. Keep older rolling issues separate."""
    check = health['window']
    if check['close']-60 <= started or health['warming']:
        return None
    problems = []
    if check['stream_missing']:
        problems.append('Incomplete stream audit')
    if check['decision_missing']:
        problems.append('Incomplete Build 20 decisions')
    return dict(commit=os.getenv('RAILWAY_GIT_COMMIT_SHA','')[:12] or 'unknown',
                started=int(started), at=health['at'], status='degraded' if problems or health['alerts'] else 'healthy',
                stream_total=len(PRODUCTS), decision_total=len(timing.COMMON),
                warnings=health['alerts'],
                issues=problems, ws_age_s=health['ws_age_s'], free_mb=health['free_mb'], **check)


def evidence(issue, health, metrics):
    """Attach measurements to each warning without inferring its cause."""
    for label,age in health.get('stalled',{}).items():
        if issue.startswith(label+' '):
            return dict(last_quote_age_s=age)
    for row in metrics:
        label = row.get('book') or row.get('pair')
        if label and issue.startswith(label+' '):
            return {k:v for k,v in row.items() if k!='event'}
    return {k:health[k] for k in ('error','ws_age_s','stale_pairs','paper_age_s',
                                  'collector_age_s','archive_age_s','cleanup_error','db_mb','free_mb') if k in health}


def sample(app, now, started):
    pg = isinstance(app.db,journal.Postgres)
    path = app.db.path if pg else Path(app.db).resolve()
    disk = shutil.disk_usage(path.parent)
    if not pg:
        size = path.stat().st_size
        try:
            size += Path(str(path)+'-wal').stat().st_size
        except FileNotFoundError:
            pass
    alerts = []
    ages = {p:max(0, int(now-app.ws_beats.get(p, started))) for p in PRODUCTS}
    age = max(ages.values())
    if age >= 90:
        alerts.append('WebSocket heartbeat stale')
    if now-started >= 30 and now-app.paper_beat['at'] > 30:
        alerts.append('Paper worker stale')
    archive = getattr(app,'archive_beat',{}).copy()
    archive_age = int(max(0,now-archive.get('at',started)))
    if now-started>=180 and archive_age>180:
        alerts.append('Archive worker stale')
    if archive.get('cleanup_error'):
        alerts.append('Archive cleanup failed')
    if now-app.heartbeat['at'] > 180:
        alerts.append('Collector stale')
    if app.status.get('Backup','').startswith('Failed'):
        alerts.append('Snapshot failed')
    if disk.free <= .2*disk.total:
        alerts.append('Volume at least 80% full')
    with closing(journal.connect(app.db, readonly=True, timeout=1)) as db:
        if pg:
            size = db.execute("SELECT pg_database_size(current_database())").fetchone()[0]
            db.execute('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY')
        if disk.free < size*1.1:
            alerts.append('Low snapshot headroom')
        books = [decisions(db, now, b) for b in paper.BOOKS]
        research = []
        if hasattr(app,'research_beat'):
            for book in paper.challengers.BOOKS:
                metric = decisions(db,now,book)
                metric['worker_age_s'] = max(0,int(now-app.research_beat.get(book,started)))
                research.append(metric)
                if metric['worker_age_s'] > 30:
                    alerts.append(book+' worker stale')
            if now-started>150 and now-app.research_beat.get('marks',started)>150:
                alerts.append('Benchmark sampling stale')
        feeds = list(candles(db, now))
        check = window(db, now)
        stalled, positions = position_health(db, now)
    for label in stalled:
        item = 'unfinished trial' if label.startswith('Build 24 ') else 'open position'
        alerts.append(f'{label} {item} without a recent quote')
    for b in books:
        if b['missed'] + b['absent'] >= 2:
            alerts.append(b['book']+' missed or absent decisions')
        if b['samples'] >= 10 and b['p95_ms'] >= 4000:
            alerts.append(b['book']+' p95 near deadline')
    for f in feeds:
        pair = f['pair']
        f['rest_age_s'] = int(max(0,now-archive.get(pair,started)))
        if now-started>180 and f['rest_age_s']>180:
            alerts.append(pair+' archive refresh stale')
        if f['gaps'] + f['unaudited'] >= 3:
            alerts.append(f['pair']+' stream gaps')
    warming = len(app.ws_beats)<len(PRODUCTS) and now-started<90
    return dict(event='lb_health', at=int(now), warming=warming, alerts=alerts, active=len(alerts),
                backend='postgres' if pg else 'sqlite',db_mb=round(size/1e6,2), free_mb=round(disk.free/1e6,2),
                ws_age_s=age, stale_pairs=[p for p,a in ages.items() if a>=90],
                paper_age_s=int(max(0, now-(app.paper_beat['at'] or started))),
                archive_age_s=archive_age,cleanup_error=archive.get('cleanup_error'),stalled=stalled,open_positions=positions,
                collector_age_s=int(max(0, now-app.heartbeat['at'])),
                window=check), books+research+feeds


def emit(event, level='info', **fields):
    message = event + (' · '+fields['issue'] if 'issue' in fields else '')
    if event == 'lb_deployment':
        message += ' · '+fields['commit']+' · '+fields['status']
    print(json.dumps(dict(message=message, event=event, level=level, **fields),
                     allow_nan=False), flush=True)


def poll(app, now, started):
    last = app.ops or {}
    previous = last.get('alerts', [])
    metrics = []
    try:
        health, metrics = sample(app, now, started)
        for row in metrics:
            emit(**row)
    except Exception as exc:
        # A failed read cannot clear a previously active alarm.
        alerts = sorted(set(previous) | {'Telemetry unavailable'})
        health = dict(event='lb_health', at=int(now), alerts=alerts, active=len(alerts),
                      error=getattr(exc,'sqlite_errorname',type(exc).__name__))
    report = last.get('startup')
    if report is None and 'window' in health:
        report = startup(health, started)
        if report:
            emit('lb_deployment', level='warn' if report['status']=='degraded' else 'info', **report)
    app.ops = dict(health, startup=report)
    emit(**health)
    for alert in sorted(set(health['alerts']) - set(previous)):
        emit('lb_alert', level='error', issue=alert, evidence=evidence(alert,health,metrics))
    for alert in sorted(set(previous) - set(health['alerts'])):
        emit('lb_recovery', issue=alert)


def watch(app):
    started = time.time()
    while True:
        # Offset from both the decision deadline and the 15-second entry window.
        time.sleep((20-time.time()) % 60 or 60)
        poll(app, time.time(), started)
