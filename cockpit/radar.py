"""Schnell-Radar: Nachrichten aus der Quelle, bevor sie in den Medien stehen.

Läuft im Live-Dauerlauf jede Minute (Reddit alle 10 Minuten):
- SEC EDGAR (US-Börsenaufsicht, sekundenaktuell): Fusionsunterlagen (Form 425), Übernahmeangebote (SC TO-T),
  Großaktionäre/Aktivisten (SC 13D) und 8-K-Pflichtmitteilungen (Quartalszahlen, Chefwechsel, Insolvenz, Bilanzkorrektur)
  – nur bei Firmen ab einer Mindestgröße.
- PR Newswire: Pressemitteilungen direkt von den Firmen (Übernahmen, Zulassungen, Prognosen) mit Börsenkürzel.
- Reddit (über ApeWisdom): plötzlicher Ansturm an Erwähnungen einer Aktie in WallStreetBets & Co.
Zu jedem Ereignis schreibt die KI (Haiku, ohne Tools, nur mit dem Originaltext) Meldung, erwartete Marktreaktion
(Richtung, Stärke, betroffene Werte) und einen Tipp. Ohne KI-Kontingent gibt es eine nüchterne Regel-Meldung.
"""
import hashlib, html, json, math, os, re, time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import meldungen as M

SEC_UA = {"User-Agent": "markt-cockpit research-script research@example.com", "Accept-Encoding": "gzip, deflate"}
SEC_FEED = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type={}&count=40&output=atom"
PRN = ["https://www.prnewswire.com/rss/financial-services-latest-news/acquisitions-mergers-and-takeovers-list.rss",
       "https://www.prnewswire.com/rss/news-releases-list.rss"]
APE = "https://apewisdom.io/api/v1.0/filter/all-stocks/page/1"
TRADESTIE = "https://tradestie.com/api/v1/apps/reddit"
KI_PRO_TAG = 25
FRISCH_MIN = 45  # ältere Einträge (z. B. beim Start) nicht mehr melden

# (Formular, 8-K-Punkt) → Mindest-Börsenwert und Art
SEC_REGELN = {
    ("425", None): (1e9, "Fusion"),
    ("SC TO-T", None): (5e8, "Übernahmeangebot"),
    ("SC 13D", None): (2e9, "Großaktionär"),
    ("8-K", "1.03"): (1e9, "Insolvenz"),
    ("8-K", "2.02"): (5e10, "Quartalszahlen"),
    ("8-K", "4.02"): (2e9, "Bilanzkorrektur"),
    ("8-K", "5.02"): (2e10, "Chefwechsel"),
}
SPAM = re.compile(r"class action|investors? (who|with|have)|lead plaintiff|deadline|investor alert|securities fraud|shareholder rights|law firm|lawsuit|reminds|announces investigation", re.I)
WICHTIG = re.compile(r"acquir|merger|definitive agreement|tender offer|takeover|buyout|FDA|approv|guidance|outlook|recall|bankrupt|chapter 11|strategic alternatives|"
                     r"chief executive|CEO|record (revenue|quarter)|preliminary|restat|investigation by|halt|delist|spin-?off|split", re.I)
TICKER_RE = re.compile(r"\((?:NYSE|NASDAQ|Nasdaq|NYSE American|NYSE Arca)\s*:\s*([A-Z][A-Z.\-]{0,5})\)")
ETF = {"SPY", "QQQ", "IWM", "DIA", "VOO", "VTI", "TQQQ", "SQQQ", "UVXY", "VIX", "ARKK", "SOXL", "SOXS", "TLT", "GLD", "SLV", "XLF", "XLE", "SPXL", "SPXS", "TSLL", "NVDL"}

_CIK, _MCAP, _PREIS = {}, {}, {}


# ---------- kleine Hilfen ----------
def _get(url, headers=None, timeout=12):
    import requests
    r = requests.get(url, headers=headers or M.UA, timeout=timeout)
    r.raise_for_status()
    return r


def cik_ticker():
    """SEC-Firmennummer → (Ticker, Name). Einmal pro Lauf geladen."""
    if not _CIK:
        for v in _get("https://www.sec.gov/files/company_tickers.json", SEC_UA, 20).json().values():
            _CIK.setdefault(int(v["cik_str"]), (v["ticker"].replace(".", "-"), v["title"]))
    return _CIK


def boersenwert(sym):
    t, v = _MCAP.get(sym, (0, None))
    if time.time() - t < 6 * 3600:
        return v
    try:
        import yfinance as yf
        v = float(yf.Ticker(sym).fast_info["marketCap"] or 0)
    except Exception:
        v = 0.0
    _MCAP[sym] = (time.time(), v)
    return v


def preis(sym):
    """Aktueller Kurs (5 Minuten zwischengespeichert) – Grundlage für „Auswirkung seit der Meldung“."""
    t, v = _PREIS.get(sym, (0, None))
    if v is not None and time.time() - t < 300:
        return v
    try:
        import yfinance as yf
        fi = yf.Ticker(sym).fast_info
        v = (float(fi["lastPrice"]), float(fi["previousClose"]), fi.get("currency") or "")
    except Exception:
        v = (None, None, "")
    _PREIS[sym] = (time.time(), v)
    return v


def _txt(h, n=3500):
    h = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", h)
    h = re.sub(r"(?s)<[^>]+>", " ", h)
    return re.sub(r"\s+", " ", html.unescape(h)).strip()[:n]


def _frisch(dt, jetzt):
    return dt and jetzt - dt <= timedelta(minutes=FRISCH_MIN)


# ---------- Quellen ----------
def sec_ereignisse(R, jetzt):
    out = []
    cik = cik_ticker()
    for form in ("425", "SC TO-T", "SC 13D", "8-K"):
        try:
            x = _get(SEC_FEED.format(form.replace(" ", "+")), SEC_UA).text
        except Exception as e:
            M.log(f"::warning::SEC {form}: {str(e)[:100]}")
            continue
        for e in re.findall(r"<entry>(.*?)</entry>", x, re.S):
            titel = html.unescape(re.search(r"<title>(.*?)</title>", e, re.S).group(1))
            m = re.match(r"(.+?) - (.+?) \((\d{10})\) \((\w[\w ]*)\)", titel)
            if not m or m.group(1).strip() != form:
                continue
            summ = re.sub(r"<[^>]+>", " ", html.unescape((re.search(r"<summary[^>]*>(.*?)</summary>", e, re.S) or [None, ""])[1]))
            acc = (re.search(r"AccNo:\s*([\d-]+)", summ) or [None, ""])[1]
            try:
                dt = datetime.fromisoformat(re.search(r"<updated>(.*?)</updated>", e).group(1))
            except Exception:
                continue
            rolle = m.group(4)
            schluessel = f"sec-{acc}-{rolle}"
            if not acc or schluessel in R["gesehen"]:
                continue
            if not _frisch(dt, jetzt):
                R["gesehen"][schluessel] = jetzt.isoformat(timespec="minutes")
                continue
            if form in ("425", "SC TO-T", "SC 13D") and rolle != "Subject":
                continue  # bei Übernahmen zählt das Ziel (Subject)
            punkte = re.findall(r"Item (\d\.\d\d)", summ)
            regel = next(((SEC_REGELN[(form, p)], p) for p in punkte if (form, p) in SEC_REGELN), None) if form == "8-K" else ((SEC_REGELN.get((form, None))), None)
            if not regel or not regel[0]:
                continue
            (minwert, art), punkt = regel
            tk = cik.get(int(m.group(3)))
            R["gesehen"][schluessel] = jetzt.isoformat(timespec="minutes")
            if not tk:
                continue
            sym, name = tk
            sperre = R["sec_tk"].get(f"{sym}-{art}")
            if sperre and sperre >= (jetzt - timedelta(days=30)).isoformat():
                continue  # Fusionen erzeugen wochenlang weitere 425-Unterlagen – nur die erste zählt
            mcap = boersenwert(sym)
            if mcap < minwert:
                continue
            if form in ("425", "SC TO-T", "SC 13D") and schon_frueher(int(m.group(3)), form, dt):
                R["sec_tk"][f"{sym}-{art}"] = jetzt.isoformat(timespec="minutes")
                continue  # laufender Deal: frühere Unterlagen derselben Art – keine neue Nachricht
            R["sec_tk"][f"{sym}-{art}"] = jetzt.isoformat(timespec="minutes")
            link = (re.search(r'href="(.*?)"', e) or [None, ""])[1]
            out.append({"typ": "sec", "art": art, "form": form + (f" Punkt {punkt}" if punkt else ""), "s": sym, "n": M.kurzname(name),
                        "mcap": mcap, "z": dt.astimezone(timezone.utc).isoformat(timespec="seconds"), "u": link, "text": dokument_text(link)})
    return out


def schon_frueher(cik, form, dt):
    """Gab es für diese Firma in den 120 Tagen davor schon ein Formular dieser Art? (SEC-Einreichungsliste)"""
    try:
        r = _get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", SEC_UA).json()["filings"]["recent"]
    except Exception:
        return False
    tag, grenze = dt.strftime("%Y-%m-%d"), (dt - timedelta(days=120)).strftime("%Y-%m-%d")
    return any(f.startswith(form) and grenze <= d < tag for f, d in zip(r.get("form", []), r.get("filingDate", [])))


def dokument_text(index_url):
    """Aus der SEC-Indexseite die Pressemitteilung (Anlage 99.1) oder das Hauptdokument lesen."""
    try:
        idx = _get(index_url, SEC_UA).text
        zeilen = re.findall(r'<tr[^>]*>(.*?)</tr>', idx, re.S)
        links = []
        for z in zeilen:
            a = re.search(r'href="(?:/ix\?doc=)?(/Archives/[^"]+\.htm)"', z)
            if a:
                rang = 1 if re.search(r">\s*EX-99", z) else 2 if re.search(r">\s*(8-K|425|SC TO-T|SC 13D)\s*<", z) else 3
                links.append((rang, a.group(1)))
        links.sort()
        if not links:
            return ""
        t = _txt(_get("https://www.sec.gov" + links[0][1], SEC_UA).text, 40000)
        m = re.search(r"Item\s+\d\.\d\d", t) if links[0][0] == 2 else None  # Deckblatt überspringen
        return t[m.start():][:3500] if m else t[:3500]
    except Exception as e:
        M.log(f"::warning::SEC-Dokument: {str(e)[:100]}")
        return ""


def prn_ereignisse(R, jetzt):
    out = []
    for i, url in enumerate(PRN):
        try:
            x = _get(url).text
        except Exception as e:
            M.log(f"::warning::PR Newswire: {str(e)[:100]}")
            continue
        for it in re.findall(r"<item>(.*?)</item>", x, re.S):
            t = html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(r"<title>(.*?)</title>", it, re.S) or [None, ""])[1])).strip()
            d = _txt((re.search(r"<description>(.*?)</description>", it, re.S) or [None, ""])[1], 900)
            link = (re.search(r"<link>(.*?)</link>", it, re.S) or [None, ""])[1].strip()
            try:
                dt = parsedate_to_datetime(re.search(r"<pubDate>(.*?)</pubDate>", it).group(1))
            except Exception:
                continue
            schluessel = "prn-" + hashlib.sha1(link.encode()).hexdigest()[:12]
            if schluessel in R["gesehen"]:
                continue
            R["gesehen"][schluessel] = jetzt.isoformat(timespec="minutes")
            if not _frisch(dt, jetzt) or SPAM.search(t) or (i == 1 and not WICHTIG.search(t + " " + d)):
                continue
            tks = list(dict.fromkeys(TICKER_RE.findall(t + " " + d)))[:3]
            minwert = 5e8 if i == 0 else 2e9
            tks = [s for s in tks if boersenwert(s) >= minwert]
            if not tks:
                continue
            out.append({"typ": "pr", "art": "Pressemitteilung", "s": tks[0], "andere": tks[1:], "n": "", "mcap": boersenwert(tks[0]),
                        "z": dt.astimezone(timezone.utc).isoformat(timespec="seconds"), "u": link, "titel_roh": t, "text": d})
    return out


def buzz(R, live, jetzt):
    """Reddit-Erwähnungen (WallStreetBets & Co.): Top-Liste für die App und plötzliche Ausschläge."""
    try:
        rows = _get(APE).json().get("results", [])
    except Exception as e:
        M.log(f"::warning::Reddit-Radar: {str(e)[:100]}")
        return []
    try:
        senti = {r["ticker"]: r for r in _get(TRADESTIE).json()}
    except Exception:
        senti = {}
    liste, out = [], []
    for r in rows:
        s, name = r.get("ticker", ""), html.unescape(r.get("name") or "")
        if not s or s in ETF or re.search(r"\bETF\b|Trust|Fund|Index", name):
            continue
        m, m0 = int(r.get("mentions") or 0), int(r.get("mentions_24h_ago") or 0)
        rk, rk0 = int(r.get("rank") or 999), int(r.get("rank_24h_ago") or 999)
        faktor = m / max(m0, 5)
        se = senti.get(s) or {}
        liste.append({"s": s, "n": M.kurzname(name), "m": m, "m0": m0, "r": rk, "r0": rk0, "f": round(faktor, 1),
                      "st": se.get("sentiment"), "ss": se.get("sentiment_score")})
        tag = jetzt.astimezone(M.BERLIN).strftime("%Y-%m-%d")
        if m >= 50 and (faktor >= 4 or (rk <= 10 and rk0 - rk >= 20)) and R["buzz"].get(s, "") < (jetzt - timedelta(days=2)).isoformat():
            if boersenwert(s) < 3e8:
                continue
            R["buzz"][s] = jetzt.isoformat(timespec="minutes")
            out.append({"typ": "buzz", "art": "Reddit-Ansturm", "s": s, "n": M.kurzname(name), "mcap": boersenwert(s), "z": jetzt.astimezone(timezone.utc).isoformat(timespec="seconds"),
                        "u": f"https://www.reddit.com/search/?q=%24{s}&sort=new", "daten": {"erwaehnungen_24h": m, "erwaehnungen_vortag": m0, "rang": rk, "rang_vortag": rk0,
                                                                                              "stimmung": se.get("sentiment"), "stimmung_wert": se.get("sentiment_score")}, "tag": tag})
    liste.sort(key=lambda x: (-min(x["f"], 20) * math.log(x["m"] + 1)))
    live["buzz"] = {"stand": jetzt.astimezone(timezone.utc).isoformat(timespec="minutes"), "liste": liste[:15]}
    return out[:3]


# ---------- KI ----------
IMPACT_REGELN = """- erwartung: höchstens 90 Zeichen: die erwartete Marktreaktion konkret, mit Richtung und grober Größenordnung für die Aktie
  und – wenn klar – für Konkurrenten/Branche (z. B. „Aktie Richtung Angebotspreis 42 $ (+25 %), Branchenwerte +2–5 %“).
  Ist die Bewegung schon passiert: wie es wahrscheinlich weitergeht („Großteil eingepreist, eher seitwärts“).
- impact: "hoch", "mittel" oder "gering" (wie stark bewegt das die Aktie/den Markt).
- impact_richtung: "steigt", "faellt" oder "gemischt" (für die Hauptaktie).
- betroffen: bis zu 3 andere börsennotierte Werte, die mitziehen oder leiden dürften, als [{"ticker": "Yahoo-Ticker", "richtung": "steigt|faellt"}] – nur wenn du sicher bist, sonst []."""


def ki_schreiben(items):
    import ki
    prompt = f"""Du bist der Trading-Analyst von Simon und Max (private Trader, Long und Short, auch mit Hebel). Sie wollen als ERSTE handeln.
Hier sind frische Ereignisse direkt aus der Quelle (JSON). Schreibe zu jedem relevanten Ereignis eine Meldung auf Deutsch, klar und ohne Floskeln.

Regeln:
- Nutze NUR die Fakten aus "text", "titel_roh" und "daten". Erfinde keine Zahlen, Gründe oder Namen. Unklares als unklar benennen.
- typ "sec": Pflichtmitteilung an die US-Börsenaufsicht ("art" sagt, worum es geht). Lies den Text und fasse das Wesentliche zusammen
  (bei Quartalszahlen: Umsatz, Gewinn je Aktie, Prognose, wenn im Text). relevant = false, wenn nichts Kursbewegendes drinsteht.
- typ "pr": Pressemitteilung der Firma. relevant = false bei Routine (Konferenzteilnahme, kleine Personalien, Werbung).
- typ "buzz": plötzlicher Ansturm auf Reddit. Erkläre aus den Schlagzeilen, warum (keine = „Grund unklar, möglicher Hype“), und bewerte,
  ob Substanz dahintersteckt oder nur Hype (Kursbewegung und Börsenwert beachten). Bei reinem Hype: Vorsicht beim Hinterherlaufen nennen.
- typ "insider": ein Vorstand, Aufsichtsrat oder Großaktionär hat mit eigenem Geld Aktien über die Börse gekauft (SEC Form 4, "daten").
  Ordne ein: Wer (Chef/Finanzchef wiegt am meisten), wie viel (absolut und gemessen am Börsenwert), kaufen mehrere Insider (insider_14_tage)?
  Insiderkäufe gelten als eines der besseren Signale, weil Insider aus vielen Gründen verkaufen, aber nur aus einem kaufen. Nenne Handelstag.
  relevant = false bei kleinen, symbolischen Käufen.
- typ "fonds": ein bekannter Investor hat sein Quartalsdepot gemeldet (SEC 13F). Achtung: Stand Quartalsende, bis 45 Tage alt.
  Fasse die wichtigsten Käufe/Verkäufe zusammen und sag, ob ein Nachkaufen heute noch Sinn ergibt.
- titel: höchstens 70 Zeichen, Firma + Kern.
- was: 1–2 Sätze, was passiert ist.
- markt: 1–2 Sätze, was das für Aktie, Konkurrenten, Branche oder Markt heißt.
- tipp: 1–2 Sätze, konkreter Trade (Long/Short, auch auf Profiteure), Einstiegsidee, größtes Risiko bzw. wo der Stopp hingehört.
{IMPACT_REGELN}
- richtung: "long", "short" oder "abwarten".
- Höchstens 90 Wörter pro Meldung (ohne erwartung). Zahlen deutsch (Komma, „Mrd.“).

Ereignisse:
{json.dumps(items, ensure_ascii=False)}

Antworte NUR mit JSON: {{"meldungen": [{{"id": "...", "relevant": true, "titel": "...", "was": "...", "markt": "...", "tipp": "...", "richtung": "...",
"erwartung": "...", "impact": "...", "impact_richtung": "...", "betroffen": []}}]}}"""
    return ki.ask(prompt, timeout=240).get("meldungen", [])


def impact_aus(t, quotes=None):
    """Erwartete Auswirkung aus der KI-Antwort prüfen (nur echte Ticker übernehmen)."""
    import ki
    if not t or not t.get("erwartung"):
        return None
    betroffen = []
    for b in (t.get("betroffen") or [])[:3]:
        s = str((b or {}).get("ticker") or "").strip().upper()
        r = (b or {}).get("richtung")
        if not re.fullmatch(r"[A-Z0-9.\-=^]{1,12}", s) or r not in ("steigt", "faellt"):
            continue
        if (quotes and s in quotes) or preis(s)[0]:
            betroffen.append({"s": s, "r": r})
    return {"erwartet": ki.text(t.get("erwartung"), 110, 20), "staerke": t.get("impact") if t.get("impact") in ("hoch", "mittel", "gering") else "mittel",
            "richtung": t.get("impact_richtung") if t.get("impact_richtung") in ("steigt", "faellt", "gemischt") else "gemischt", "betroffen": betroffen}


REGEL_TEXT = {
    "Fusion": "{n} hat Fusionsunterlagen bei der US-Börsenaufsicht eingereicht (Form 425) – ein Zusammenschluss ist angekündigt oder in Arbeit.",
    "Übernahmeangebot": "Für {n} liegt ein offizielles Übernahmeangebot vor (SEC-Formular SC TO-T).",
    "Großaktionär": "Ein Investor meldet einen Anteil von über 5 % an {n} mit Einflussabsicht (SEC-Formular SC 13D).",
    "Insolvenz": "{n} meldet ein Insolvenzverfahren (8-K Punkt 1.03).",
    "Quartalszahlen": "{n} hat Quartalszahlen veröffentlicht (8-K Punkt 2.02).",
    "Bilanzkorrektur": "{n} meldet, dass frühere Abschlüsse nicht mehr verlässlich sind (8-K Punkt 4.02).",
    "Chefwechsel": "Bei {n} gibt es einen Wechsel an der Spitze (8-K Punkt 5.02).",
    "Reddit-Ansturm": "{n} wird auf Reddit plötzlich stark diskutiert.",
    "Insider-Kauf": "Bei {n} hat ein Insider eigene Aktien über die Börse gekauft (SEC-Formular 4).",
    "Depot-Update": "{n} hat das Quartalsdepot gemeldet (SEC 13F).",
}


def zyklus(jetzt, live, state, push_senden=None, quotes=None, buzz_jetzt=False, fonds_jetzt=False):
    """Ein schneller Durchgang. Gibt die neuen Meldungen zurück (schon in live["meldungen"] eingefügt)."""
    jetzt = jetzt.astimezone(timezone.utc)
    R = state.setdefault("radar", {})
    for k in ("gesehen", "sec_tk", "buzz"):
        R.setdefault(k, {})
    grenze = (jetzt - timedelta(days=3)).isoformat()
    R["gesehen"] = {k: v for k, v in R["gesehen"].items() if v >= grenze}
    tag = jetzt.astimezone(M.BERLIN).strftime("%Y-%m-%d")
    if R.get("tag") != tag:
        R.update(tag=tag, ki=0)

    import insider
    ev = []
    for quelle in (sec_ereignisse, prn_ereignisse, insider.insider_ereignisse):
        try:
            ev += quelle(R, jetzt)
        except Exception as e:
            M.log(f"::warning::Radar {quelle.__name__}: {str(e)[:140]}")
    if buzz_jetzt:
        try:
            ev += buzz(R, live, jetzt)
        except Exception as e:
            M.log(f"::warning::Radar buzz: {str(e)[:140]}")
    if fonds_jetzt:
        try:
            ev += insider.fonds_pruefen(R, jetzt)
        except Exception as e:
            M.log(f"::warning::Radar 13F: {str(e)[:140]}")
    live["insider"] = insider.insider_liste(R)
    live["fonds"] = insider.fonds_liste(R)
    if not ev:
        return []

    items = []
    for i, e in enumerate(ev[:6]):
        k, vk, w = preis(e["s"])
        e["k"], e["w"] = k, w
        e["p"] = round((k / vk - 1) * 100, 2) if k and vk else None
        it = {"id": f"e{i}", "typ": e["typ"], "art": e["art"], "firma": e["n"] or e["s"], "ticker": e["s"], "boersenwert_mrd": round(e["mcap"] / 1e9, 1),
              "veraenderung_heute_prozent": e["p"]}
        if e.get("titel_roh"):
            it["titel_roh"] = e["titel_roh"]
        if e.get("text"):
            it["text"] = e["text"][:3000]
        if e.get("daten"):
            it["daten"] = e["daten"]
        if e["typ"] == "buzz":
            it["schlagzeilen"] = [f"{x['t']} ({x['q']})" for x in M.schlagzeilen(e["s"])]
        items.append(it)
    texte = {}
    if (os.getenv("CLAUDE_CODE_OAUTH_TOKEN") or os.getenv("COCKPIT_KI_LOKAL")) and R["ki"] < KI_PRO_TAG:
        R["ki"] += 1
        try:
            texte = {m.get("id"): m for m in ki_schreiben(items)}
        except Exception as ex:
            M.log(f"::warning::Radar-KI: {str(ex)[:160]}")
    import ki
    spx = ((quotes or {}).get("^GSPC") or [None])[0]
    neue = []
    for i, e in enumerate(ev[:6]):
        t = texte.get(f"e{i}")
        if texte and (not t or not t.get("relevant")):
            continue  # die KI hat das Ereignis als unwichtig eingestuft
        if not texte and e["typ"] == "pr":
            continue  # Pressemitteilungen ohne KI-Prüfung nicht melden (zu viel Routine)
        name = e["n"] or (t or {}).get("firma") or e["s"]
        titel = ki.text((t or {}).get("titel"), 90, 14) or f"{name}: {e['art']}"
        m = {"id": f"{tag}-{e['typ']}-{e['s']}-{hashlib.sha1((e.get('u') or e['z']).encode()).hexdigest()[:6]}",
             "z": jetzt.isoformat(timespec="minutes"), "quelle_z": e["z"], "typ": e["typ"], "art": e["art"], "schnell": True,
             "s": e["s"], "n": name, "p": e["p"], "k": e["k"], "w": e["w"], "titel": titel,
             "was": ki.text((t or {}).get("was"), 400, 50) or REGEL_TEXT.get(e["art"], "").format(n=name) or (e.get("titel_roh") or ""),
             "markt": ki.text((t or {}).get("markt"), 400, 50), "tipp": ki.text((t or {}).get("tipp"), 400, 50),
             "richtung": (t or {}).get("richtung") if (t or {}).get("richtung") in ("long", "short", "abwarten") else "",
             "ki": bool(t), "impact": impact_aus(t, quotes),
             "basis": {"k": e["k"], "spx": spx, "z": jetzt.isoformat(timespec="minutes")} if e["k"] else None,
             "quellen": [{"t": {"sec": f"SEC-Mitteilung {e.get('form', '')}", "pr": e.get("titel_roh") or "Pressemitteilung",
                                "buzz": f"Reddit: {e.get('daten', {}).get('erwaehnungen_24h', '?')} Erwähnungen in 24 h (Vortag {e.get('daten', {}).get('erwaehnungen_vortag', '?')})",
                                "insider": f"Form 4: {e.get('titel_roh', '')}", "fonds": f"13F: {e.get('titel_roh', '')}"}[e["typ"]][:140],
                          "q": {"sec": "SEC EDGAR", "pr": "PR Newswire", "buzz": "ApeWisdom / Reddit", "insider": "SEC EDGAR", "fonds": "SEC EDGAR"}[e["typ"]], "u": e.get("u", ""), "z": e["z"][:16]}]}
        if e["typ"] in ("buzz", "insider"):
            m[e["typ"]] = e["daten"]
        if e["typ"] == "fonds":
            m["n"] = e["n"]  # der Investor, nicht die gekaufte Firma
        neue.append(m)
    if not neue:
        return []
    alte = {m["id"] for m in live.get("meldungen", [])}
    neue = [m for m in neue if m["id"] not in alte]
    live["meldungen"] = (neue + live.get("meldungen", []))[:40]
    M.log(f"Radar: {len(neue)} neu: " + " | ".join(m["titel"] for m in neue))
    laut = [m for m in neue if (m.get("impact") or {}).get("staerke") in ("hoch", "mittel") or (not m["ki"] and m["typ"] in ("sec", "insider", "fonds"))]
    if push_senden and laut and state.get("pushes", 0) < M.MAX_PUSH_PRO_TAG:
        neue_alle, neue = neue, laut
        state["pushes"] = state.get("pushes", 0) + 1
        if len(neue) == 1:
            m = neue[0]
            body = m["was"] + (f" → {m['impact']['erwartet']}" if m.get("impact") else "")
            push_senden({"title": "⚡ " + m["titel"], "body": body[:230], "url": f"#m={m['id']}"})
        else:
            push_senden({"title": f"⚡ {len(neue)} Eilmeldungen", "body": " · ".join(m["titel"] for m in neue)[:230], "url": "#meldungen"})
        neue = neue_alle
    return neue


def auswirkung_nachfuehren(live, quotes):
    """Bei jeder Meldung festhalten, was seitdem passiert ist (Aktie, Markt, betroffene Werte)."""
    spx = ((quotes or {}).get("^GSPC") or [None])[0]
    jetzt = datetime.now(timezone.utc)
    n = 0
    for m in live.get("meldungen", []):
        b = m.get("basis")
        if not b or not b.get("k") or not m.get("s"):
            continue
        if m["z"] < (jetzt - timedelta(days=3)).isoformat():
            continue
        q = (quotes or {}).get(m["s"])
        k = q[0] if q else None
        if k is None:
            if n >= 12:
                continue
            n += 1
            k = preis(m["s"])[0]
        if not k:
            continue
        j = {"k": round(k, 4), "seit": round((k / b["k"] - 1) * 100, 2), "z": jetzt.isoformat(timespec="minutes")}
        if spx and b.get("spx"):
            j["markt"] = round((spx / b["spx"] - 1) * 100, 2)
        bt = []
        for x in ((m.get("impact") or {}).get("betroffen") or []):
            if "k0" not in x:
                q0 = (quotes or {}).get(x["s"])
                x["k0"] = q0[0] if q0 else preis(x["s"])[0]
            q1 = (quotes or {}).get(x["s"])
            k1 = q1[0] if q1 else preis(x["s"])[0]
            if x.get("k0") and k1:
                bt.append({"s": x["s"], "seit": round((k1 / x["k0"] - 1) * 100, 2)})
        if bt:
            j["betroffen"] = bt
        m["jetzt"] = j
