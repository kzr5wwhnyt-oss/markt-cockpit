"""Info-Daten für die App: Unternehmen (Big Player & Geheimtipps), Themen, Analysten, Prognosen,
Vorjahresvergleich (heute vs. genau 1 Jahr vorher), Konjunktur-Kennzahlen und Tagesnachrichten.
Schreibt out/info.json. Regelbasierte Grundtexte sind enthalten; gen_texts.py ersetzt sie durch
verständlichere KI-Texte, wenn verfügbar.
"""
import io, json, math, os, ssl, sys, warnings
from concurrent.futures import ThreadPoolExecutor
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
NOW = datetime.now(timezone.utc)
TODAY = pd.Timestamp(NOW.date())
YAGO = TODAY - pd.DateOffset(years=1)
STAND = TODAY.strftime("%d.%m.%Y")

# ------------------------------------------------------------------ Universen
UNDERDOG_CANDIDATES = """RKLB ASTS IONQ OKLO SMR HIMS TMDX CELH DUOL SOFI AFRM NU CRDO ALAB NBIS TEM RDDT
CAVA ELF ONON TOST NTRA INSM VKTX LUNR ACHR JOBY RXRX SOUN""".split()

THEMES = [  # ticker, Name, Gruppe, was ist das, warum interessant (Grundtext)
    ("SMH", "Halbleiter & Chips", "big", "Korb der größten Chip-Hersteller und -Ausrüster (ETF).",
     "Chips stecken in jedem Rechenzentrum, Auto und Handy – der Sektor zeigt, wie stark der KI-Boom wirklich ist."),
    ("XLE", "Energie (Öl & Gas)", "big", "Korb der großen US-Energiekonzerne (ETF).",
     "Energiepreise wirken auf Inflation, Transportkosten und Konzerngewinne weltweit."),
    ("XLF", "Banken & Finanzen", "big", "Korb großer US-Banken, Versicherer und Zahlungsdienste (ETF).",
     "Banken reagieren direkt auf Zinsen und Konjunktur – ein Frühwarnsignal für die Wirtschaft."),
    ("XLV", "Gesundheit & Pharma", "big", "Korb großer US-Pharma-, Medizintechnik- und Versicherungsfirmen (ETF).",
     "Gilt als eher krisenfest, weil Menschen auch in schwachen Zeiten Medikamente brauchen."),
    ("ITA", "Rüstung & Luftfahrt", "big", "Korb von US-Rüstungs- und Luftfahrtkonzernen (ETF).",
     "Konflikte und höhere Verteidigungsbudgets beeinflussen diese Firmen direkt."),
    ("GC=F", "Gold", "big", "Preis für eine Feinunze Gold (Terminkontrakt).",
     "Gold gilt als „sicherer Hafen“ – steigt oft, wenn Anleger Krisen oder Inflation fürchten."),
    ("CL=F", "Rohöl (WTI)", "big", "Preis für ein Barrel US-Rohöl (Terminkontrakt).",
     "Der Ölpreis bestimmt Sprit-, Heiz- und Transportkosten und damit einen Teil der Inflation."),
    ("BTC-USD", "Bitcoin", "big", "Die größte Kryptowährung, in US-Dollar.",
     "Gilt als Gradmesser für die Risikofreude der Anleger und schwankt sehr stark."),
    ("URA", "Uran & Atomkraft", "underdog", "Korb von Uran-Förderern und Atomkraft-Firmen (ETF).",
     "Rechenzentren brauchen viel Strom – Atomkraft erlebt deshalb ein Comeback."),
    ("ICLN", "Saubere Energie", "underdog", "Korb von Solar-, Wind- und Wasserstoff-Firmen (ETF).",
     "Sehr zinsabhängig: Steigende Zinsen machen teure Wind- und Solarprojekte unattraktiver."),
    ("QTUM", "Quantencomputer & KI", "underdog", "Korb von Firmen aus Quantencomputing und maschinellem Lernen (ETF).",
     "Noch früh und spekulativ, kann aber in einigen Jahren ganze Branchen verändern."),
    ("BOTZ", "Robotik & Automatisierung", "underdog", "Korb von Roboter- und Automatisierungsfirmen (ETF).",
     "Fachkräftemangel und KI treiben die Automatisierung in Fabriken und Lagern."),
    ("LIT", "Lithium & Batterien", "underdog", "Korb von Lithium-Minen und Batterieherstellern (ETF).",
     "Hängt am Tempo der E-Auto-Nachfrage – schwankt stark mit Rohstoffpreisen."),
    ("CIBR", "Cybersicherheit", "underdog", "Korb von Firmen, die IT-Systeme vor Angriffen schützen (ETF).",
     "Mit jedem Hackerangriff steigen die Budgets für Sicherheit – auch in schwachen Zeiten."),
]

SECTOR_DE = {"Technology": "Technologie", "Communication Services": "Kommunikation & Medien",
             "Consumer Cyclical": "Konsum (zyklisch)", "Consumer Defensive": "Konsum (Basisgüter)",
             "Financial Services": "Finanzen", "Healthcare": "Gesundheit", "Industrials": "Industrie",
             "Energy": "Energie", "Utilities": "Versorger", "Real Estate": "Immobilien",
             "Basic Materials": "Rohstoffe"}

MACRO_YF = [("^GSPC", "S&P 500", "Pkt", "Die 500 größten US-Firmen – das wichtigste Börsenbarometer der Welt."),
            ("^NDX", "Nasdaq 100", "Pkt", "Die 100 größten Tech-lastigen US-Firmen."),
            ("^GDAXI", "DAX", "Pkt", "Die 40 größten deutschen Börsenunternehmen."),
            ("^VIX", "VIX (Angstbarometer)", "", "Misst, wie stark Anleger Kursschwankungen erwarten. Über 20 = nervös."),
            ("CL=F", "Ölpreis WTI", "$", "Preis für ein Barrel (159 Liter) US-Rohöl."),
            ("GC=F", "Goldpreis", "$", "Preis für eine Feinunze (31,1 g) Gold."),
            ("EURUSD=X", "Euro in Dollar", "$", "Wie viele US-Dollar ein Euro kostet."),
            ("BTC-USD", "Bitcoin", "$", "Preis eines Bitcoin in US-Dollar.")]
MACRO_FRED = [("FEDFUNDS", "US-Leitzins", "%", "Zins, zu dem sich US-Banken über Nacht Geld leihen – von der Notenbank (Fed) gesteuert."),
              ("DGS10", "10-jährige US-Zinsen", "%", "Rendite von 10-jährigen US-Staatsanleihen – Basis für Kredit- und Hypothekenzinsen."),
              ("CPI_YOY", "US-Inflation", "%", "Wie stark die Verbraucherpreise innerhalb eines Jahres gestiegen sind."),
              ("UNRATE", "US-Arbeitslosenquote", "%", "Anteil der Arbeitssuchenden an allen Erwerbspersonen."),
              ("A191RL1Q225SBEA", "US-Wirtschaftswachstum", "%", "Veränderung der Wirtschaftsleistung (BIP) im Quartal, aufs Jahr hochgerechnet.")]


def clean(v):
    if v is None or v is pd.NaT:
        return None
    if isinstance(v, (np.floating, float)):
        return None if (math.isnan(v) or math.isinf(v)) else round(float(v), 4)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, (pd.Timestamp, datetime)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    return v


def at_or_before(s, ts):
    s = s.dropna()
    s = s[s.index <= ts]
    return (s.index[-1], s.iloc[-1]) if len(s) else (None, None)


def chg(now, then):
    if now is None or then is None or then == 0 or pd.isna(now) or pd.isna(then):
        return None, None
    return now - then, (now / then - 1) * 100


def de(x, d=1):
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def sgn(x, d=1):
    return ("+" if x >= 0 else "−") + de(abs(x), d)


# ------------------------------------------------------------------ Makro
def fred(series_id, start="2023-01-01"):
    key = os.getenv("FRED_API_KEY")
    if key:
        from fredapi import Fred
        s = Fred(api_key=key).get_series(series_id, observation_start=start)
    else:
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={start}"
        df = pd.read_csv(io.StringIO(requests.get(url, timeout=30).text), index_col=0, parse_dates=True)
        s = pd.to_numeric(df.iloc[:, 0], errors="coerce")
    return s.dropna()


def macro_rows():
    rows = []
    closes = yf.download([m[0] for m in MACRO_YF], period="2y", auto_adjust=True, progress=False)["Close"]
    for t, name, unit, expl in MACRO_YF:
        s = closes[t].dropna()
        if s.empty:
            continue
        d0, v0 = s.index[-1], s.iloc[-1]
        d1, v1 = at_or_before(s, YAGO)
        a, p = chg(v0, v1)
        rows.append({"id": t, "name": name, "einheit": unit, "erklaerung": expl, "wert": v0, "datum": d0,
                     "tag_pct": (s.iloc[-1] / s.iloc[-2] - 1) * 100 if len(s) > 1 else None,
                     "vorjahr_wert": v1, "vorjahr_datum": d1, "diff": a, "diff_pct": p,
                     "quelle": "Yahoo Finance", "stand": d0,
                     "verlauf": [round(float(x), 6) for x in s.iloc[-60:].tolist()]})  # ~3 Monate für die Mini-Charts
    for sid, name, unit, expl in MACRO_FRED:
        try:
            if sid == "CPI_YOY":
                cpi = fred("CPIAUCSL", "2022-01-01")
                # Vorjahresmonat per Datum, nicht per Zeile: fehlt ein Monat (z. B. Okt. 2025), wäre shift(12) ein 13-Monats-Vergleich
                vj = cpi.reindex(cpi.index - pd.DateOffset(years=1)).to_numpy()
                s = (cpi / vj - 1).dropna() * 100
                src = "FRED (CPIAUCSL), US Bureau of Labor Statistics"
            else:
                s = fred(sid)
                src = f"FRED ({sid})"
        except Exception as e:
            print("FRED", sid, e, file=sys.stderr)
            continue
        d0, v0 = s.index[-1], s.iloc[-1]
        d1, v1 = at_or_before(s, d0 - pd.DateOffset(years=1))
        if d1 is not None and (d1.year, d1.month) != ((d0 - pd.DateOffset(years=1)).year, (d0 - pd.DateOffset(years=1)).month):
            luecke = (d0 - pd.DateOffset(years=1)).strftime("%m/%Y")
            expl = f"{expl} Für {luecke} gibt es keinen offiziellen Wert – Vergleich mit dem letzten Monat davor."
        rows.append({"id": sid, "name": name, "einheit": unit, "erklaerung": expl, "wert": v0, "datum": d0,
                     "tag_pct": None, "vorjahr_wert": v1, "vorjahr_datum": d1,
                     "diff": (v0 - v1) if v1 is not None else None, "diff_pct": None,
                     "quelle": src, "stand": d0, "punkte": True})
    return rows


KURVE = [("DGS3MO", "3 M"), ("DGS1", "1 J"), ("DGS2", "2 J"), ("DGS5", "5 J"), ("DGS10", "10 J"), ("DGS30", "30 J")]


def zinskurve():
    """US-Zinskurve: Renditen von Staatsanleihen je Laufzeit, heute und vor einem Jahr (FRED)."""
    pts = []
    for sid, lab in KURVE:
        try:
            s = fred(sid)
            d0, v0 = s.index[-1], float(s.iloc[-1])
            d1, v1 = at_or_before(s, d0 - pd.DateOffset(years=1))
            pts.append({"id": sid, "laufzeit": lab, "wert": v0, "datum": d0, "vorjahr": float(v1) if v1 is not None else None, "vorjahr_datum": d1})
        except Exception as e:
            print("FRED", sid, e, file=sys.stderr)
    return pts if len(pts) >= 4 else []


# ------------------------------------------------------------------ Unternehmen / Themen
def analyst_block(tk, info):
    out = {}
    try:
        rs = tk.recommendations_summary
        if rs is not None and len(rs):
            now = rs.iloc[0]
            pos, neu, neg = int(now.strongBuy + now.buy), int(now.hold), int(now.sell + now.strongSell)
            out.update({"positiv": pos, "neutral": neu, "negativ": neg})
            if len(rs) > 3:
                p3 = rs.iloc[3]
                tot3 = p3.strongBuy + p3.buy + p3.hold + p3.sell + p3.strongSell
                out["positiv_pct_vor3m"] = (p3.strongBuy + p3.buy) / tot3 * 100 if tot3 else None
    except Exception:
        pass
    try:
        pt = tk.analyst_price_targets or {}
        out.update({"ziel_tief": pt.get("low"), "ziel_mittel": pt.get("mean"), "ziel_median": pt.get("median"),
                    "ziel_hoch": pt.get("high")})
    except Exception:
        pass
    out["anzahl"] = info.get("numberOfAnalystOpinions")
    out["empfehlung"] = info.get("recommendationKey")
    try:
        ee = tk.earnings_estimate
        if ee is not None and len(ee):
            for per, key in (("0y", "dieses_jahr"), ("+1y", "naechstes_jahr")):
                if per in ee.index:
                    r = ee.loc[per]
                    out[f"eps_{key}"] = r.get("avg"); out[f"eps_{key}_wachstum"] = (r.get("growth") or 0) * 100
                    out[f"eps_{key}_tief"] = r.get("low"); out[f"eps_{key}_hoch"] = r.get("high")
    except Exception:
        pass
    try:
        re_ = tk.revenue_estimate
        if re_ is not None and len(re_):
            for per, key in (("0y", "dieses_jahr"), ("+1y", "naechstes_jahr")):
                if per in re_.index:
                    r = re_.loc[per]
                    out[f"umsatz_{key}"] = r.get("avg"); out[f"umsatz_{key}_wachstum"] = (r.get("growth") or 0) * 100
    except Exception:
        pass
    try:
        ud = tk.upgrades_downgrades
        if ud is not None and len(ud):
            ud = ud.reset_index().head(8)
            out["aenderungen"] = [{"datum": pd.Timestamp(r.GradeDate).strftime("%Y-%m-%d"), "haus": r.Firm,
                                   "aktion": r.Action, "neu": r.ToGrade, "alt": r.FromGrade,
                                   "ziel": r.get("currentPriceTarget"), "ziel_alt": r.get("priorPriceTarget")}
                                  for _, r in ud.iterrows()]
    except Exception:
        pass
    tot = (out.get("positiv") or 0) + (out.get("neutral") or 0) + (out.get("negativ") or 0)
    if tot:
        share = max(out["positiv"], out["neutral"], out["negativ"]) / tot
        spread = None
        if out.get("ziel_hoch") and out.get("ziel_tief") and out.get("ziel_mittel"):
            spread = (out["ziel_hoch"] - out["ziel_tief"]) / out["ziel_mittel"]
        score = (share >= 0.7) + (spread is not None and spread < 0.5) + (tot >= 15)
        out["einigkeit"] = ["gering", "gering", "mittel", "hoch"][score]
        out["positiv_pct"] = out["positiv"] / tot * 100
    return out


def news_for(tk, n=4):
    rows = []
    try:
        for item in tk.get_news(count=12):
            c = item.get("content", item)
            dt = pd.to_datetime(c.get("pubDate"), utc=True, errors="coerce")
            if pd.isna(dt) or dt < pd.Timestamp(NOW) - pd.Timedelta(days=7):
                continue
            rows.append({"datum": dt.strftime("%Y-%m-%d %H:%M"), "quelle": (c.get("provider") or {}).get("displayName"),
                         "titel": c.get("title"), "link": (c.get("canonicalUrl") or {}).get("url")})
            if len(rows) >= n:
                break
    except Exception:
        pass
    return rows


def entity(ticker, kind, group, name=None, was=None, warum=None):
    tk = yf.Ticker(ticker)
    try:
        info = tk.info or {}
    except Exception:
        info = {}
    h = tk.history(period="2y", auto_adjust=False)["Close"].dropna()
    if h.empty:
        return None
    h.index = h.index.tz_localize(None)
    d0, p0 = h.index[-1], h.iloc[-1]
    d1, p1 = at_or_before(h, YAGO)
    a, pct = chg(p0, p1)
    last = h[h.index >= TODAY - pd.DateOffset(years=1)]
    shares = info.get("sharesOutstanding")
    e = {"id": ticker, "art": kind, "gruppe": group, "ticker": ticker,
         "name": name or info.get("shortName") or ticker,
         "sektor": SECTOR_DE.get(info.get("sector"), info.get("sector")), "branche": info.get("industry"),
         "beschreibung_en": (info.get("longBusinessSummary") or "")[:600],
         "kurs": p0, "kurs_datum": d0, "tag_pct": (h.iloc[-1] / h.iloc[-2] - 1) * 100 if len(h) > 1 else None,
         "hoch_52w": last.max(), "tief_52w": last.min(),
         "boersenwert": info.get("marketCap"), "kgv_forward": info.get("forwardPE"), "beta": info.get("beta"),
         "dividende_pct": info.get("dividendYield"), "umsatzwachstum_pct": (info.get("revenueGrowth") or 0) * 100 if info.get("revenueGrowth") is not None else None,
         "waehrung": info.get("currency") or "USD",
         "kurs_verlauf": [[d.strftime("%Y-%m-%d"), round(float(v), 4)] for d, v in last.iloc[::5].items()] + [[d0.strftime("%Y-%m-%d"), round(float(p0), 4)]],
         "vorjahr": {"datum": d1, "kurs": p1, "kurs_diff": a, "kurs_pct": pct,
                     "boersenwert": (p1 * shares) if (p1 is not None and shares) else None},
         "texte": {"was": was, "warum": warum},
         "news": news_for(tk),
         "quellen": {"kurs": f"Yahoo Finance, Schlusskurs {d0:%d.%m.%Y}", "stand": STAND}}
    if kind == "firma":
        e["analysten"] = analyst_block(tk, info)
        e["quellen"]["analysten"] = f"Yahoo Finance (Analystendaten von LSEG/Refinitiv), Stand {STAND}"
    return e


# ------------------------------------------------------------------ SEC: Umsatz & Gewinn heute vs. Vorjahr
REV = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"]
NI = ["NetIncomeLoss"]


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


def sec_fundamentals(ticker):
    try:
        from edgar import Company, set_identity
        set_identity(os.getenv("EDGAR_IDENTITY", "markt-cockpit research-script research@example.com"))
        f = Company(ticker).get_facts().to_dataframe()
        out = {}
        for key, conc in (("umsatz", REV), ("gewinn", NI)):
            q = quarters(f, conc)
            if len(q) >= 8:
                out[f"{key}_12m"] = q.iloc[-4:].sum(); out[f"{key}_12m_vorjahr"] = q.iloc[-8:-4].sum()
                out[f"{key}_bis"] = q.index[-1]; out[f"{key}_vorjahr_bis"] = q.index[-5]
        return out
    except Exception as e:
        print("SEC", ticker, e, file=sys.stderr)
        return {}


def explain_yoy(e):
    """Regelbasierter Grundtext: was hat sich am meisten verändert?"""
    v = e["vorjahr"]
    parts = []
    if v.get("kurs_pct") is not None:
        parts.append((abs(v["kurs_pct"]), f"Der Kurs liegt {sgn(v['kurs_pct'])} % {'über' if v['kurs_pct'] >= 0 else 'unter'} dem Wert vom {pd.Timestamp(v['datum']):%d.%m.%Y}"))
    if v.get("umsatz_pct") is not None:
        parts.append((abs(v["umsatz_pct"]), f"der Umsatz der letzten 12 Monate ist um {sgn(v['umsatz_pct'])} % {'gewachsen' if v['umsatz_pct'] >= 0 else 'geschrumpft'}"))
    if v.get("gewinn_pct") is not None:
        parts.append((abs(v["gewinn_pct"]) * 0.8, f"der Gewinn hat sich um {sgn(v['gewinn_pct'])} % verändert"))
    if not parts:
        return None
    parts.sort(key=lambda x: -x[0])
    txt = parts[0][1]
    if len(parts) > 1:
        txt += ", " + parts[1][1]
    return txt[0].upper() + txt[1:] + "."


def main():
    signale = json.load(open(os.path.join(OUT, "signale.json"), encoding="utf-8"))["rows"]
    big = [r["ticker"] for r in signale]  # die 50 größten (aus build_data.py)

    jobs = [(t, "firma", "big", None, None, None) for t in big]
    jobs += [(t, "firma", "underdog_kandidat", None, None, None) for t in UNDERDOG_CANDIDATES]
    jobs += [(t, "thema", g, n, w, y) for t, n, g, w, y in THEMES]

    def run(j):
        try:
            return entity(*j)
        except Exception as ex:
            print("ERR", j[0], ex, file=sys.stderr)
            return None

    with ThreadPoolExecutor(8) as ex:
        ents = [e for e in ex.map(run, jobs) if e]

    # Geheimtipps: kleinere Firmen (1–60 Mrd $) mit Wachstum, positiven Analysten und Kursziel-Potenzial
    cands = [e for e in ents if e["gruppe"] == "underdog_kandidat"]
    for e in cands:
        a = e.get("analysten", {})
        up = (a.get("ziel_mittel") / e["kurs"] - 1) if a.get("ziel_mittel") else 0
        e["_score"] = (min(e.get("umsatzwachstum_pct") or 0, 150) / 50 + up * 2 + (a.get("positiv_pct") or 50) / 50
                       + (e["vorjahr"].get("kurs_pct") or 0) / 200)
        e["_ok"] = bool(e.get("boersenwert")) and 1e9 <= e["boersenwert"] <= 6e10
    picked = sorted([e for e in cands if e["_ok"]], key=lambda e: -e["_score"])[:12]
    keep = {id(e) for e in picked}
    ents = [e for e in ents if e["gruppe"] != "underdog_kandidat" or id(e) in keep]
    for e in ents:
        if e["gruppe"] == "underdog_kandidat":
            e["gruppe"] = "underdog"
        e.pop("_score", None); e.pop("_ok", None)

    firmen = [e for e in ents if e["art"] == "firma"]
    with ThreadPoolExecutor(4) as ex:
        funds = list(ex.map(lambda e: sec_fundamentals(e["ticker"]), firmen))
    for e, fu in zip(firmen, funds):
        v = e["vorjahr"]
        for key in ("umsatz", "gewinn"):
            if f"{key}_12m" in fu:
                v[f"{key}_heute"], v[f"{key}_damals"] = fu[f"{key}_12m"], fu[f"{key}_12m_vorjahr"]
                d, p = chg(fu[f"{key}_12m"], fu[f"{key}_12m_vorjahr"])
                v[f"{key}_diff"] = d
                v[f"{key}_pct"] = p if fu[f"{key}_12m_vorjahr"] > 0 else None
                v[f"{key}_bis"], v[f"{key}_vorjahr_bis"] = fu[f"{key}_bis"], fu[f"{key}_vorjahr_bis"]
        if fu:
            e["quellen"]["fundamental"] = f"SEC-Meldungen 10-K/10-Q (12 Monate bis {pd.Timestamp(fu.get('umsatz_bis') or fu.get('gewinn_bis')):%d.%m.%Y}) via edgartools"

    # Grundtexte (werden von gen_texts.py ersetzt, wenn KI-Texte vorliegen)
    for e in ents:
        t = e["texte"]
        if not t.get("was"):
            t["was"] = f"{e['name']} – {e.get('sektor') or ''}{(' · ' + e['branche']) if e.get('branche') else ''}."
        if not t.get("warum"):
            bw = e.get("boersenwert")
            t["warum"] = (f"Börsenwert rund {de(bw / 1e9, 0)} Mrd $. " if bw else "") + (
                f"Umsatzwachstum zuletzt {sgn(e['umsatzwachstum_pct'], 0)} %." if e.get("umsatzwachstum_pct") is not None else "")
        t["vorjahr"] = explain_yoy(e)
        a = e.get("analysten") or {}
        if a.get("positiv_pct") is not None:
            up = (a["ziel_mittel"] / e["kurs"] - 1) * 100 if a.get("ziel_mittel") else None
            t["experten"] = (f"{de(a['positiv_pct'], 0)} % der {a['positiv'] + a['neutral'] + a['negativ']} Analysten raten zum Kauf."
                             + (f" Das durchschnittliche Kursziel liegt {sgn(up, 0)} % vom aktuellen Kurs entfernt." if up is not None else "")
                             + f" Einigkeit: {a.get('einigkeit', '–')}.")
        t["quelle"] = "Automatischer Grundtext aus den Kennzahlen"

    market_news = []
    for t in ("^GSPC", "^GDAXI", "CL=F"):
        for n in news_for(yf.Ticker(t), 6):
            if n["titel"] and all(n["titel"] != m["titel"] for m in market_news):
                market_news.append(n)
    market_news.sort(key=lambda n: n["datum"], reverse=True)

    info = {"stand": STAND, "erstellt": NOW.strftime("%Y-%m-%d %H:%M UTC"),
            "vorjahr_datum": YAGO.strftime("%Y-%m-%d"),
            "makro": macro_rows(), "zinskurve": zinskurve(), "entities": ents, "marktnews": market_news[:12]}
    with open(os.path.join(OUT, "info.json"), "w", encoding="utf-8") as f:
        json.dump(clean(info), f, ensure_ascii=False)
    print(f"info.json: {len(ents)} Einträge "
          f"({sum(e['gruppe'] == 'big' for e in ents)} Big, {sum(e['gruppe'] == 'underdog' for e in ents)} Geheimtipps), "
          f"{len(info['makro'])} Makro, {len(info['marktnews'])} News")


if __name__ == "__main__":
    main()
