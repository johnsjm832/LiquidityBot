"""Exploratory TAO-USD pattern diagnostic. This is not a forward fill replay."""
from statistics import fmean, median
from pathlib import Path
from crypto_screen import START, SPLIT, END, BAR, DAY, candles, bp
from flex import reclaim


def study(data, start, end):
    times = [t for t in range(start+6*BAR,end-4*BAR,BAR)
             if all(t+i*BAR in data for i in range(-6,5))]
    returns = {t:bp(data[t].o,data[t+4*BAR].o) for t in times}
    events, control = [], []
    next_time = start
    for t in times:
        if t<next_time or not reclaim([data[t+i*BAR] for i in range(-6,0)]):
            continue
        peers = [v for k,v in returns.items() if k!=t and (k-t)%DAY==0]
        if peers:
            events.append(returns[t])
            control.append(fmean(peers))
            next_time = t+4*BAR
    if not events:
        return dict(n=0)
    return dict(n=len(events), gross_bp=fmean(events), control_bp=fmean(control),
                median_bp=median(events), net20_bp=fmean(events)-20)


if __name__=='__main__':
    data = candles(Path('data/build17/TAO-USD.csv'), START, END, BAR)
    for start,end in ((START,SPLIT),(SPLIT,END)):
        print(study(data,start,end))
