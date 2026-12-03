"""Markt-Cockpit: Long & Short – tägliche Datenaufbereitung.

Holt Makro- (FRED), Kurs-/Bewertungs- (yfinance), SEC- (edgartools) und News-Daten
(GoogleNews, Fallback Yahoo) und schreibt pro Datensatz eine JSON-Datei {rows, meta}
nach ./out/. Die Empfehlungstexte entstehen regelbasiert aus den Zahlen (siehe unten).
"""
import io, json, math, os, re, ssl, sys, warnings
from datetime import datetime, timezone

import certifi
import numpy as np
import pandas as pd
import requests
import yfinance as yf

warnings.filterwarnings("ignore")
ssl._create_default_https_context = lambda *a, **k: ssl.create_default_context(cafile=certifi.where())

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
NOW = datetime.now(timezone.utc)
TODAY = pd.Timestamp(NOW.date())
CODE = open(os.path.abspath(__file__), encoding="utf-8").read()

UNIVERSE = """AAPL MSFT NVDA AMZN GOOGL META AVGO TSLA BRK-B LLY JPM V WMT ORCL MA XOM UNH COST
NFLX HD PG JNJ ABBV BAC KO PLTR AMD CRM CVX TMUS CSCO WFC IBM MRK PM ABT GE LIN MS
GS AXP MCD DIS INTU NOW PEP T TMO ISRG RTX CAT UBER VZ QCOM BKNG ADBE TXN SPGI AMGN
BLK PGR SCHW C BSX NEE HON LOW PFE DHR UNP GILD ETN ANET AMAT MU LRCX KLAC APH SYK
ADP PANW CRWD DE MDT COP TJX BX KKR SBUX MO VRTX CMCSA LMT APP ADI INTC SO""".split()


def clean(v):
    if v is None or v is pd.NaT or (np.isscalar(v) and not isinstance(v, str) and pd.isna(v)):
        return None
    if isinstance(v, (np.floating, float)):
        return None if (math.isnan(v) or math.isinf(v)) else round(float(v), 4)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, (pd.Timestamp, datetime)):
        return v.strftime("%Y-%m-%d")
    return v


def write(name, rows, inputs):
    rows = [{k: clean(v) for k, v in r.items()} for r in rows]
    meta = [{"label": "build_data.py", "value": CODE, "type": "code", "lang": "python"},
            {"label": "Input", "value": inputs},
            {"label": "Erstellt", "value": NOW.strftime("%Y-%m-%d %H:%M UTC")}]
    with open(os.path.join(OUT, f"{name}.json"), "w", encoding="utf-8") as f:
        json.dump({"rows": rows, "meta": meta}, f, ensure_ascii=False)
    print(f"{name}: {len(rows)} Zeilen")


# ------------------------------------------------------------------ Makro
def fred(series_id, start="2024-01-01"):
    key = os.getenv("FRED_API_KEY")
    if key:
        from fredapi import Fred
        s = Fred(api_key=key).get_series(series_id, observation_start=start)
    else:  # öffentlicher CSV-Export, wenn kein API-Key gesetzt ist
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={start}"
        df = pd.read_csv(io.StringIO(requests.get(url, timeout=30).text), index_col=0, parse_dates=True)
        s = pd.to_numeric(df.iloc[:, 0], errors="coerce")
    return s.dropna()


ff, dgs10, dgs2 = fred("FEDFUNDS"), fred("DGS10"), fred("DGS2")
idx = yf.download(["^GSPC", "^NDX", "^VIX"], period="2y", auto_adjust=True, progress=False)["Close"].dropna(how="all")
spx, ndx, vix = idx["^GSPC"].dropna(), idx["^NDX"].dropna(), idx["^VIX"].dropna()


def at_or_before(s, ts):
    return s.loc[:ts].iloc[-1]


m3 = TODAY - pd.DateOffset(months=3)
ff6 = at_or_before(ff, ff.index[-1] - pd.DateOffset(months=6))  # Leitzins vor 6 Monaten (per Datum, nicht per Zeile)
m1 = TODAY - pd.DateOffset(months=1)
spx50, spx200 = spx.rolling(50).mean(), spx.rolling(200).mean()

markt = [
    {"id": "spx", "kennzahl": "S&P 500", "wert": spx.iloc[-1], "einheit": "Pkt",
     "veraenderung": (spx.iloc[-1] / at_or_before(spx, m3) - 1) * 100, "vergleich": "3 Monate", "change_unit": "%",
     "gut_fuer": "long" if spx.iloc[-1] > at_or_before(spx, m3) else "short", "stand": spx.index[-1]},
    {"id": "ndx", "kennzahl": "Nasdaq 100", "wert": ndx.iloc[-1], "einheit": "Pkt",
     "veraenderung": (ndx.iloc[-1] / at_or_before(ndx, m3) - 1) * 100, "vergleich": "3 Monate", "change_unit": "%",
     "gut_fuer": "long" if ndx.iloc[-1] > at_or_before(ndx, m3) else "short", "stand": ndx.index[-1]},
    {"id": "vix", "kennzahl": "VIX", "wert": vix.iloc[-1], "einheit": "",
     "veraenderung": vix.iloc[-1] - vix.loc[m3:].mean(), "vergleich": "vs. Ø 3 Monate", "change_unit": "Pkt",
     "gut_fuer": "short" if vix.iloc[-1] > vix.loc[m3:].mean() else "long", "stand": vix.index[-1]},
    {"id": "fedfunds", "kennzahl": "Leitzins (Fed Funds)", "wert": ff.iloc[-1], "einheit": "%",
     "veraenderung": (ff.iloc[-1] - ff6) * 100, "vergleich": "6 Monate", "change_unit": "bp",
     "gut_fuer": "short" if ff.iloc[-1] > ff6 else "long", "stand": ff.index[-1]},
    {"id": "dgs10", "kennzahl": "10J-Rendite", "wert": dgs10.iloc[-1], "einheit": "%",
     "veraenderung": (dgs10.iloc[-1] - at_or_before(dgs10, m3)) * 100, "vergleich": "3 Monate", "change_unit": "bp",
     "gut_fuer": "short" if dgs10.iloc[-1] > at_or_before(dgs10, m3) else "long", "stand": dgs10.index[-1]},
    {"id": "spread", "kennzahl": "Zinskurve 10J–2J", "wert": dgs10.iloc[-1] - dgs2.iloc[-1], "einheit": "%-Pkt",
     "veraenderung": ((dgs10.iloc[-1] - dgs2.iloc[-1]) - (at_or_before(dgs10, m3) - at_or_before(dgs2, m3))) * 100,
     "vergleich": "3 Monate", "change_unit": "bp", "gut_fuer": "neutral", "stand": dgs10.index[-1]},
]

# Regime: +1 je Long-Signal, −1 je Short-Signal
signals = {
    "S&P 500 über 200-Tage-Linie": spx.iloc[-1] > spx200.iloc[-1],
    "S&P 500 über 50-Tage-Linie": spx.iloc[-1] > spx50.iloc[-1],
    "S&P 500 3M-Trend positiv": spx.iloc[-1] > at_or_before(spx, m3),
    "VIX unter 20": vix.iloc[-1] < 20,
    "10J-Rendite fällt (3M)": dgs10.iloc[-1] < at_or_before(dgs10, m3),
    "Leitzins sinkt (6M)": ff.iloc[-1] < ff6,
}
regime_pts = sum(1 if v else -1 for v in signals.values())
regime = ("Long-freundlich" if regime_pts >= 3 else "eher Long-freundlich" if regime_pts >= 1
          else "eher Short-freundlich" if regime_pts >= -2 else "Short-freundlich")
regime_rows = [{"signal": k, "erfuellt": bool(v), "richtung": "long" if v else "short"} for k, v in signals.items()]

sp = pd.DataFrame({"spx": spx, "sma50": spx50, "sma200": spx200, "vix": vix}).dropna(subset=["spx"]).loc[TODAY - pd.DateOffset(years=1):]
spx_rows = [{"datum": d, "spx": r.spx, "sma50": r.sma50, "sma200": r.sma200, "vix": r.vix} for d, r in sp.iterrows()]

# ------------------------------------------------------------------ Screening Top 50
def info_row(t):
    try:
        i = yf.Ticker(t).info
    except Exception:
        return {"ticker": t}
    return {"ticker": t, "name": i.get("shortName"), "sector": i.get("sector"), "market_cap": i.get("marketCap"),
            "forward_pe": i.get("forwardPE"), "ps_ttm": i.get("priceToSalesTrailing12Months"), "beta": i.get("beta"),
            "short_pct_float": i.get("shortPercentOfFloat"), "days_to_cover": i.get("shortRatio"),
            "earnings_ts": i.get("earningsTimestamp")}


info = pd.DataFrame([info_row(t) for t in UNIVERSE]).dropna(subset=["market_cap"])
top = info.nlargest(50, "market_cap").copy()
tick = top.ticker.tolist()
px = yf.download(tick, period="2y", auto_adjust=False, progress=False, group_by="ticker")


def tech(t):
    d = px[t].dropna()
    c = d["Close"]
    tr = pd.concat([d.High - d.Low, (d.High - c.shift()).abs(), (d.Low - c.shift()).abs()], axis=1).max(axis=1)
    delta = c.diff()
    rs = delta.clip(lower=0).ewm(alpha=1 / 14).mean() / (-delta.clip(upper=0)).ewm(alpha=1 / 14).mean()
    return {"ticker": t, "price": c.iloc[-1], "sma50": c.rolling(50).mean().iloc[-1],
            "sma200": c.rolling(200).mean().iloc[-1],
            "perf_1m": (c.iloc[-1] / at_or_before(c, m1) - 1) * 100,
            "perf_3m": (c.iloc[-1] / at_or_before(c, m3) - 1) * 100,
            "perf_12m": (c.iloc[-1] / at_or_before(c, TODAY - pd.DateOffset(years=1)) - 1) * 100,
            "atr14": tr.rolling(14).mean().iloc[-1], "rsi14": 100 - 100 / (1 + rs.iloc[-1]),
            "high20": d.High.iloc[-20:].max(), "low20": d.Low.iloc[-20:].min()}


df = top.merge(pd.DataFrame([tech(t) for t in tick]), on="ticker")
df["vs_sma50"] = (df.price / df.sma50 - 1) * 100
df["vs_sma200"] = (df.price / df.sma200 - 1) * 100
df["atr_pct"] = df.atr14 / df.price * 100
for col in ["forward_pe", "ps_ttm"]:
    df[f"{col}_rel"] = df[col] / df.sector.map(info.groupby("sector")[col].median())
df["val_rel"] = df[["forward_pe_rel", "ps_ttm_rel"]].mean(axis=1)
df["squeeze_risk"] = (df.short_pct_float.fillna(0) > 0.05) | (df.days_to_cover.fillna(0) > 5)
ets = pd.to_datetime(df.earnings_ts, unit="s", errors="coerce")
df["next_earnings"] = ets.where(ets >= TODAY - pd.Timedelta(days=1))
df["days_to_earnings"] = (df.next_earnings - TODAY).dt.days

z = lambda x: (x - x.mean()) / x.std()
trend = 0.5 * z(df.vs_sma50) + 0.5 * z(df.vs_sma200)
mom = 0.5 * z(df.perf_1m) + 0.5 * z(df.perf_3m)
val = z(df.val_rel.clip(upper=4).fillna(1))
df["long_score_raw"] = 0.4 * trend + 0.3 * mom - 0.3 * val
df["short_score_raw"] = -0.4 * trend - 0.3 * mom + 0.3 * val - 0.3 * df.squeeze_risk
df["long_ok"] = (df.price > df.sma50) & (df.sma50 > df.sma200) & (df.perf_3m > 0)
df["short_ok"] = (df.price < df.sma50) & (df.price < df.sma200) & (df.perf_1m < 0) & (df.perf_3m < 0)
df["signal"] = np.where(df.long_ok, "Long", np.where(df.short_ok, "Short", "Neutral"))

# ------------------------------------------------------------------ SEC-Fundamentaldaten (nur Picks)
from edgar import Company, set_identity  # noqa: E402
set_identity(os.getenv("EDGAR_IDENTITY", "markt-cockpit research-script research@example.com"))

REV = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"]
NI, OCF = ["NetIncomeLoss"], ["NetCashProvidedByUsedInOperatingActivities"]
CAPEX = ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]


def quarters(f, concepts):
    d = f[f.concept.str.split(":").str[-1].isin(concepts) & (f.period_type == "duration")]
    if d.empty:
        return pd.Series(dtype=float)
    d = d[d.concept == d.sort_values("period_end").concept.iloc[-1]].copy()
    d["start"], d["end"] = pd.to_datetime(d.period_start), pd.to_datetime(d.period_end)
    q = {}
    for start, g in d.drop_duplicates(["start", "end"]).groupby("start"):
        g = g.sort_values("end")
        if not 80 <= (g.end.iloc[0] - start).days <= 100:
            continue
        prev = 0.0
        for _, r in g.iterrows():
            q[r.end] = r.numeric_value - prev
            prev = r.numeric_value
    return pd.Series(q).sort_index()


def kurzname(n):
    """„Walt Disney Company (The)“ → „Walt Disney“: Rechtsform-Zusätze aus Yahoo-Namen entfernen."""
    n = re.sub(r",?\s+(Inc\.?|Corporation|Corp\.?|Incorporated|Company|Co\.|Ltd\.?|plc|N\.V\.|Holdings?|Group|\(The\)|Class [A-C]|New)(?=\s|$|,)", "", str(n or ""))
    n = re.sub(r"\s+(and|&)$", "", re.sub(r"\s+", " ", n).strip(" ,"))
    return n or str(n)


def vorjahresquartal(rev):
    """Umsatz des letzten Quartals vs. gleiches Quartal ein Jahr davor – per Datum (fehlt ein Quartal, wäre iloc[-5] falsch)."""
    if len(rev) < 2:
        return np.nan
    last = rev.index[-1]
    vj = [d for d in rev.index if 340 <= (last - d).days <= 390]
    return (rev.iloc[-1] / rev[vj[-1]] - 1) * 100 if vj and rev[vj[-1]] else np.nan


def fundamentals(t):
    out = {}
    try:
        c = Company(t)
        f = c.get_facts().to_dataframe()
        rev, ni, ocf, capex = (quarters(f, x) for x in (REV, NI, OCF, CAPEX))
        ttm = lambda s: s.iloc[-4:].sum() if len(s) >= 4 else np.nan
        out.update({
            "quartal": rev.index[-1] if len(rev) else None,
            "umsatz_yoy": vorjahresquartal(rev),
            "gewinn_ttm_mrd": ttm(ni) / 1e9, "fcf_ttm_mrd": (ttm(ocf) - ttm(capex)) / 1e9,
        })
        fil = c.get_filings(form="4").filter(date=f"{(TODAY - pd.Timedelta(days=90)).date()}:")
        sells = buys = 0.0
        for fl in list(fil)[:40]:
            try:
                x = fl.obj().to_dataframe()
                sells += x.loc[x.Code == "S", "Value"].fillna(0).sum()
                buys += x.loc[x.Code == "P", "Value"].fillna(0).sum()
            except Exception:
                pass
        out.update({"insider_verkauf_mio": sells / 1e6, "insider_kauf_mio": buys / 1e6})
    except Exception as e:
        print(f"SEC {t}: {e}", file=sys.stderr)
    try:
        b = yf.Ticker(t).quarterly_balance_sheet
        cash = b.loc["Cash Cash Equivalents And Short Term Investments"].iloc[0]
        out["nettoschulden_mrd"] = (b.loc["Total Debt"].iloc[0] - cash) / 1e9
    except Exception:
        out["nettoschulden_mrd"] = np.nan
    return out


# ------------------------------------------------------------------ Picks, These, Score
def de(x, d=1):
    return f"{x:.{d}f}".replace(".", ",")


def fmt(x, d=1):
    return f"{x:+.{d}f}".replace(".", ",")


def build_pick(r, side):
    fu = fundamentals(r.ticker)
    g = fu.get("umsatz_yoy", np.nan)
    fcf = fu.get("fcf_ttm_mrd", np.nan)
    ni = fu.get("gewinn_ttm_mrd", np.nan)
    sells, buys = fu.get("insider_verkauf_mio", 0) or 0, fu.get("insider_kauf_mio", 0) or 0
    dte, ned = r.days_to_earnings, r.next_earnings
    if pd.isna(dte):  # Fallback: Earnings-Kalender von Yahoo
        try:
            ed = (yf.Ticker(r.ticker).calendar or {}).get("Earnings Date") or []
            ed = [pd.Timestamp(x) for x in ed if pd.Timestamp(x) >= TODAY]
            if ed:
                ned, dte = ed[0], (ed[0] - TODAY).days
        except Exception:
            pass
    earn_soon = pd.notna(dte) and dte <= 14
    pts, pro, contra = 5, [], []
    if side == "short":
        pro.append(f"{fmt(r.vs_sma200)} % zur 200-Tage-Linie, {fmt(r.perf_3m)} % in 3 Monaten")
        if r.val_rel > 1.2: pts += 2; pro.append(f"Bewertung {de(r.val_rel, 1)}x Sektor-Median")
        elif r.val_rel > 1: pts += 1
        else: pts -= 1; contra.append(f"Bewertung nur {de(r.val_rel, 1)}x Sektor – nicht mehr teuer")
        if (pd.notna(ni) and ni < 0) or (pd.notna(fcf) and fcf < 0):
            pts += 2; pro.append(f"schwache Substanz (Gewinn 12 Monate {de(ni, 1)} Mrd, Free Cashflow 12 Monate {de(fcf, 1)} Mrd USD)")
        if pd.notna(g) and g < 5: pts += 1; pro.append(f"Quartalsumsatz nur {fmt(g)} % ggü. Vorjahresquartal")
        if pd.notna(g) and g > 25: pts -= 2; contra.append(f"Quartalsumsatz wächst {fmt(g, 0)} % ggü. Vorjahresquartal – Fundament stark")
        if sells > 10 and buys == 0: pts += 1; pro.append(f"Insider verkauften {sells:,.0f} Mio USD (90 T.)".replace(",", "."))
        if buys > 1: pts -= 1; contra.append(f"Insider kaufen ({de(buys, 1)} Mio USD)")
        if r.rsi14 < 30: pts -= 1; contra.append(f"überverkauft (RSI {de(r.rsi14, 0)}) – Erholung wahrscheinlich")
        if r.squeeze_risk: pts -= 2; contra.append("erhöhtes Short-Squeeze-Risiko (Short Interest/Days to Cover)")
        stop, struct = r.price + 2 * r.atr14, r.high20 * 1.01
    else:
        pro.append(f"{fmt(r.vs_sma200)} % über 200-Tage-Linie, {fmt(r.perf_3m)} % in 3 Monaten")
        if r.val_rel < 1: pts += 2; pro.append(f"Bewertung nur {de(r.val_rel, 1)}x Sektor-Median")
        elif r.val_rel < 1.3: pts += 1
        else: pts -= 1; contra.append(f"teuer: {de(r.val_rel, 1)}x Sektor-Median")
        if pd.notna(g) and g > 10 and pd.notna(fcf) and fcf > 0:
            pts += 2; pro.append(f"Quartalsumsatz {fmt(g, 0)} % ggü. Vorjahresquartal, Free Cashflow 12 Monate {de(fcf, 1)} Mrd USD")
        if pd.notna(ni) and ni < 0: pts -= 2; contra.append("Verlust über 12 Monate")
        if buys > 1: pts += 1; pro.append(f"Insider kaufen ({de(buys, 1)} Mio USD)")
        if sells > 50: pts -= 1; contra.append(f"hohe Insider-Verkäufe ({sells:,.0f} Mio USD)".replace(",", "."))
        if r.rsi14 > 72: pts -= 2; contra.append(f"überkauft (RSI {de(r.rsi14, 0)}) – Rücksetzer möglich")
        stop, struct = r.price - 2 * r.atr14, r.low20 * 0.99
    if earn_soon:
        pts -= 2; contra.insert(0, f"Earnings in {int(dte)} Tagen ({ned:%d.%m.}) – Kurssprung möglich")
    if r.atr_pct > 6: pts -= 1; contra.append(f"sehr volatil (ATR {de(r.atr_pct, 1)} % pro Tag)")
    if not contra:
        contra.append("Trendwende des Gesamtmarkts" if side == "short" else "Rückschlag des Gesamtmarkts")
    score = int(max(1, min(10, pts)))
    richtung = "fallen" if side == "short" else "steigen"
    these = f"{kurzname(r['name'])} ({r.ticker}) dürfte weiter {richtung}: " + "; ".join(pro) + "."
    return {"seite": side, "ticker": r.ticker, "name": r["name"], "sektor": r.sector, "kurs": r.price,
            "score": score, "these": these, "gegenargument": contra[0], "weitere_risiken": " · ".join(contra[1:]),
            "stop_atr": stop, "stop_struktur": struct, "stop_abstand_pct": abs(stop / r.price - 1) * 100,
            "atr_pct": r.atr_pct, "beta": r.beta, "rsi14": r.rsi14, "perf_1m": r.perf_1m, "perf_3m": r.perf_3m,
            "vs_sma200": r.vs_sma200, "val_rel": r.val_rel, "short_pct_float": r.short_pct_float,
            "naechste_earnings": ned if pd.notna(ned) else None,
            "tage_bis_earnings": dte if pd.notna(dte) else None, "earnings_warnung": bool(earn_soon),
            "umsatz_yoy": g, "gewinn_ttm_mrd": ni, "fcf_ttm_mrd": fcf,
            "nettoschulden_mrd": fu.get("nettoschulden_mrd"), "insider_verkauf_mio": sells, "insider_kauf_mio": buys,
            "sec_quartal": fu.get("quartal")}


longs = df[df.long_ok].sort_values("long_score_raw", ascending=False).head(3)
shorts = df[df.short_ok].sort_values("short_score_raw", ascending=False).head(3)
picks = [build_pick(r, "long") for _, r in longs.iterrows()] + [build_pick(r, "short") for _, r in shorts.iterrows()]
picks.sort(key=lambda p: (p["seite"], -p["score"]))

# ------------------------------------------------------------------ Empfehlung (regelbasiert)
best = {s: max([p for p in picks if p["seite"] == s], key=lambda p: p["score"], default=None) for s in ("long", "short")}
n_long, n_short = int(df.long_ok.sum()), int(df.short_ok.sum())


def pick_text(p, side):
    if p is None:
        return f"Kein Wert erfüllt heute die {side.capitalize()}-Kriterien – abwarten."
    verb = "Long" if side == "long" else "Short"
    if p["score"] >= 6 and not p["earnings_warnung"]:
        return (f"{verb}-Favorit: {p['ticker']} (Score {p['score']}/10). Stop um "
                f"{de(p['stop_atr'], 2)} USD ({de(p['stop_abstand_pct'], 0)} % entfernt) – Position so klein wählen, "
                f"dass dort höchstens 1 % des Kapitals verloren geht.")
    if p["earnings_warnung"]:
        return (f"{p['ticker']} ist der stärkste {verb}-Kandidat (Score {p['score']}/10), aber die Earnings am "
                f"{pd.Timestamp(p['naechste_earnings']):%d.%m.} machen den Einstieg zum Münzwurf – erst die Reaktion abwarten.")
    return (f"Bester {verb}-Kandidat ist {p['ticker']} mit nur {p['score']}/10 – kein klares Setup, "
            f"heute eher beobachten als handeln.")


n_markt_long = sum(1 for v in signals.values() if v)
NEG = {"S&P 500 über 200-Tage-Linie": "S&P unter 200-Tage-Linie", "S&P 500 über 50-Tage-Linie": "S&P unter 50-Tage-Linie",
       "S&P 500 3M-Trend positiv": "3-Monats-Trend negativ", "VIX unter 20": "VIX bei 20 oder höher",
       "10J-Rendite fällt (3M)": "10J-Zinsen nicht gefallen", "Leitzins sinkt (6M)": "Leitzins nicht gesenkt"}
gruende = [k for k, v in signals.items() if v] if regime_pts >= 1 else [NEG[k] for k, v in signals.items() if not v]
seite, n_seite = ("Long", n_markt_long) if regime_pts >= 1 else ("Short", len(signals) - n_markt_long)
lead = f"Das Umfeld ist {regime}: {n_seite} von {len(signals)} Markt-Signalen sprechen für {seite} ({', '.join(gruende)}). "
aktien_long = n_long >= n_short
if aktien_long == (regime_pts >= 1):
    lead += f"Die Einzelwerte bestätigen das: {n_long} der 50 größten Aktien im Aufwärts-, {n_short} im Abwärtstrend."
else:
    lead += (f"Bei den Einzelwerten sieht es anders aus: {n_long} der 50 größten Aktien sind noch im Aufwärts-, "
             f"nur {n_short} im Abwärtstrend – gemischtes Bild, also nur ausgewählte "
             f"{'Longs' if regime_pts >= 1 else 'Shorts bei schwachen Einzelwerten'}.")
    if aktien_long:
        lead = lead.replace("nur ausgewählte Shorts bei schwachen Einzelwerten.", "Shorts nur bei schwachen Einzelwerten, Longs nur bei klaren Aufwärtstrends.")
max_atr = max([p["atr_pct"] for p in picks], default=3)
empfehlung = [
    {"bereich": "gesamt", "text": lead, "regime": regime, "regime_punkte": regime_pts,
     "long_signale": n_long, "short_signale": n_short},
    {"bereich": "long", "text": pick_text(best["long"], "long"), "ticker": best["long"]["ticker"] if best["long"] else None},
    {"bereich": "short", "text": pick_text(best["short"], "short"), "ticker": best["short"]["ticker"] if best["short"] else None},
    {"bereich": "risiko", "text": (f"Die Picks schwanken bis zu {de(max_atr, 1)} % pro Tag. Bei 10x Hebel "
                                   f"kostet ein solcher Tag {de(min(100, max_atr * 10), 0)} % des Kapitals – "
                                   f"mehr als 2–3x Hebel passt zu keinem sinnvollen Stop.")},
]

# ------------------------------------------------------------------ News & Termine
def news_for(t, name):
    rows = []
    try:
        from GoogleNews import GoogleNews
        gn = GoogleNews(lang="en", period="2d")
        gn.search(f"{t} stock")
        for r in gn.results()[:5]:
            rows.append({"ticker": t, "datum": r.get("date"), "quelle": r.get("media"),
                         "titel": r.get("title"), "link": r.get("link")})
    except Exception:
        pass
    if not rows:
        for n in yf.Ticker(t).get_news(count=20):
            c = n.get("content", n)
            dt = pd.to_datetime(c.get("pubDate"), utc=True, errors="coerce")
            if pd.notna(dt) and dt >= pd.Timestamp(NOW) - pd.Timedelta(days=3):
                rows.append({"ticker": t, "datum": dt.strftime("%Y-%m-%d %H:%M"),
                             "quelle": (c.get("provider") or {}).get("displayName"), "titel": c.get("title"),
                             "link": (c.get("canonicalUrl") or {}).get("url")})
    return rows[:5]


news = [n for p in picks for n in news_for(p["ticker"], p["name"])]
termine = (df[df.days_to_earnings.between(0, 30)].sort_values("next_earnings")
           [["ticker", "name", "next_earnings", "days_to_earnings", "signal"]]
           .rename(columns={"next_earnings": "datum", "days_to_earnings": "tage"}).to_dict("records"))

signal_cols = ["ticker", "name", "sector", "signal", "price", "perf_1m", "perf_3m", "vs_sma50", "vs_sma200",
               "rsi14", "forward_pe", "val_rel", "beta", "atr_pct", "short_pct_float", "days_to_cover",
               "next_earnings", "long_score_raw", "short_score_raw"]
src_yf = "Yahoo Finance via yfinance (Kurse, Bewertung, Short Interest)"
write("markt", markt, "FRED (FEDFUNDS, DGS10, DGS2), Yahoo Finance (^GSPC, ^NDX, ^VIX)")
write("regime", regime_rows, "abgeleitet aus FRED und Yahoo Finance")
write("spx", spx_rows, "Yahoo Finance ^GSPC, ^VIX")
write("signale", df[signal_cols].sort_values("short_score_raw", ascending=False).to_dict("records"), src_yf)
write("picks", picks, src_yf + "; SEC XBRL und Form 4 via edgartools")
write("empfehlung", empfehlung, "regelbasiert aus den übrigen Datensätzen")
write("news", news, "GoogleNews (Fallback: Yahoo Finance News), letzte 3 Tage")
write("termine", termine, src_yf)
print("fertig", NOW.isoformat())
