"""Morning Desk für Simon & Max: gemeinsames Briefing mit Trade-Ideen (Long/Short, international).
Claude Haiku (ohne Tools, nach den Regeln in ki.py) liefert Ideen und Texte nur aus unseren Daten und Schlagzeilen;
Kurse, Stops, Ziele und Scorecard rechnet dieses Skript selbst aus Yahoo-Finance-Daten nach.
Unveränderte Daten → letztes Briefing bleibt. Über dem Tageslimit oder bei Fehlern → regelbasierte Tipps (Grundtexte).
Schreibt out/desk.json und führt out/desk_history.json fort."""
import json, os, re, ssl, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import certifi
ssl._create_default_https_context = lambda *a, **k: ssl.create_default_context(cafile=certifi.where())
import pandas as pd
import yfinance as yf

import ki

HERE = ki.HERE
OUT = ki.OUT
T = ki.text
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


def enrich(t, quellen=()):
    """Trade-Idee mit echten Kursen, Stop (1,5×ATR) und Ziel (3×ATR → Chance/Risiko 2:1) versehen."""
    sym = str(t.get("ticker", "")).strip().upper()
    q = quote(sym) if sym else None
    if not q:
        return None
    long_ = str(t.get("richtung", "long")).lower() != "short"
    k, atr = q["kurs"], q["atr"]
    stop, ziel = (k - 1.5 * atr, k + 3 * atr) if long_ else (k + 1.5 * atr, k - 3 * atr)
    try:
        conv = max(1, min(5, int(t.get("conviction") or 3)))
    except (TypeError, ValueError):
        conv = 3
    return {"ticker": sym, "name": T(t.get("name") or sym, 50), "region": T(t.get("region"), 8),
            "richtung": "long" if long_ else "short", "seite": "long" if long_ else "short",
            "titel": T(t.get("titel"), 70), "idee": T(t.get("idee"), 600), "katalysator": T(t.get("katalysator"), 400),
            "risiko": T(t.get("risiko"), 400), "horizont": T(t.get("horizont"), 30), "conviction": conv,
            "warum_geheim": T(t.get("warum_geheim"), 400) or None,
            "quellen": ki.quellen_aus(t.get("quellen"), list(quellen)), "kurs": k, "waehrung": q["waehrung"], "kurs_datum": q["datum"],
            "tag_pct": q["tag_pct"], "perf_5t": q["perf_5t"], "atr_pct": atr / k * 100, "stop": stop, "ziel": ziel,
            "stop_abstand_pct": 1.5 * atr / k * 100, "ziel_pct": 3 * atr / k * 100, "crv": 2.0}


def scorecard(history):
    """Wie liefen die Tipps der letzten 7 Tage? Prüft Tag für Tag, ob zuerst Stop oder Ziel erreicht wurde."""
    res = []
    cutoff = (NOW - timedelta(days=8)).strftime("%Y-%m-%d")
    for e in [x for x in history if cutoff <= x["datum"] < TODAY]:
        try:
            h = hist(e["ticker"], "1mo")
            tage = h.index.strftime("%Y-%m-%d")
            # Gezählt wird ab dem Handelstag NACH dem Kurs, zu dem der Tipp gegeben wurde. Bei Aktien ist das der Tag des Tipps selbst
            # (Tipp morgens zum Schlusskurs des Vortags) – der wurde früher übersprungen.
            ref = e.get("kurs_datum")
            if not ref:  # ältere Einträge: Tag suchen, dessen Schlusskurs der Tipp-Kurs war
                treffer = [d for d, c in zip(tage, h["Close"]) if d <= e["datum"] and abs(float(c) / e["kurs"] - 1) < 1e-4]
                ref = treffer[-1] if treffer else e["datum"]
            schluss = h["Close"][tage >= ref]  # letzter Schlusskurs seit dem Tipp (bei Gold, Öl, Währungen, Krypto zählt auch der Tipp-Tag selbst)
            h = h[tage > ref]
            long_ = e["richtung"] == "long"
            status, exitp = "offen", None
            for _, r in h.iterrows():
                if (long_ and r["Low"] <= e["stop"]) or (not long_ and r["High"] >= e["stop"]):
                    status, exitp = "Stop", e["stop"]; break
                if (long_ and r["High"] >= e["ziel"]) or (not long_ and r["Low"] <= e["ziel"]):
                    status, exitp = "Ziel", e["ziel"]; break
            last = exitp if exitp is not None else (float(schluss.iloc[-1]) if len(schluss) else e["kurs"])
            perf = (last / e["kurs"] - 1) * 100 * (1 if long_ else -1)
            res.append({**{k: e[k] for k in ("datum", "ticker", "name", "richtung", "kurs")}, "jetzt": last, "perf_pct": perf, "status": status})
        except Exception as ex:
            print("Scorecard", e.get("ticker"), ex, file=sys.stderr)
    return res


def rotation(history, old):
    """Abwechslung: Was 3 Tage am Stück Tipp war, ist heute gesperrt – außer Simon oder Max haben es in der App behalten.
    Die Geheimtipps von gestern sind heute gesperrt. Behaltene Tipps führt der Live-Dienst selbst weiter."""
    behalten, aussortiert = set(), set()
    try:
        import requests
        lv = requests.get("https://raw.githubusercontent.com/kzr5wwhnyt-oss/markt-cockpit/live/live.json", timeout=15).json()
        behalten = {t["ticker"] for t in (lv.get("tipps") or {}).get("liste", []) if t.get("behalten")}
        aussortiert = {r["ticker"] for r in (lv.get("tipps") or {}).get("raus", []) if "aussortiert" in r.get("grund", "")} | set((lv.get("tipps") or {}).get("aussortiert", []))
    except Exception as e:
        print("Rotation: live.json nicht lesbar", e, file=sys.stderr)
    tage = sorted({h["datum"] for h in history if h["datum"] < TODAY})[-3:]
    gesperrt = set()
    if len(tage) == 3:
        gesperrt = set.intersection(*({h["ticker"] for h in history if h["datum"] == d} for d in tage))
    geheim_gestern = {t["ticker"] for t in ((old or {}).get("geheimtipps") or [])}
    return gesperrt | behalten | aussortiert, geheim_gestern, behalten


def geheim_regel(underdogs):
    """Regelbasierte Geheimtipps (ohne KI): Firmen mit der größten Analysten-Zuversicht und dem höchsten Kursziel-Abstand."""
    def score(e):
        a = e.get("analysten") or {}
        up = (a.get("ziel_mittel") / e["kurs"] * 100 - 100) if a.get("ziel_mittel") and e.get("kurs") else 0
        return (a.get("positiv_pct") or 0) + up
    best = sorted([e for e in underdogs if e["art"] == "firma"], key=score, reverse=True)[:2]
    out = []
    for e in best:
        a = e.get("analysten") or {}
        up = (a.get("ziel_mittel") / e["kurs"] * 100 - 100) if a.get("ziel_mittel") else 0
        t = enrich({"ticker": e["ticker"], "name": e["name"], "region": "US", "richtung": "long", "titel": f"{e['name'][:30]}: Kursziel {up:+.0f} %",
                    "idee": (e.get("texte") or {}).get("warum") or "", "conviction": 3, "horizont": "Position (Wochen)", "quellen": ["K"],
                    "warum_geheim": f"Kleinerer Wert ({(e.get('boersenwert') or 0) / 1e9:.0f} Mrd $ Börsenwert), {a.get('positiv_pct') or 0:.0f} % der Analysten positiv."})
        if t:
            out.append(t)
    return out


def letzter_handelstag(board):
    """Der Desk entsteht vor Börsenbeginn: Die Kurse sind vom letzten Handelstag – dann darf nicht „heute“ stehen."""
    WT = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
    tage = sorted(str(b.get("datum", ""))[:10] for b in board if b.get("gruppe") in ("US", "EU") and b.get("datum"))
    if not tage or tage[-1] >= TODAY:
        return ""
    d = datetime.strptime(tage[-1], "%Y-%m-%d")
    return (f"WICHTIG: Heute wurde an den Börsen noch nicht gehandelt. Die Kurse sind vom letzten Handelstag ({WT[d.weekday()]}, {d:%d.%m.}). "
            f"Schreibe für diese Bewegungen nie „heute“, sondern „am {WT[d.weekday()]}“, „gestern“ (nur wenn es wirklich gestern war) oder „zuletzt“. Nur Krypto läuft rund um die Uhr.")


def briefing_regel(board, emp, tipps, geheim):
    """Morning Briefing ohne KI: Fließtext nur aus unseren Zahlen."""
    de = lambda x, d=1: f"{x:+.{d}f}".replace(".", ",").replace("-", "−") + " %"
    b = {x["ticker"]: x for x in board}
    teile = [f"{n} {de(b[t]['tag_pct'])}" for t, n in (("^GSPC", "der S&P 500"), ("^NDX", "der Nasdaq 100"), ("^GDAXI", "der DAX")) if t in b]
    extra = [f"{n} {de(b[t]['tag_pct'])}" for t, n in (("CL=F", "Öl"), ("GC=F", "Gold"), ("BTC-USD", "Bitcoin")) if t in b]
    a1 = ("Zuletzt an den Börsen: " + ", ".join(teile) + "." if teile else "") + (" Dazu " + ", ".join(extra) + "." if extra else "")
    a2 = (emp.get("gesamt") or "").split(". Bei den Einzelwerten")[0].split(". Die Einzelwerte")[0].strip()
    a2 = a2 + "." if a2 and not a2.endswith(".") else a2
    kurz = lambda n: re.sub(r",?\s+(Company|Corporation|Incorporated|Inc\.?|Corp\.?|Holdings?|Group|plc|N\.V\.|\(The\)).*$", "", str(n)).strip()
    ideen = [f"{kurz(t['name'])} ({'Long' if t['richtung'] == 'long' else 'Short'})" for t in tipps[:3]]
    a3 = ("Unsere stärksten Ideen heute: " + ", ".join(ideen) + "." if ideen else "") + \
         (f" Als Geheimtipps stehen {' und '.join(kurz(t['name']) for t in geheim[:2])} auf der Liste." if geheim else "") + " Stops setzen, Plan halten."
    return [T(x, 600) for x in (a1.strip(), a2, a3.strip()) if x]


def write(res, history):
    keep = (NOW - timedelta(days=60)).strftime("%Y-%m-%d")
    history = [h for h in history if h["datum"] != TODAY and h["datum"] >= keep]
    for t in res["tipps"] + res.get("geheimtipps", []):
        history.append({k: t[k] for k in ("ticker", "name", "richtung", "kurs", "stop", "ziel")} | {"datum": TODAY, "kurs_datum": t.get("kurs_datum")})
    with open(os.path.join(OUT, "desk_history.json"), "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False)
    with open(os.path.join(OUT, "desk.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)


def main():
    with ThreadPoolExecutor(8) as ex:
        quotes = list(ex.map(lambda b: quote(b[1]), BOARD))
    board = [{"gruppe": g, "ticker": t, "name": n, **q} for (g, t, n), q in zip(BOARD, quotes) if q]
    history = load("desk_history.json", []) or []
    score = scorecard(history)

    picks_rows = (load("picks.json", {}) or {}).get("rows", [])
    picks = [{k: p.get(k) for k in ("ticker", "seite", "score", "these", "kurs", "perf_1m", "perf_3m")} for p in picks_rows]
    sig = (load("signale.json", {}) or {}).get("rows", [])
    longs = [f"{r['ticker']} ({r['perf_3m']:+.0f}% 3M)" for r in sig if r.get("signal") == "Long"][:15]
    shorts = [f"{r['ticker']} ({r['perf_3m']:+.0f}% 3M)" for r in sig if r.get("signal") == "Short"][:15]
    emp = {r["bereich"]: r.get("text") for r in (load("empfehlung.json", {}) or {}).get("rows", [])}
    termine = (load("termine.json", {}) or {}).get("rows", [])
    tx = load("texte.json", {}) or {}
    info = load("info.json", {}) or {}
    welt = [w["titel"] for w in tx.get("weltlage", [])]
    s, m = PROFIL["namen"][0], PROFIL["namen"][1]

    # Nummerierte Schlagzeilen (Markt + Kandidaten) – Claude darf nur diese als Quelle nennen
    ents = {e["ticker"]: e for e in info.get("entities", [])}
    news = list(info.get("marktnews", [])[:12])
    for p in picks:
        news += (ents.get(p["ticker"]) or {}).get("news", [])[:2]
    news = [n for i, n in enumerate(news) if n.get("titel") and n["titel"] not in [x["titel"] for x in news[:i]]][:20]
    quellen = [{"name": T(n.get("quelle") or "Nachricht", 60), "url": n["link"] if str(n.get("link", "")).startswith("http") else "",
                "datum": str(n.get("datum", ""))[:10]} for n in news]
    gesperrt, geheim_gestern, behalten = rotation(history, load("desk.json", None))
    picks = [p for p in picks if p["ticker"] not in gesperrt]
    underdogs = [e for e in ents.values() if e.get("gruppe") == "underdog" and e["ticker"] not in gesperrt]
    if len([e for e in underdogs if e["ticker"] not in geheim_gestern]) >= 4:
        underdogs = [e for e in underdogs if e["ticker"] not in geheim_gestern]
    ud_info = [{"ticker": e["ticker"], "name": e["name"], "art": e["art"], "sektor": e.get("sektor"), "umsatzwachstum_pct": e.get("umsatzwachstum_pct"),
                "vorjahr_kurs_pct": round((e.get("vorjahr") or {}).get("kurs_pct") or 0), "analysten_positiv_pct": (e.get("analysten") or {}).get("positiv_pct"),
                "kursziel_pct": round(((e.get("analysten") or {}).get("ziel_mittel") or e["kurs"]) / e["kurs"] * 100 - 100) if e.get("kurs") else None,
                "news": [n["titel"] for n in e.get("news", [])[:2]]} for e in underdogs]
    ud_set = {e["ticker"] for e in underdogs}
    erlaubt = sorted(({b["ticker"] for b in board} | {p["ticker"] for p in picks} | {r["ticker"] for r in sig} | set(ents)) - gesperrt)

    fp = ki.fingerprint({"picks": [(p["ticker"], p["seite"], p["score"]) for p in picks], "news": sorted(n["titel"] for n in news),
                         "board": [(b["ticker"], ki.stufe(b["tag_pct"], 1)) for b in board],
                         "score": [(x["ticker"], x["datum"], x["status"]) for x in score], "wochenende": NOW.weekday() >= 5})
    old = load("desk.json", None)
    def behalten(grund):
        old.update({"board": board, "scorecard": score, "status": "behalten"})
        if not old.get("briefing"):
            old["briefing_ki"] = False
            old["briefing"] = briefing_regel(board, emp, old.get("tipps") or [], old.get("geheimtipps") or [])
        with open(os.path.join(OUT, "desk.json"), "w", encoding="utf-8") as f:
            json.dump(old, f, ensure_ascii=False)
        print(f"Desk: {grund} – letztes Briefing bleibt")

    if old and old.get("ki") and old.get("fp") == fp:
        behalten("Daten unverändert")
        return

    res = {"stand": NOW.strftime("%d.%m.%Y %H:%M"), "datum": TODAY, "namen": PROFIL["namen"], "board": board, "scorecard": score,
           "ki": False, "fp": None, "persoenlich": {}, "geheimtipps": [], "status": None}
    d = None
    if ki.rest() >= 1:
        ki.verbrauchen(1)
        heute_termine = [f"{r['ticker']} ({r['name']})" for r in termine if str(r.get("datum", ""))[:10] == TODAY][:10]
        prompt = f"""Heute ist {WT}, der {NOW:%d.%m.%Y}, {NOW:%H:%M} Uhr (Berlin). Du bist der Morning Desk von {s} und {m} –
zwei motivierte Trader, die dieselben Tipps lesen. Stil: angelehnt an ein Bloomberg-Briefing – knackig, energiegeladen, motivierend.
Sprache: {PROFIL['sprache']}. Du darfst {s} und {m} gemeinsam mit Namen ansprechen. Keine Disclaimer.
Gemeinsam: {PROFIL['gemeinsam']} Interessen: {' '.join(PROFIL['personen'].values())}
Jeder einzelne Text höchstens {ki.MAX_WOERTER} Wörter. Nutze AUSSCHLIESSLICH die folgenden Daten, erfinde keine Nachrichten, Termine oder Zahlen.
{"Heute ist Wochenende: Fokus auf Krypto und die Vorschau auf die neue Woche." if NOW.weekday() >= 5 else ""}
{letzter_handelstag(board)}
- Weltbörsen jetzt: {json.dumps([{k: (round(v, 2) if isinstance(v, float) else v) for k, v in b.items() if k in ('name', 'ticker', 'kurs', 'tag_pct', 'perf_5t')} for b in board], ensure_ascii=False)}
- Regelbasierte Kandidaten: {json.dumps(picks, ensure_ascii=False)}
- Trend Long (Top 50 USA): {', '.join(longs)} | Trend Short: {', '.join(shorts)}
- Marktumfeld: {emp.get('gesamt')}
- Weltlage: {'; '.join(welt)}
- Earnings heute: {', '.join(heute_termine) or 'keine'}
- Bilanz unserer letzten Tipps: {json.dumps(score, ensure_ascii=False)}
- Geheimtipp-Kandidaten (kleinere Firmen und Nischen-Themen, die kaum einer auf dem Schirm hat): {json.dumps(ud_info, ensure_ascii=False)}
- Schlagzeilen (nummeriert): {json.dumps([{"nr": i, "titel": n["titel"], "quelle": n.get("quelle")} for i, n in enumerate(news)], ensure_ascii=False)}
Erlaubte Ticker für Tipps: {', '.join(erlaubt)}
Abwechslung: Diese Ticker sind heute gesperrt (3 Tage in Folge Tipp, gestern von Simon oder Max aussortiert, oder laufen schon als behaltener Tipp weiter): {', '.join(sorted(gesperrt)) or 'keine'}.
Mindestens 3 der Tipps sollen Werte sein, die gestern NICHT dabei waren.

Antworte NUR mit einem JSON-Objekt:
{{"gruss": "2 Sätze an {s} und {m} gemeinsam: Worum geht es heute an den Märkten",
 "headline": "max. 70 Zeichen, Deutsch, wie eine knappe Börsen-Schlagzeile",
 "briefing": ["Morning Briefing als Fließtext zum Lesen: genau 3 kurze Absätze, zusammen höchstens {ki.MAX_WOERTER} Wörter, ganze Sätze, keine Aufzählung, keine Anrede mit Namen. Absatz 1: was über Nacht und zuletzt an den Märkten passiert ist (mit den wichtigsten Zahlen aus den Daten). Absatz 2: was heute wichtig wird. Absatz 3: worauf wir heute setzen (unsere stärksten Ideen in Worten) – motivierender Schluss."],
 "stimmung": {{"wert": 0-100 (0 = Panik, 100 = Euphorie), "label": "z. B. Risk-on", "text": "1 Satz"}},
 "fokus": ["3 Punkte: Was heute zählt, je max. 90 Zeichen"],
 "tipps": [5 bis 6 Trade-Ideen aus den erlaubten Tickern, Long und Short gemischt, mindestens 2 außerhalb der US-Einzelaktien (Europa, Asien, Rohstoffe, FX, Krypto):
   {{"ticker": "exakt wie in der Liste", "name": "...", "region": "US|EU|ASIA|FX|CMDTY|CRYPTO", "richtung": "long|short",
     "titel": "max. 50 Zeichen, catchy", "idee": "2 Sätze: das Setup", "katalysator": "1 Satz: was es bewegen kann",
     "risiko": "1 Satz: was dagegen spricht", "horizont": "Intraday|Swing (Tage)|Position (Wochen)", "conviction": 1-5,
     "quellen": [Nummern der passenden Schlagzeilen oder "K" für Kursdaten]}}],
 "geheimtipps": [2 Ideen NUR aus den Geheimtipp-Kandidaten, gleiche Felder wie ein Tipp + "warum_geheim": "1 Satz: warum das kaum einer auf dem Schirm hat"],
 "agenda": [{{"zeit": "HH:MM (nur Uhrzeit, kein Datum)", "was": "nur heutige Termine: feste Börsenzeiten (09:00 Xetra, 15:30 Wall Street, 22:00 US-Schluss) und die Earnings heute", "wichtig": 1-3}}],
 "gruesse": {{"morgen": "1 Satz", "mittag": "1 Satz", "nachmittag": "1 Satz", "abend": "1 Satz", "nacht": "1 Satz", "wochenende": "1 Satz"}}
   – motivierend, mit Bezug zur heutigen Marktlage, ohne Namen,
 "sprueche": ["6 kurze, motivierende Trader-Sprüche, gemischt Deutsch und Englisch, max. 80 Zeichen"],
 "rueckblick": "1 Satz zur Bilanz der letzten Tipps (ehrlich, motivierend) oder null",
 "motivation": "1 kurzer, energiegeladener Schlusssatz"}}
Kurse, Stops und Ziele rechnen wir selbst nach – nenne keine eigenen Kursniveaus."""
        try:
            d = ki.ask(prompt)
        except Exception as e:
            res["status"] = "fehler"
            print(f"::warning::Desk-KI fehlgeschlagen – regelbasierte Tipps: {str(e)[:250]}")
    else:
        res["status"] = "limit"
        print("Desk: Tageslimit erreicht – regelbasierte Tipps")

    if not d and old and old.get("ki") and old.get("datum") == TODAY:
        behalten("kein neuer KI-Text möglich, das Briefing von heute früh ist noch gültig")  # nie ein gutes Briefing durch Regel-Tipps ersetzen
        return
    if d:
        with ThreadPoolExecutor(6) as ex:
            tipps = [t for t in ex.map(lambda t: enrich(t, quellen), [t for t in (d.get("tipps") or []) if isinstance(t, dict)
                                                                          and str(t.get("ticker", "")).upper() not in gesperrt][:7]) if t]
            tipps.sort(key=lambda t: -t["conviction"])  # feste Reihenfolge: stärkste Überzeugung oben
            geheim = [t for t in ex.map(lambda t: enrich(t, quellen), [t for t in (d.get("geheimtipps") or []) if isinstance(t, dict)
                                                                          and str(t.get("ticker", "")).upper() in ud_set][:3]) if t]
        st = d.get("stimmung") or {}
        try:
            wert = max(0, min(100, int(st.get("wert") or 50)))
        except (TypeError, ValueError):
            wert = 50
        absaetze, frei = [], ki.MAX_WOERTER
        for a in (d.get("briefing") if isinstance(d.get("briefing"), list) else [d.get("briefing")]):
            a = T(a, 900, woerter=max(1, frei)) if a and frei > 0 else ""
            if a:
                absaetze.append(a)
                frei -= len(a.split(" "))
        res.update({"ki": True, "fp": fp, "status": "neu", "briefing": absaetze[:4], "geheimtipps": geheim or geheim_regel(underdogs), "gruss": T(d.get("gruss"), 500), "headline": T(d.get("headline"), 90),
                    "stimmung": {"wert": wert, "label": T(st.get("label"), 30), "text": T(st.get("text"), 300)},
                    "fokus": [T(x, 120) for x in (d.get("fokus") or [])][:4], "tipps": tipps,
                    "agenda": [{"zeit": T(a.get("zeit"), 5), "was": T(a.get("was"), 110), "wichtig": a.get("wichtig") if isinstance(a.get("wichtig"), int) else 1}
                               for a in (d.get("agenda") or []) if isinstance(a, dict) and re.fullmatch(r"\d{1,2}:\d{2}", str(a.get("zeit", "")).strip())][:10],
                    "rueckblick": T(d.get("rueckblick"), 300) if d.get("rueckblick") else None,
                    "gruesse": {k: T(v, 300) for k, v in (d.get("gruesse") or {}).items() if k in ("morgen", "mittag", "nachmittag", "abend", "nacht", "wochenende") and v},
                    "sprueche": [T(x, 100) for x in (d.get("sprueche") or []) if x][:8],
                    "motivation": T(d.get("motivation"), 200)})
        print(f"Desk: neu, {len(tipps)} Tipps, Agenda {len(res['agenda'])} · KI-Texte heute noch frei: {ki.rest()}")
    else:
        nm = lambda t: re.sub(r",?\s+(Company|Corporation|Incorporated|Inc\.?|Corp\.?|Holdings?|Group|plc|N\.V\.|\(The\)).*$", "", str((ents.get(t) or {}).get("name") or t)).strip()
        fall = [enrich({"ticker": p["ticker"], "name": nm(p["ticker"]), "region": "US", "richtung": p["seite"], "titel": f"{nm(p['ticker'])}: Screening-Score {p['score']}/10",
                        "idee": p.get("these"), "conviction": max(1, min(5, round((p.get("score") or 5) / 2))), "horizont": "Swing (Tage)", "quellen": ["K"]}) for p in picks]
        res.update({"gruss": f"{s} und {m}, hier sind die Setups aus unserem Screening.", "headline": "SETUPS AM MORGEN", "briefing": [],
                    "stimmung": {"wert": 50, "label": "Neutral", "text": emp.get("gesamt") or ""}, "fokus": [], "tipps": [t for t in fall if t],
                    "agenda": [], "rueckblick": None, "motivation": "Plan the trade, trade the plan.", "geheimtipps": geheim_regel(underdogs)})
    res["briefing_ki"] = bool(res.get("briefing"))
    if not res.get("briefing"):
        res["briefing"] = briefing_regel(board, emp, res.get("tipps") or [], res.get("geheimtipps") or [])
    write(res, history)


if __name__ == "__main__":
    main()
