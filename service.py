"""Authenticated observation journal, no trading endpoints."""
import journal
import base64, hmac, time, threading
from contextlib import closing
from btc_stream import PRODUCTS, Ticker, stream
from crypto_history import coverage
from archive_worker import supervise
import paper
import telemetry
from monitor import collect, readiness
from datetime import datetime
from sessions import NY
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def snapshot():
    data = json.loads(Path(__file__).with_name('adaptive_results.json').read_text())
    rows = []
    for symbol in ('QQQ', 'SPY', 'BTC'):
        item = data[symbol]
        rows.append(f"<tr><th>{symbol}</th><td>{item['original/R']:+.2f}R</td>"
                    f"<td>{item['adaptive/R']:+.2f}R</td><td>{item['adaptive/n']:d}</td></tr>")
    return ("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>LiquidityBot | Research</title><style>
body{background:#101b26;color:#edf5fa;font:16px system-ui;margin:8vh auto;padding:1rem;max-width:46rem}
small{color:#68e2c0;letter-spacing:.12em}table{width:100%;border-collapse:collapse}
td,th{text-align:right;border-bottom:1px solid #365064;padding:1em .25em}
th:first-child{text-align:left}p{color:#b7c9db;line-height:1.6}
</style><small>LIQUIDITYBOT / BUILD 15</small><h1>Strategy comparison</h1>
<p>September 2025 – May 2026 · Historical benchmark · Independent accounts<br>Original simulation timing. No broker orders.</p>
<table><thead><tr><th>Asset</th><th>Original</th><th>Adaptive</th><th>Adaptive trades</th></tr></thead>
<tbody>""" + ''.join(rows) + """</tbody></table>
<p>Net results in units of initial trade risk (R). Both strategies use the same eligible
mornings per asset. No adaptive strategy qualified for trading.</p></html>""").encode()


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body=b'', mime='application/json'):
        self.send_response(code)
        if code==401:
            self.send_header('WWW-Authenticate','Basic realm="LiquidityBot"')
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        if self.command!='HEAD':
            self.wfile.write(body)

    def authorized(self):
        auth = self.headers.get('Authorization','').encode()
        return hmac.compare_digest(auth,self.server.auth)

    def do_GET(self):
        if self.path=='/healthz':
            if time.time()-self.server.heartbeat['at'] > 180:
                return self.reply(503,b'{"status":"stale"}')
            return self.reply(200,b'{"status":"ok"}')
        if not self.authorized():
            return self.reply(401)
        route, _, query = self.path.partition('?')
        if route == '/paper':
            try:
                with closing(journal.connect(self.server.db)) as db:
                    info = paper.report(db, query, time.time(), self.server.paper_beat['at'], self.server.research_beat)
                return self.reply(200, json.dumps(info, allow_nan=False).encode())
            except ValueError:
                return self.reply(400)
            except journal.ERRORS:
                return self.reply(503)
        if self.path=='/markets':
            now = time.time()
            return self.reply(200,json.dumps({k:t.snapshot(now) for k,t in self.server.tickers.items()}).encode())
        if self.path=='/btc':
            return self.reply(200,json.dumps(self.server.tickers["BTC-USD"].snapshot(time.time())).encode())
        if self.path=='/':
            return self.reply(200,self.server.page,'text/html; charset=utf-8')
        if self.path in ('/journal','/readyz'):
            try:
                with closing(journal.connect(self.server.db)) as db:
                    counts = coverage(db,time.time())
                    rows = {k:json.loads(v) for k,v in db.execute(
                        'SELECT id,payload FROM sessions ORDER BY id DESC LIMIT 120')}
                    if self.path=='/journal':
                        for key,stamp,body in db.execute('SELECT id,stamp,body FROM notes ORDER BY rowid DESC LIMIT 500'):
                            if key in rows:
                                rows[key].setdefault('notes',[]).append([stamp,body])
            except (*journal.ERRORS, ValueError):
                return self.reply(503,b'{"ready":false,"problems":["Journal unavailable"]}')
            counts = {k:v for k,v in counts.items() if k in PRODUCTS}
            status = self.server.status.copy()
            check = readiness(status,rows,self.server.heartbeat['at'],datetime.now(NY))
            for product,ticker in self.server.tickers.items():
                if not ticker.snapshot(time.time())['live']:
                    check['problems'].append(product+' ticker stale or connecting')
                if time.time()-(counts.get(product,{}).get('last') or 0)>720:
                    check['problems'].append(product+' candles stale or loading')
            if time.time()-self.server.paper_beat['at'] > 30:
                check['problems'].append('Paper simulation stale')
            check['ready'] = not check['problems']
            if self.path=='/readyz':
                return self.reply(200 if check['ready'] else 503,json.dumps(check).encode())
            return self.reply(200,json.dumps(dict(rows=rows,status=status,health=check,coverage=counts,ops=self.server.ops)).encode())
        self.reply(404)

    do_HEAD = do_GET

    def do_POST(self):
        if not self.authorized():
            return self.reply(401)
        if self.path!='/note' or self.headers.get('X-Journal')!='1':
            return self.reply(403)
        try:
            size = int(self.headers.get('Content-Length','0'))
            if not 0<size<=4096:
                return self.reply(400)
            item = json.loads(self.rfile.read(size))
            key, body = item['key'], item['body'].strip()
            if not isinstance(key,str) or not 0<len(body)<=500:
                return self.reply(400)
        except (ValueError,KeyError,AttributeError,TypeError):
            return self.reply(400)
        with closing(journal.connect(self.server.db)) as db, db:
            if not db.execute('SELECT 1 FROM sessions WHERE id=?',(key,)).fetchone():
                return self.reply(404)
            db.execute('INSERT INTO notes(id,stamp,body) VALUES (?,?,?)',(key,int(time.time()),body))
        self.reply(201,b'{}')


def server(port,path,password):
    if len(password)<16:
        raise ValueError('Set DASHBOARD_PASSWORD of 16+ characters')
    if not isinstance(path, journal.Postgres):
        with closing(journal.connect(path)) as db:
            db.execute('PRAGMA journal_mode=WAL').fetchone()
            journal.initialize(db)
    app = ThreadingHTTPServer(('0.0.0.0',port),Handler)
    app.tickers = {p:Ticker(p) for p in PRODUCTS}
    app.auth = b'Basic '+base64.b64encode(('research:'+password).encode())
    app.db, app.status = path, {}
    app.ops = None
    app.ws_beats = {}
    app.research_beat = {}
    app.paper_beat = {'at':0}
    app.archive_beat = {'at':int(time.time())}
    app.heartbeat = {'at':int(time.time())}
    app.page = snapshot().replace(b'</html>',b'').replace(b'<small>',Path(__file__).with_name(
        'dashboard.html').read_bytes()+b'<small>',1)+b'</html>'
    app.page = app.page.replace(b'<!--paper-->', Path(__file__).with_name('paper.html').read_bytes())
    return app


if __name__=='__main__':
    if not os.path.ismount('/data'):
        raise RuntimeError('Journal volume missing')
    if os.getuid()==0:
        os.chown('/data',65532,65532)
        os.setgroups([])
        os.setgid(65532)
        os.setuid(65532)
    try:
        target = journal.select('/data/research.db')
    except Exception as exc:
        telemetry.emit('lb_startup_failed',level='error',error=type(exc).__name__,
                       sqlstate=getattr(exc,'sqlstate',None))
        raise SystemExit(1) from None
    with server(int(os.getenv('PORT','8080')),target,os.environ['DASHBOARD_PASSWORD']) as app:
        if os.getenv('LB_JOURNAL') == 'validate':
            threading.Thread(target=journal.rehearse,args=(app.db,),daemon=True).start()
        threading.Thread(target=collect,args=(app.db,app.status,app.heartbeat),daemon=True).start()
        threading.Thread(target=stream,args=(app.db,app.tickers,app.ws_beats),daemon=True).start()
        threading.Thread(target=supervise,args=(app.db,app.archive_beat),daemon=True).start()
        threading.Thread(target=paper.run,args=(app.db,app.paper_beat),daemon=True).start()
        threading.Thread(target=paper.run_research,args=(app.db,app.research_beat),daemon=True).start()
        threading.Thread(target=telemetry.watch,args=(app,),daemon=True).start()
        print('Authenticated journal ready')
        app.serve_forever()
