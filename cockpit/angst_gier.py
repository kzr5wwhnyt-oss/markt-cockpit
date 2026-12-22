"""Angst-&-Gier-Index (0 = extreme Angst, 100 = extreme Gier) – berechnet aus Marktdaten, keine KI-Schätzung.

Sechs Bausteine. Jeder wird bewertet, indem der heutige Wert mit den letzten 252 Handelstagen (ca. 1 Jahr) desselben Bausteins
verglichen wird (Perzentil-Rang 0–100). Der Index ist der Durchschnitt der verfügbaren Bausteine.

1. Kursdynamik     S&P 500 gegenüber seinem 125-Tage-Durchschnitt               hoch = Gier
2. Nervosität      VIX gegenüber seinem 50-Tage-Durchschnitt                     hoch = Angst (umgekehrt)
3. Marktbreite     Anteil der 50 größten US-Werte über ihrer 50-Tage-Linie       hoch = Gier
4. Hochs/Tiefs     Anteil nahe 52-Wochen-Hoch minus Anteil nahe 52-Wochen-Tief    hoch = Gier
5. Sichere Häfen   20-Tage-Rendite S&P 500 minus 20-Tage-Rendite US-Staatsanleihen (IEF)  hoch = Gier
6. Ramschanleihen  Risikoaufschlag US-Hochzinsanleihen (FRED BAMLH0A0HYM2)       hoch = Angst (umgekehrt)

Schreibt out/angstgier.json. Quellen: Yahoo Finance, FRED.
"""
import io, json, os
from datetime import datetime, timezone

import pandas as pd
import requests
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
FENSTER = 252
ZONEN = [(25, "Extreme Angst"), (45, "Angst"), (55, "Neutral"), (75, "Gier"), (101, "Extreme Gier")]


def zone(w):
    return next(n for g, n in ZONEN if w < g)


def fred(sid, start):
    key = os.getenv("FRED_API_KEY")
    if key:
        from fredapi import Fred
        return Fred(api_key=key).get_series(sid, observation_start=start).dropna()
    t = requests.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}", timeout=30).text
    df = pd.read_csv(io.StringIO(t), index_col=0, parse_dates=True)
    return pd.to_numeric(df.iloc[:, 0], errors="coerce").dropna()


def rang(s, umgekehrt=False):
    """Perzentil-Rang des jeweiligen Tageswerts innerhalb der vorangehenden 252 Handelstage (0–100)."""
    r = s.rolling(FENSTER, min_periods=150).apply(lambda w: (w[:-1] < w[-1]).mean() * 100 + (w[:-1] == w[-1]).mean() * 50, raw=True)
    return 100 - r if umgekehrt else r


def main():
    tk = [r["ticker"] for r in json.load(open(os.path.join(OUT, "signale.json")))["rows"]]
    raw = yf.download(["^GSPC", "^VIX", "IEF"] + tk, period="3y", auto_adjust=True, progress=False)["Close"]
    jetzt = datetime.now(timezone.utc)
    if jetzt.hour * 60 + jetzt.minute < 21 * 60 + 15:  # US-Börse noch offen: nur abgeschlossene Handelstage verwenden
        raw = raw[raw.index.date < jetzt.date()]
    spx, vix, ief = raw["^GSPC"].dropna(), raw["^VIX"].dropna(), raw["IEF"].dropna()
    aktien = raw[[t for t in tk if t in raw.columns]].loc[spx.index].ffill(limit=3)
    n = aktien.notna().sum(axis=1).replace(0, pd.NA)

    B = {}
    B["dynamik"] = ("Kursdynamik", "S&P 500 gegenüber 125-Tage-Durchschnitt", "%", (spx / spx.rolling(125).mean() - 1) * 100, False)
    B["nervositaet"] = ("Nervosität", "VIX gegenüber 50-Tage-Durchschnitt", "%", (vix / vix.rolling(50).mean() - 1) * 100, True)
    B["breite"] = ("Marktbreite", "Anteil der 50 größten US-Werte über ihrer 50-Tage-Linie", "%",
                   (aktien > aktien.rolling(50).mean()).sum(axis=1) / n * 100, False)
    hoch, tief = aktien.rolling(FENSTER, min_periods=200).max(), aktien.rolling(FENSTER, min_periods=200).min()
    B["hochs"] = ("Hochs/Tiefs", "Anteil nahe 52-Wochen-Hoch minus nahe 52-Wochen-Tief (je 5 %)", "Pp.",
                  ((aktien >= hoch * 0.95).sum(axis=1) - (aktien <= tief * 1.05).sum(axis=1)) / n * 100, False)
    B["haefen"] = ("Sichere Häfen", "20-Tage-Rendite S&P 500 minus US-Staatsanleihen (IEF)", "Pp.",
                   (spx.pct_change(20) - ief.reindex(spx.index).ffill().pct_change(20)) * 100, False)
    try:
        hy = fred("BAMLH0A0HYM2", (spx.index[0]).strftime("%Y-%m-%d")).reindex(spx.index).ffill()
        B["ramsch"] = ("Ramschanleihen", "Risikoaufschlag US-Hochzinsanleihen", "%-Pkt.", hy, True)
    except Exception as e:
        print(f"::warning::Angst & Gier: FRED Hochzins-Aufschlag fehlt ({str(e)[:80]})")

    scores = pd.DataFrame({k: rang(v[3].astype(float), v[4]) for k, v in B.items()}).loc[spx.index]
    index = scores.mean(axis=1, skipna=True).dropna()
    heute = index.index[-1]

    def am(tage):
        ziel = heute - pd.Timedelta(days=tage)
        s = index[index.index <= ziel]
        return {"datum": s.index[-1].strftime("%Y-%m-%d"), "wert": round(float(s.iloc[-1]))} if len(s) else None

    komp = []
    for k, (name, was, einheit, ser, umg) in B.items():
        s = scores[k].dropna()
        if not len(s) or s.index[-1] < heute - pd.Timedelta(days=7):
            continue
        komp.append({"id": k, "name": name, "was": was, "einheit": einheit, "roh": round(float(ser.loc[:heute].dropna().iloc[-1]), 2),
                     "score": round(float(s.iloc[-1])), "zone": zone(float(s.iloc[-1])), "umgekehrt": umg})
    w = round(float(index.iloc[-1]))
    res = {"stand": datetime.now(timezone.utc).isoformat(timespec="minutes"), "datum": heute.strftime("%Y-%m-%d"), "wert": w, "zone": zone(w),
           "vergleich": {"vortag": am(1), "vorwoche": am(7), "vormonat": am(30), "vorjahr": am(365)},
           "komponenten": komp, "verlauf": [[d.strftime("%Y-%m-%d"), round(float(v))] for d, v in index.iloc[-260:].items()],
           "methode": "Durchschnitt aus bis zu 6 Bausteinen; jeder Baustein = Rang des heutigen Werts unter den letzten 252 Handelstagen (0–100)",
           "quellen": "Yahoo Finance (S&P 500, VIX, IEF, 50 größte US-Werte), FRED (ICE BofA US High Yield Spread)"}
    # Wetterkarte (Radar): typische Tagesschwankung je Messpunkt = Standardabweichung der Tagesveränderung der letzten 20 Handelstage, in %
    try:
        W = ["^GSPC", "^NDX", "^GDAXI", "^N225", "^TNX", "EURUSD=X", "CL=F", "BTC-USD"]
        wp = yf.download(W, period="3mo", auto_adjust=True, progress=False)["Close"]
        res["sigma20"] = {t: round(float(wp[t].dropna().pct_change().iloc[-20:].std() * 100), 3) for t in W if t in wp and wp[t].dropna().size > 21}
        res["vix"] = round(float(vix.iloc[-1]), 2)
    except Exception as e:
        print(f"::warning::Wetterkarte: Schwankungen fehlen ({str(e)[:80]})")
    with open(os.path.join(OUT, "angstgier.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    print(f"Angst & Gier: {w} ({zone(w)}) · " + ", ".join(f"{c['name']} {c['score']}" for c in komp))


if __name__ == "__main__":
    main()
