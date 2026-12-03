"""Holt aktuelle Kurse für alle Werte aus tickers.json und schreibt live.json (läuft in GitHub Actions)."""
import json
from datetime import datetime, timezone

import yfinance as yf

T = json.load(open("tickers.json"))
df = yf.download(T, period="5d", interval="1d", group_by="ticker", threads=True, progress=False, auto_adjust=False)
q = {}
for t in T:
    try:
        c = df[t]["Close"].dropna()
    except KeyError:
        continue
    if len(c) < 2:
        continue
    last, prev = float(c.iloc[-1]), float(c.iloc[-2])
    q[t] = [round(last, 6), round((last / prev - 1) * 100, 4), c.index[-1].strftime("%Y-%m-%d"), round(prev, 6)]
json.dump({"stand": datetime.now(timezone.utc).isoformat(timespec="seconds"), "anzahl": len(q), "q": q}, open("live.json", "w"))
print(f"{len(q)} von {len(T)} Kursen")
