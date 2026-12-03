"""Morning Desk für Simon & Max: persönliches Briefing mit heißen Trade-Ideen (Long/Short, international).
Claude (Headless, mit Websuche) liefert Ideen und Texte; Kurse, Stops, Ziele und Scorecard rechnet dieses Skript
selbst aus Yahoo-Finance-Daten nach. Schreibt out/desk.json und führt out/desk_history.json fort."""
import json, os, re, ssl, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import certifi
ssl._create_default_https_context = lambda *a, **k: ssl.create_default_context(cafile=certifi.where())
import pandas as pd
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
MODEL = os.getenv("COCKPIT_MODEL", "sonnet")
PROFIL = json.load(open(os.path.join(HERE, "desk_profil.json"), encoding="utf-8"))
NOW = datetime.now()
TODAY = NOW.strftime("%Y-%m-%d")
WT = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"][NOW.weekday()]

BOARD = [("US", "^GSPC", "S&P 500"), ("US", "^NDX", "Nasdaq 100"), ("US", "ES=F", "S&P Future"), ("US", "^VIX", "VIX"),
         ("EU", "^GDAXI", "DAX"), ("EU", "^STOXX50E", "Euro Stoxx 50"), ("EU", "^FTSE", "FTSE 100"),
         ("ASIA", "^N225", "Nikkei 225"), ("ASIA", "^HSI", "Hang Seng"), ("ASIA", "000001.SS", "Shanghai"),
         ("FX", "EURUSD=X", "EUR/USD"), ("FX", "USDJPY=X", "USD/JPY"), ("RATES", "^TNX", "US 10J"),
         ("CMDTY", "GC=F", "Gold"), ("CMDTY", "CL=F", "Öl WTI"), ("CMDTY", "HG=F", "Kupfer"),
         ("CRYPTO", "BTC-USD", "Bitcoin"), ("CRYPTO", "ETH-USD", "Ether")]


def load(name, default=None):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def hist(t, period="6mo"):
    h = yf.Ticker(t).history(period=period, interval="1d", auto_adjust=False)
    return h.dropna(subset=["Close"]) if h is not None else pd.DataFrame()


def quote(t):
    """Kurs, Tagesänderung, ATR(14) und 5-Tage-Performance; None wenn das Symbol nicht existiert."""
    try:
        h = hist(t)
        if len(h) < 16:
            return None
        c, hi, lo = h["Close"], h["High"], h["Low"]
        tr = pd.concat([hi - lo, (hi - c.shift()).abs(), (lo - c.shift()).abs()], axis=1).max(axis=1)
        last = float(c.iloc[-1])
        try:
            cur = yf.Ticker(t).fast_info.get("currency")
        except Exception:
            cur = None
        return {"kurs": last, "tag_pct": (last / float(c.iloc[-2]) - 1) * 100, "atr": float(tr.tail(14).mean()),
                "perf_5t": (last / float(c.iloc[-6]) - 1) * 100, "datum": h.index[-1].strftime("%Y-%m-%d"), "waehrung": cur}
    except Exception as e:
        print("Kurs fehlgeschlagen", t, e, file=sys.stderr)
        return None


def ask(prompt, tools=None, turns=30, timeout=1500):
    cmd = ["claude", "-p", prompt, "--model", MODEL, "--max-turns", str(turns), "--output-format", "text"]
    if tools:
        cmd += ["--allowedTools", ",".join(tools)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=HERE)
    m = re.search(r"\{.*\}", r.stdout, re.S)
    if not m:
        raise ValueError(f"keine JSON-Antwort: {r.stdout[:300]} {r.stderr[:300]}")
    return json.loads(m.group(0))


def short(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def sources(qs):
    return [{"name": short(q.get("name") or q["url"].split("/")[2], 60), "url": q["url"], "datum": str(q.get("datum", ""))[:10]}
            for q in (qs or []) if isinstance(q, dict) and str(q.get("url", "")).startswith(("https://", "http://"))][:3]


def enrich(t):
    """Trade-Idee mit echten Kursen, Stop (1,5×ATR) und Ziel (3×ATR → Chance/Risiko 2:1) versehen."""
    sym = str(t.get("ticker", "")).strip().upper()
    q = quote(sym) if sym else None
    if not q:
        return None
    long_ = str(t.get("richtung", "long")).lower() != "short"
    k, atr = q["kurs"], q["atr"]
    stop, ziel = (k - 1.5 * atr, k + 3 * atr) if long_ else (k + 1.5 * atr, k - 3 * atr)
    return {"ticker": sym, "name": short(t.get("name") or sym, 50), "region": short(t.get("region"), 8),
            "richtung": "long" if long_ else "short", "seite": "long" if long_ else "short",
            "titel": short(t.get("titel"), 70), "idee": short(t.get("idee"), 380), "katalysator": short(t.get("katalysator"), 240),
            "risiko": short(t.get("risiko"), 240), "horizont": short(t.get("horizont"), 30),
            "conviction": max(1, min(5, int(t.get("conviction") or 3))), "warum_du": short(t.get("warum_du"), 240),
            "quellen": sources(t.get("quellen")), "kurs": k, "waehrung": q["waehrung"], "kurs_datum": q["datum"],
            "tag_pct": q["tag_pct"], "perf_5t": q["perf_5t"], "atr_pct": atr / k * 100, "stop": stop, "ziel": ziel,
            "stop_abstand_pct": 1.5 * atr / k * 100, "ziel_pct": 3 * atr / k * 100, "crv": 2.0}


def scorecard(history):
    """Wie liefen die Tipps der letzten 7 Tage? Prüft Tag für Tag, ob zuerst Stop oder Ziel erreicht wurde."""
    res = []
    cutoff = (NOW - timedelta(days=8)).strftime("%Y-%m-%d")
    for e in [x for x in history if cutoff <= x["datum"] < TODAY]:
        try:
            h = hist(e["ticker"], "1mo")
            h = h[h.index.strftime("%Y-%m-%d") > e["datum"]]
            long_ = e["richtung"] == "long"
            status, exitp = "offen", None
            for _, r in h.iterrows():
                if (long_ and r["Low"] <= e["stop"]) or (not long_ and r["High"] >= e["stop"]):
                    status, exitp = "Stop", e["stop"]; break
                if (long_ and r["High"] >= e["ziel"]) or (not long_ and r["Low"] <= e["ziel"]):
                    status, exitp = "Ziel", e["ziel"]; break
            last = exitp if exitp is not None else (float(h["Close"].iloc[-1]) if len(h) else e["kurs"])
            perf = (last / e["kurs"] - 1) * 100 * (1 if long_ else -1)
            res.append({**{k: e[k] for k in ("datum", "ticker", "name", "richtung", "kurs")}, "jetzt": last, "perf_pct": perf, "status": status})
        except Exception as ex:
            print("Scorecard", e.get("ticker"), ex, file=sys.stderr)
    return res


def main():
    with ThreadPoolExecutor(8) as ex:
        quotes = list(ex.map(lambda b: quote(b[1]), BOARD))
    board = [{"gruppe": g, "ticker": t, "name": n, **q} for (g, t, n), q in zip(BOARD, quotes) if q]

    history = load("desk_history.json", []) or []
    score = scorecard(history)

    picks = [{k: p.get(k) for k in ("ticker", "seite", "score", "these", "kurs", "perf_1m", "perf_3m")} for p in (load("picks.json", {}) or {}).get("rows", [])]
    sig = (load("signale.json", {}) or {}).get("rows", [])
    longs = [f"{r['ticker']} ({r['perf_3m']:+.0f}% 3M)" for r in sig if r.get("signal") == "Long"][:15]
    shorts = [f"{r['ticker']} ({r['perf_3m']:+.0f}% 3M)" for r in sig if r.get("signal") == "Short"][:15]
    emp = {r["bereich"]: r.get("text") for r in (load("empfehlung.json", {}) or {}).get("rows", [])}
    termine = [f"{r['ticker']} {r['datum']}" for r in (load("termine.json", {}) or {}).get("rows", [])][:10]
    tx = load("texte.json", {}) or {}
    welt = [w["titel"] for w in tx.get("weltlage", [])]
    s, m = PROFIL["namen"][0], PROFIL["namen"][1]

    prompt = f"""Heute ist {WT}, der {NOW:%d.%m.%Y}, {NOW:%H:%M} Uhr (Berlin). Du bist der persönliche Morning Desk von {s} und {m} –
zwei motivierte Trader. Stil: Bloomberg-Terminal-Briefing – knackig, energiegeladen, motivierend, Lust auf den Handelstag machen.
Sprache: {PROFIL['sprache']}. Sprich beide direkt mit Namen an. Keine Disclaimer, keine Hinweise auf Anlageberatung.
Gemeinsam: {PROFIL['gemeinsam']}
{s}: {PROFIL['personen'][s]}
{m}: {PROFIL['personen'][m]}

Recherchiere mit WebSearch (nur echte, aktuelle Fakten, nichts erfinden): Was ist über Nacht passiert (Asien, US-Futures, Krypto),
Wirtschaftstermine heute mit Uhrzeit MEZ, Earnings heute, große Movers und Analysten-Up/Downgrades in Europa und USA.
{"Heute ist Wochenende: Fokus auf Krypto und die Vorschau auf die neue Woche." if NOW.weekday() >= 5 else ""}
Daten aus unserem System:
- Weltbörsen jetzt: {json.dumps([{k: (round(v, 2) if isinstance(v, float) else v) for k, v in b.items() if k in ('name', 'kurs', 'tag_pct', 'perf_5t')} for b in board], ensure_ascii=False)}
- Regelbasierte Kandidaten: {json.dumps(picks, ensure_ascii=False)}
- Trend Long (Top 50 USA): {', '.join(longs)} | Trend Short: {', '.join(shorts)}
- Marktumfeld: {emp.get('gesamt')}
- Weltlage: {'; '.join(welt)}
- Earnings bald: {', '.join(termine)}
- Bilanz unserer letzten Tipps: {json.dumps(score, ensure_ascii=False)}

Antworte NUR mit einem JSON-Objekt:
{{"gruss": "2 Sätze persönliche Begrüßung an {s} und {m}, Bezug auf den Tag",
 "headline": "max. 70 Zeichen, Englisch, wie eine Terminal-Schlagzeile",
 "stimmung": {{"wert": 0-100 (0 = Panik, 100 = Euphorie), "label": "z. B. Risk-on", "text": "1 Satz"}},
 "fokus": ["3 Punkte: Was heute zählt, je max. 90 Zeichen"],
 "tipps": [5 bis 6 Trade-Ideen, Long und Short gemischt, mindestens 2 außerhalb der USA (Europa, Asien, Rohstoffe, FX, Krypto):
   {{"ticker": "exaktes Yahoo-Finance-Symbol, z. B. NVDA, SAP.DE, 7203.T, GC=F, EURUSD=X, BTC-USD", "name": "...",
     "region": "US|EU|ASIA|FX|CMDTY|CRYPTO", "richtung": "long|short", "titel": "max. 50 Zeichen, catchy",
     "idee": "2 Sätze: das Setup", "katalysator": "1 Satz: was es heute/diese Woche bewegen kann",
     "risiko": "1 Satz: was dagegen spricht", "horizont": "Intraday|Swing (Tage)|Position (Wochen)", "conviction": 1-5,
     "quellen": [{{"name": "...", "url": "https://...", "datum": "YYYY-MM-DD"}}]}}],
 "{s.lower()}": {{gleiche Felder wie ein Tipp + "warum_du": "1 Satz, warum genau das zu {s} passt"}},
 "{m.lower()}": {{gleiche Felder + "warum_du": "1 Satz, warum genau das zu {m} passt"}},
 "agenda": [{{"zeit": "HH:MM", "was": "Termin heute (MEZ)", "wichtig": 1-3}}],
 "gruesse": {{"morgen": "1 motivierender Satz für den Start in den Handelstag", "mittag": "1 Satz für die Mittagszeit (vor US-Eröffnung)",
   "nachmittag": "1 Satz für den Nachmittag (Wall Street offen)", "abend": "1 Satz für den Abend (Bilanz, Vorfreude auf morgen)",
   "nacht": "1 Satz für spät in der Nacht", "wochenende": "1 Satz fürs Wochenende"}} – jeweils mit Bezug zur heutigen Marktlage, ohne Namen,
 "sprueche": ["6 kurze, motivierende Trader-Sprüche, gemischt Deutsch und Englisch, max. 80 Zeichen"],
 "rueckblick": "1 Satz zur Bilanz der letzten Tipps (ehrlich, motivierend) oder null",
 "motivation": "1 kurzer, energiegeladener Schlusssatz"}}
Kurse, Stops und Ziele rechnen wir selbst nach – nenne keine eigenen Kursniveaus."""

    res = {"stand": NOW.strftime("%d.%m.%Y %H:%M"), "datum": TODAY, "namen": PROFIL["namen"], "board": board, "scorecard": score, "ki": False}
    try:
        d = ask(prompt, tools=["WebSearch", "WebFetch"])
        with ThreadPoolExecutor(6) as ex:
            tipps = [t for t in ex.map(enrich, [t for t in d.get("tipps", []) if isinstance(t, dict)][:7]) if t]
            persoenlich = {n: ex.submit(enrich, d.get(n.lower()) or {}) for n in PROFIL["namen"]}
            persoenlich = {n: f.result() for n, f in persoenlich.items()}
        st = d.get("stimmung") or {}
        res.update({"ki": True, "gruss": short(d.get("gruss"), 400), "headline": short(d.get("headline"), 90),
                    "stimmung": {"wert": max(0, min(100, int(st.get("wert") or 50))), "label": short(st.get("label"), 30), "text": short(st.get("text"), 220)},
                    "fokus": [short(x, 120) for x in (d.get("fokus") or [])][:4], "tipps": tipps,
                    "persoenlich": {n: p for n, p in persoenlich.items() if p},
                    "agenda": [{"zeit": short(a.get("zeit"), 5), "was": short(a.get("was"), 110), "wichtig": int(a.get("wichtig") or 1)}
                               for a in (d.get("agenda") or []) if isinstance(a, dict)][:10],
                    "rueckblick": short(d.get("rueckblick"), 240) if d.get("rueckblick") else None,
                    "gruesse": {k: short(v, 220) for k, v in (d.get("gruesse") or {}).items() if k in ("morgen", "mittag", "nachmittag", "abend", "nacht", "wochenende") and v},
                    "sprueche": [short(x, 100) for x in (d.get("sprueche") or []) if x][:8],
                    "motivation": short(d.get("motivation"), 160)})
        print(f"Desk: {len(tipps)} Tipps, persönlich: {list(res['persoenlich'])}, Agenda {len(res['agenda'])}")
    except Exception as e:
        print(f"::warning::Desk-KI fehlgeschlagen: {str(e)[:250]}")
        old = load("desk.json", None)
        if old and old.get("ki") and old.get("datum") == TODAY:  # heutige KI-Tipps behalten
            return
        fall = [enrich({"ticker": p["ticker"], "name": p["ticker"], "region": "US", "richtung": p["seite"], "titel": f"{p['ticker']} – Score {p['score']}/10",
                        "idee": p.get("these"), "conviction": max(1, min(5, round((p.get("score") or 5) / 2))), "horizont": "Swing (Tage)"}) for p in picks]
        res.update({"gruss": f"Guten Morgen, {s} und {m}! Hier sind die Setups aus unserem Screening.", "headline": "MORNING SETUPS",
                    "stimmung": {"wert": 50, "label": "Neutral", "text": emp.get("gesamt") or ""}, "fokus": [], "tipps": [t for t in fall if t],
                    "persoenlich": {}, "agenda": [], "rueckblick": None, "motivation": "Plan the trade, trade the plan."})

    # Historie fortschreiben (heutige Einträge ersetzen, 60 Tage behalten)
    keep = (NOW - timedelta(days=60)).strftime("%Y-%m-%d")
    history = [h for h in history if h["datum"] != TODAY and h["datum"] >= keep]
    for t in res["tipps"] + list(res["persoenlich"].values()):
        if not any(h["datum"] == TODAY and h["ticker"] == t["ticker"] for h in history):
            history.append({k: t[k] for k in ("ticker", "name", "richtung", "kurs", "stop", "ziel")} | {"datum": TODAY})
    with open(os.path.join(OUT, "desk_history.json"), "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False)
    with open(os.path.join(OUT, "desk.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
