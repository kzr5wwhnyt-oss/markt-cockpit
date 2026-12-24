"""Meldungen fürs Handy: Markt-Scanner, Übernahme-Radar und Push-Benachrichtigungen.

Läuft im Live-Dauerlauf (.github/live_loop.py) bei jedem Durchgang (tagsüber alle 5 Minuten):
- Markt-Scanner: größte Gewinner/Verlierer am ganzen US-Markt und in Deutschland (ab 1 Mrd. Börsenwert), nicht nur unsere Liste.
- Übernahme-Radar: neue Schlagzeilen zu Übernahmen/Angeboten in Milliardenhöhe (Google News), sobald sie erscheinen.
- Unsere Werte: Sprünge ab 6 % bei den Werten aus der App.
Zu jeder Meldung schreibt die KI (Haiku, ohne Tools, nur unsere Schlagzeilen und Zahlen): was passiert ist, was es für den Markt
heißen kann und einen persönlichen Tipp. Eigenes Tageskontingent KI_PRO_TAG (getrennt von den 15 Texten des Morgen-Updates).
Push: Web Push an die Handys, die Meldungen in der App eingeschaltet haben. Die Anmeldung kommt verschlüsselt über ntfy.sh
(nur mit unserem privaten Schlüssel lesbar) und wird verschlüsselt im Zweig „live“ gespeichert. Nachts (23–7 Uhr) keine Pushes.
"""
import base64, hashlib, html, json, math, os, re, time, urllib.parse
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import yfinance as yf
from yfinance import EquityQuery as Q

BERLIN, NY = ZoneInfo("Europe/Berlin"), ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
NTFY = "https://ntfy.sh/mc-599f7a47786a111ad2341d48"
APP_URL = "https://kzr5wwhnyt-oss.github.io/markt-cockpit/"
KI_PRO_TAG = 20          # KI-Aufrufe pro Tag nur für Meldungen (ein Aufruf schreibt bis zu 6 Meldungen)
MAX_PUSH_PRO_TAG = 15    # danach nur noch in der App (gilt zusammen mit dem Schnell-Radar)
BEHALTEN_TAGE = 3
US = {"NMS", "NYQ", "NGM", "NCM", "ASE", "PCX", "BTS"}
UA = {"User-Agent": "Mozilla/5.0 (Macintosh) markt-cockpit"}
INFO = os.path.join(HERE, "out", "info.json")


def log(*a):
    print(*a, flush=True)


# ---------- Hilfen ----------
def kurzname(n):
    n = re.sub(r"\s{2,}.*$", "", (n or "").strip())  # Xetra-Namen: "TUI AG          N"
    roh = n
    n = re.sub(r",?\s+(Inc\.?|Corp\.?|Corporation|Holdings?|Ltd\.?|plc|PLC|N\.V\.|S\.A\.|SA|SE|AG|Co\.|Company|Group|Technologies|Solutions|Platforms|Therapeutics|& Co\.? KGaA|KGaA)\b\.?", "", n)
    n = re.sub(r"^The\s+", "", n)
    kurz = re.sub(r"[\s,]+$", "", n).strip() or n
    if len(kurz.split()) == 1 and len(kurz) <= 6 and kurz != voll_ohne_rechtsform(roh):
        return voll_ohne_rechtsform(roh)  # „City“, „Hub“ findet niemand – dann den Namen nur ohne Rechtsform („City Therapeutics“, „Hub Group“)
    return kurz


def voll_ohne_rechtsform(n):
    n = re.sub(r",?\s+(Inc\.?|Corp\.?|Corporation|Ltd\.?|Limited|plc|PLC|N\.V\.|S\.A\.|SA|SE|AG|Co\.|Company|& Co\.? KGaA|KGaA)\b\.?", "", n)
    return re.sub(r"[\s,]+$", "", re.sub(r"^The\s+", "", n)).strip() or n


TR_GRENZE = 10.0  # Mrd. Börsenwert: darüber gibt es US-Aktien praktisch immer bei Trade Republic → kein Hinweis
TR_STOP = {"INC", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "LIMITED", "PLC", "AG", "SE", "NV", "SA", "HOLDINGS", "HOLDING", "GROUP", "THE", "AND", "CLASS", "A", "B", "SOCIETE", "ANONYME", "ADR", "ORD", "SHS"}


def _tr_kern(n):
    import unicodedata
    n = unicodedata.normalize("NFKD", str(n or "")).encode("ascii", "ignore").decode().upper().replace(".COM", "")
    return [x for x in re.sub(r"[^A-Z0-9 ]", " ", n).split() if x not in TR_STOP]


def _tr_passt(w, d):  # die ersten beiden Namensteile müssen passen; L&S kürzt („INDUSTRY“, „MED.“ für MEDIA) → Anfang genügt, mind. 3 Zeichen
    gleich = lambda a, b: a[:5] == b[:5] or (min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)))
    return len(d) >= min(2, len(w)) and all(gleich(d[i], w[i]) for i in range(min(2, len(w))))


def bei_ls(name, suchen=None):
    """Gibt es die Aktie bei Lang & Schwarz (Handelspartner von Trade Republic)? True/False, None = unklar (Fehler)."""
    w = _tr_kern(name)
    if not w:
        return None
    def such(q):
        if suchen:
            return suchen(q)
        import requests
        r = requests.get("https://www.ls-tc.de/_rpc/json/.lstc/instrument/search/main", params={"q": q, "localeId": 2}, headers=UA, timeout=8)
        r.raise_for_status()
        return r.json()
    try:
        for q in ([" ".join(w[:2]), w[0]] if len(w) > 1 else [w[0]]):
            if any(x.get("categorySymbol") == "STK" and _tr_passt(w, _tr_kern(x.get("displayname"))) for x in such(q) or []):
                return True
        return False
    except Exception:
        return None


def tr_hinweis(meldungen, scan, state, suchen=None, max_neu=6):
    """Vermerk „bei Trade Republic vermutlich nicht handelbar“ (Feld tr=False) – nur als Hinweis, nichts wird weggelassen.
    Nur US-Werte unter 10 Mrd. Börsenwert, die bei Lang & Schwarz unter ihrem Namen nicht zu finden sind; deutsche/europäische Kürzel nie."""
    groesse = {r["s"]: r.get("m") for reg in (scan or {}).values() if isinstance(reg, dict) for k in ("hoch", "tief") for r in reg.get(k) or [] if r.get("s")}
    cache = state.setdefault("tr_cache", {})
    neu = 0
    for m in meldungen:
        s = m.get("s")
        if not s or "tr" in m or "." in s or "-" in s or "=" in s or "^" in s:
            continue
        mrd = groesse.get(s)
        if not isinstance(mrd, (int, float)) or not mrd or mrd >= TR_GRENZE:
            continue
        if s not in cache:
            if neu >= max_neu:
                continue
            neu += 1
            v = bei_ls(m.get("n") or "", suchen)
            if v is None:
                continue
            cache[s] = v
        if cache[s] is False:
            m["tr"] = False
    if len(cache) > 400:
        for k in list(cache)[:len(cache) - 400]:
            cache.pop(k, None)


def holen(url, timeout=15):
    import requests
    r = requests.get(url, headers=UA, timeout=timeout)
    r.raise_for_status()
    return r.text


def entity_namen():
    try:
        with open(INFO, encoding="utf-8") as f:
            return {e["ticker"]: e.get("name") or e["ticker"] for e in json.load(f).get("entities", [])}
    except Exception:
        return {}


_NEWS = {}


def google_news(name, n=4, tage=3):
    """Schlagzeilen per Google-News-Suche nach dem Firmennamen (RSS, kostenlos). Nur Titel mit dem Namen darin."""
    import xml.etree.ElementTree as ET
    wort = (name or "").split()[0] if name else ""
    if len(wort) < 4:
        return []
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": f'"{wort}" when:{tage}d', "hl": "en-US", "gl": "US", "ceid": "US:en"})
    out = []
    try:
        for it in ET.fromstring(holen(url)).iter("item"):
            titel = (it.findtext("title") or "").strip()
            quelle = it.find("source")
            q = quelle.text if quelle is not None and quelle.text else ""
            if q and titel.endswith(" - " + q):
                titel = titel[: -len(q) - 3].strip()
            if wort.lower() not in titel.lower():
                continue
            try:
                dt = parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(timezone.utc)
            except Exception:
                continue
            out.append({"t": titel, "q": q or "Google News", "u": it.findtext("link") or "", "z": dt.isoformat(timespec="minutes")})
    except Exception as e:
        log(f"::warning::Google News {wort}: {str(e)[:120]}")
    out.sort(key=lambda x: x["z"], reverse=True)
    return out[:n]


def schlagzeilen(sym, n=4, stunden=40, name=None):
    """Neueste Schlagzeilen zu einem Wert (Yahoo Finance), 20 Minuten zwischengespeichert.
    Mit name: findet Yahoo nichts, wird zusätzlich per Google News nach dem Firmennamen gesucht (Auslöser oft schon 2–3 Tage alt)."""
    t, v = _NEWS.get((sym, bool(name)), (0, None))
    if v is not None and time.time() - t < 1200:
        return v
    out, grenze = [], datetime.now(timezone.utc) - timedelta(hours=stunden)
    try:
        for it in yf.Ticker(sym).news or []:
            c = it.get("content", it)
            d = c.get("pubDate") or ""
            try:
                dt = datetime.fromisoformat(d.replace("Z", "+00:00"))
            except ValueError:
                continue
            if dt < grenze:
                continue
            url = ((c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url") or "")
            out.append({"t": c.get("title", "").strip(), "q": (c.get("provider") or {}).get("displayName", ""), "u": url, "z": dt.isoformat(timespec="minutes")})
    except Exception as e:
        log(f"::warning::Schlagzeilen {sym}: {str(e)[:120]}")
    if name and not out:
        out = google_news(name, n)
    out.sort(key=lambda x: x["z"], reverse=True)
    _NEWS[(sym, bool(name))] = (time.time(), out[:n])
    return out[:n]


# ---------- Markt-Scanner ----------
def _screen(region, hoch, pct, mcap):
    q = Q("and", [Q("gt" if hoch else "lt", ["percentchange", pct if hoch else -pct]), Q("eq", ["region", region]),
                  Q("gte", ["intradaymarketcap", mcap]), Q("gt", ["dayvolume", 50000])])
    return yf.screen(q, sortField="percentchange", sortAsc=not hoch, size=30).get("quotes", [])


def boerse_offen(region, jetzt):
    if region == "us":
        t = jetzt.astimezone(NY)
        return t.weekday() < 5 and 9 * 60 + 32 <= t.hour * 60 + t.minute <= 16 * 60 + 20
    t = jetzt.astimezone(BERLIN)
    return t.weekday() < 5 and 9 * 60 + 5 <= t.hour * 60 + t.minute <= 17 * 60 + 45


def scanner(region, jetzt):
    tz, boersen = (NY, US) if region == "us" else (BERLIN, {"GER"})
    heute = jetzt.astimezone(tz).date()
    rows = {}
    for hoch in (True, False):
        for x in _screen(region, hoch, 3, 1e9):
            sym, roh = x.get("symbol"), (x.get("shortName") or x.get("longName") or "")
            if x.get("quoteType") != "EQUITY" or x.get("exchange") not in boersen or not sym:
                continue
            if region == "de" and x.get("financialCurrency") != "EUR":  # nur Zweitlisting in Frankfurt (z. B. US-Aktien) → weglassen
                continue
            zeit = x.get("regularMarketTime")
            if not zeit or datetime.fromtimestamp(zeit, tz).date() != heute:  # Feiertag: keine alten Bewegungen melden
                continue
            rows[sym] = {"s": sym, "n": kurzname(x.get("longName") or roh), "p": round(x.get("regularMarketChangePercent", 0), 2),
                         "k": round(x.get("regularMarketPrice", 0), 2), "w": x.get("currency", ""), "m": round((x.get("marketCap") or 0) / 1e9, 2)}
    alle = sorted(rows.values(), key=lambda r: r["p"], reverse=True)
    for r in alle[:10] + alle[-10:]:  # eine Schlagzeile zu den großen Bewegungen (20 Minuten zwischengespeichert)
        if abs(r["p"]) >= 5 and "h" not in r:
            wort = r["n"].split()[0].lower() if r["n"] else ""
            news = sorted(schlagzeilen(r["s"]), key=lambda x: wort not in x["t"].lower())
            if news:
                r["h"] = news[0]
    return {"datum": str(heute), "stand": jetzt.astimezone(timezone.utc).isoformat(timespec="seconds"),
            "hoch": [r for r in alle if r["p"] > 0][:10], "tief": [r for r in reversed(alle) if r["p"] < 0][:10]}


FRUEH_AB = 5.0          # Frühsignal: Anstieg ab +5 % (vorher erst bei 7–20 % je nach Größe gemeldet)
FRUEH_PRO_TAG = 6       # höchstens so viele Frühsignale am Tag (damit es nicht zumüllt)
FRUEH_KI_EXTRA = 8      # eigene KI-Aufrufe für Frühsignale, damit sie auch nachmittags eine Einschätzung bekommen
FRUEH_PUSH_EXTRA = 4    # Frühsignale dürfen über das normale Push-Tageslimit hinaus melden


def frueh(r, region):
    """Früh dran: deutlicher Anstieg, aber (noch) unter der Schwelle von wichtig(). Nur aufwärts – es geht ums Einsteigen."""
    return r["p"] >= FRUEH_AB and (r["m"] or 0) >= 1 and not wichtig(r, region)


def serie(sym):
    """Wie viele Tage in Folge die Aktie gestiegen ist und wie viel in 5 Handelstagen (Tageskurse von Yahoo)."""
    try:
        c = yf.download(sym, period="1mo", interval="1d", progress=False, auto_adjust=False)["Close"].dropna()
        c = c.iloc[:, 0] if hasattr(c, "columns") else c
        v = [float(x) for x in c.tolist()]
        n = 0
        for i in range(len(v) - 1, 0, -1):
            if v[i] > v[i - 1]:
                n += 1
            else:
                break
        return {"anstieg_tage_in_folge": n, "veraenderung_5_tage_prozent": round((v[-1] / v[-6] - 1) * 100, 1) if len(v) >= 6 else None}
    except Exception:
        return {}


def wichtig(r, region):
    p, m = abs(r["p"]), r["m"]
    if region == "de":
        return (m >= 1 and p >= 10) or (m >= 20 and p >= 6)
    return (m >= 100 and p >= 7) or (m >= 10 and p >= 12) or (m >= 2 and p >= 15) or (m >= 1 and p >= 20)


# ---------- Übernahme-Radar ----------
DEAL_SUCHEN = [
    "https://news.google.com/rss/search?q=" + urllib.parse.quote('(takeover OR buyout OR "tender offer" OR "per share" OR "to acquire" OR "agrees to buy" OR merger) billion when:3h') + "&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=" + urllib.parse.quote("(Übernahme OR Übernahmeangebot OR übernimmt) Milliarden when:3h") + "&hl=de&gl=DE&ceid=DE:de",
]
OEFFENTLICH = re.compile(r"\b(takeover|buyout|tender offer|per share|a share|take-private|go private|bid for|offer for|approach|Übernahmeangebot|je Aktie|pro Aktie)\b", re.I)
VERB = re.compile(r"\b(to acquire|acquires|to buy|agrees to buy|buys|to merge|merger|acquisition|übernimmt|Übernahme|kauft)\b", re.I)
BETRAG = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:billion|bn\b|Milliarden|Mrd)", re.I)


def deal_kandidaten(gesehen, jetzt):
    out = []
    for url in DEAL_SUCHEN:
        try:
            x = holen(url)
        except Exception as e:
            log(f"::warning::Übernahme-Radar: {str(e)[:120]}")
            continue
        for it in re.findall(r"<item>(.*?)</item>", x, re.S):
            m_t, m_d = re.search(r"<title>(.*?)</title>", it, re.S), re.search(r"<pubDate>(.*?)</pubDate>", it)
            if not m_t or not m_d:
                continue
            titel = html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", m_t.group(1))).strip()
            try:
                dt = parsedate_to_datetime(m_d.group(1))
            except Exception:
                continue
            if jetzt - dt > timedelta(hours=3):
                continue
            key = hashlib.sha1(titel.lower().encode()).hexdigest()[:12]
            if key in gesehen:
                continue
            gesehen[key] = jetzt.isoformat(timespec="minutes")
            betrag = max([float(b.replace(",", ".")) for b in BETRAG.findall(titel)] or [0])
            if (OEFFENTLICH.search(titel) and betrag >= 1) or (VERB.search(titel) and betrag >= 5):
                quelle = titel.rsplit(" - ", 1)[1] if " - " in titel else ""
                link = re.search(r"<link>(.*?)</link>", it)
                out.append({"t": titel.rsplit(" - ", 1)[0], "q": quelle, "u": link.group(1).strip() if link else "", "z": dt.isoformat(timespec="minutes")})
    return out[:12]


def ticker_pruefen(firma, vorschlag):
    """KI-Ticker gegen die Yahoo-Suche prüfen (nichts Erfundenes übernehmen)."""
    try:
        qs = [q for q in yf.Search(firma, max_results=6, news_count=0).quotes if q.get("quoteType") == "EQUITY"]
    except Exception:
        return None
    syms = [q["symbol"] for q in qs]
    if vorschlag and vorschlag in syms:
        return vorschlag
    wort = (firma or "").split()[0].lower() if firma else ""
    for q in qs:
        if q.get("exchange") in US | {"GER", "LSE", "PAR", "EBS", "AMS", "MIL", "MCE", "TOR", "KSC", "JPX", "HKG", "STO", "CPH"} \
                and wort and wort in (q.get("shortname") or q.get("longname") or "").lower():
            return q["symbol"]
    return None


def kurs(sym):
    """Kurs und Tagesveränderung aus den regulären Schlusskursen (nicht nachbörslich)."""
    try:
        t = yf.Ticker(sym)
        c = t.history(period="5d", interval="1d", auto_adjust=False)["Close"].dropna()
        last, prev = float(c.iloc[-1]), float(c.iloc[-2])
        try:
            w = t.fast_info.currency
        except Exception:
            w = ""
        return round(last, 2), round((last / prev - 1) * 100, 2), w
    except Exception:
        return None, None, ""


# ---------- KI ----------
def ki_schreiben(items, heute_gemeldet):
    import ki
    import radar
    prompt = f"""Du bist der Trading-Analyst von Simon und Max (zwei private Trader, Long und Short, auch mit Hebel).
Hier sind neue Ereignisse (JSON). Schreibe zu jedem relevanten Ereignis eine kurze Meldung auf Deutsch, locker und klar, ohne Floskeln.

Regeln:
- Nutze NUR die Fakten aus den Schlagzeilen und Zahlen unten. Erfinde keine Zahlen, Gründe oder Namen. Unklares als unklar benennen.
- Bei typ "deal_kandidat": relevant ist es nur, wenn es eine NEUE Übernahme, ein neues Übernahmeangebot oder eine neue Fusion
  mit mindestens einem börsennotierten Unternehmen ist. Doppelte Berichte zum selben Deal: nur einmal melden (die erste id).
  Diese Deals wurden heute schon gemeldet und sind NICHT relevant: {json.dumps(heute_gemeldet, ensure_ascii=False)}
  Nenne für "firma" das börsennotierte Unternehmen, dessen Aktie am stärksten betroffen ist (meist das Übernahmeziel), und "ticker" als Yahoo-Ticker, wenn du ihn sicher kennst, sonst null.
- Bei typ "bewegung" ist das Ereignis immer relevant; erkläre den Grund nur aus den Schlagzeilen (keine Schlagzeilen = "Grund noch unklar").
- Bei typ "fruehsignal" (immer relevant): Die Aktie steigt gerade deutlich, die Bewegung kann erst am Anfang stehen. Sei hier bewusst spekulativ –
  Simon und Max wollen früh einsteigen. Der Auslöser kann schon 1–3 Tage alt sein (Datum steht hinter jeder Schlagzeile).
  Ist ein handfester, positiver Auslöser erkennbar (Produktion läuft, Auftrag, Zulassung, Zahlen/Prognose besser, Rohstoffpreis steigt, Aufnahme in Index)
  und läuft der Anstieg erst 1–3 Tage ("anstieg_tage_in_folge"), dann richtung "long" und im tipp ein klarer spekulativer Kauf: Einstiegsidee
  (z. B. "jetzt mit halber Position, Rest nach Rücksetzer"), Stopp (z. B. unter dem Tagestief oder rund 8 % unter dem Kurs) und eine Kursziel-Idee in Prozent;
  dazu das größte Risiko (Gewinnmitnahmen nach mehreren Tagen Anstieg). Ohne erkennbaren Auslöser höchstens ein kleiner Momentum-Trade mit engem Stopp,
  bei mehr als 4 Tagen in Folge oder über 40 % in 5 Tagen eher "abwarten" (zu spät). Der titel beginnt mit "Frühsignal: ".
- titel: höchstens 70 Zeichen, Firmenname + Kern (z. B. "Modexus +23 %: Samsung übernimmt für 14,5 Mrd. $").
- was: 1–2 Sätze, was passiert ist und warum. Kurs, Prozent und Börsenwert NICHT wiederholen (stehen schon in der Karte).
- markt: 1–2 Sätze, was das für die Aktie, Konkurrenten, die Branche oder den Markt heißen kann (z. B. welche Werte mitziehen könnten).
- tipp: 1–2 Sätze, dein persönlicher Tipp als konkreter Trade: Long oder Short (auch auf einen Konkurrenten oder Profiteur, wenn der klarer ist),
  mit Begründung, Einstiegsidee (z. B. "nach Rücksetzer", "über dem Tageshoch") und dem größten Risiko bzw. wo der Stopp hingehört.
  "Abwarten" nur, wenn wirklich nichts handelbar ist (z. B. Grund völlig unklar). Bei Übernahmen mit Angebotspreis: Abstand Kurs zu Angebot nennen
  (das ist die Arbitrage-Chance) und ob sich ein Long auf weitere Übernahmekandidaten der Branche anbietet.
- Kommentiere keine Abweichungen zwischen Prozentzahlen in Schlagzeilen und dem aktuellen Kurs; nimm die Zahlen aus "veraenderung_heute_prozent".
- Wenn kein Kurs vorliegt (Deals), erwähne das nicht.
- richtung: "long", "short" oder "abwarten".
{radar.IMPACT_REGELN}
- quellen: Nummern der genutzten Schlagzeilen aus "schlagzeilen" (bei Deals die eigene Schlagzeile = 0).
- Zusammen höchstens 90 Wörter pro Meldung. Zahlen deutsch (Komma, „Mrd.“).

Ereignisse:
{json.dumps(items, ensure_ascii=False)}

Antworte NUR mit JSON: {{"meldungen": [{{"id": "...", "relevant": true, "firma": "...", "ticker": "...", "titel": "...", "was": "...", "markt": "...", "tipp": "...", "richtung": "...",
"erwartung": "...", "impact": "...", "impact_richtung": "...", "betroffen": [], "quellen": [0]}}]}}"""
    return ki.ask(prompt, timeout=240).get("meldungen", [])


# ---------- Web Push ----------
def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Push:
    def __init__(self, priv_b64):
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.fernet import Fernet
        self.raw = re.sub(r"\s", "", priv_b64)
        self.key = ec.derive_private_key(int.from_bytes(_b64d(self.raw), "big"), ec.SECP256R1())
        self.fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"cockpit-state" + _b64d(self.raw)).digest()))

    def entschluesseln(self, msg):
        """Anmeldung aus der App: ECDH (Einmal-Schlüssel der App + unser Schlüssel) → HKDF → AES-GCM."""
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        d = json.loads(msg)
        pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _b64d(d["e"]))
        geheim = self.key.exchange(ec.ECDH(), pub)
        k = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"markt-cockpit", info=b"anmeldung").derive(geheim)
        return json.loads(AESGCM(k).decrypt(_b64d(d["iv"]), _b64d(d["c"]), None))

    def sichern(self, obj):
        return self.fernet.encrypt(json.dumps(obj).encode()).decode()

    def laden(self, tok):
        return json.loads(self.fernet.decrypt(tok.encode()))

    def senden(self, sub, payload):
        from pywebpush import webpush, WebPushException
        try:
            webpush(subscription_info=sub, data=json.dumps(payload, ensure_ascii=False), vapid_private_key=self.raw,
                    vapid_claims={"sub": "https://kzr5wwhnyt-oss.github.io"}, ttl=6 * 3600, timeout=15, headers={"Urgency": "high"})
            return True
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            log(f"::warning::Push {code}: {str(e)[:120]}")
            text = getattr(e.response, "text", "") or ""
            # 404/410 = Abo erloschen, 400 mit ungültigem Geräte-Token = kaputtes Abo → entfernen (nicht bei Fehlern unseres Schlüssels)
            return not (code in (404, 410) or (code == 400 and "WebPushToken" in text) or (code is None and "Invalid" in str(e)))


ERLAUBT = ("push.apple.com", "fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com", "web.push.apple.com")


def anmeldungen_lesen(push, state):
    """Neue An-/Abmeldungen der Handys von ntfy.sh holen."""
    since = state.get("ntfy_seit") or "12h"
    try:
        roh = holen(f"{NTFY}/json?poll=1&since={since}")
    except Exception as e:
        log(f"::warning::Anmeldungen: {str(e)[:120]}")
        return
    subs = state.setdefault("_subs", {})
    for zeile in roh.splitlines():
        try:
            ev = json.loads(zeile)
        except ValueError:
            continue
        if ev.get("event") != "message":
            continue
        state["ntfy_seit"] = ev["id"]
        try:
            d = push.entschluesseln(ev.get("message", ""))
        except Exception:
            continue  # fremde oder kaputte Nachricht
        geraet = str(d.get("g", ""))[:40]
        if not geraet:
            continue
        v = d.get("v")
        if isinstance(v, dict):  # Tipp-Bewertung (behalten/raus) – verarbeitet tipps_live.zyklus
            if v.get("a") in ("keep", "drop", "super", "undo") and isinstance(v.get("id"), str) and len(state.setdefault("_votes", [])) < 60:
                state["_votes"].append({"id": v["id"][:80], "a": v["a"], "p": str(d.get("p", ""))[:12]})
            continue
        person = str(d.get("p", ""))[:12]
        if isinstance(d.get("o"), dict):  # Spielgeld-Order – verarbeitet spiel.zyklus (neu, ändert nichts an Anmeldungen)
            if person in ("simon", "max") and len(state.setdefault("_orders", [])) < 40:
                state["_orders"].append(dict(d["o"], p=person))
            continue
        if isinstance(d.get("pv"), dict):  # private Liste: Alarme + Kurswünsche für Depot/Watchlist – nur verschlüsselt gespeichert
            if person in ("simon", "max") and ("_privat" in state or not state.get("privat")):  # nie die gespeicherte Liste des anderen überschreiben
                pv = d["pv"]
                state.setdefault("_privat", {})[person] = {"al": [a for a in (pv.get("al") or [])[:30] if isinstance(a, dict)],
                                                           "k": [str(x)[:16] for x in (pv.get("k") or [])[:40]], "z": ev.get("time")}
                state["privat"] = push.sichern(state["_privat"])
            continue
        sub = d.get("s")
        if not sub:
            subs.pop(geraet, None)
            log(f"Meldungen ausgeschaltet ({d.get('p', '?')})")
            continue
        host = urllib.parse.urlparse(sub.get("endpoint", "")).hostname or ""
        if not host.endswith(ERLAUBT) or not (sub.get("keys") or {}).get("p256dh"):
            continue
        neu = geraet not in subs
        subs[geraet] = {"s": sub, "p": str(d.get("p", ""))[:12], "z": ev.get("time")}
        if neu:
            log(f"Meldungen eingeschaltet ({subs[geraet]['p']})")
            push.senden(sub, {"title": "Meldungen sind an ✅", "body": "Du bekommst ab jetzt Übernahmen, große Kurssprünge und Tipps sofort aufs Handy.", "url": APP_URL})
    while len(subs) > 12:  # Obergrenze gegen Missbrauch: älteste raus
        subs.pop(min(subs, key=lambda k: subs[k].get("z") or 0))


# ---------- Hauptschritt ----------
def zyklus(jetzt, live, state, quotes):
    """Ein Durchgang. live = öffentliche live.json (wird ergänzt), state = interner Zustand (Zweig live, teils verschlüsselt)."""
    heute = jetzt.astimezone(BERLIN).strftime("%Y-%m-%d")
    if state.get("datum") != heute:
        state.update(datum=heute, ki=0, pushes=0, gemeldet={}, deals=[], briefing=False, frueh_n=0, ki_frueh=0, pushes_frueh=0)
    gesehen = state.setdefault("gesehen", {})
    for k in [k for k, v in gesehen.items() if v < (jetzt - timedelta(days=2)).isoformat()]:
        gesehen.pop(k)
    meldungen = [m for m in live.get("meldungen", []) if m["z"] >= (jetzt - timedelta(days=BEHALTEN_TAGE)).isoformat()]
    scan = live.get("scan") or {}

    priv = re.sub(r"\s", "", os.getenv("VAPID_PRIVATE", ""))
    push = None
    if priv:
        try:
            push = Push(priv)
            if state.get("subs"):
                state["_subs"] = push.laden(state["subs"])
            if state.get("privat") and "_privat" not in state:
                try:  # private Listen (Alarme, Kurswünsche) – ein Lesefehler darf Push nie beeinträchtigen
                    state["_privat"] = push.laden(state["privat"])
                except Exception as e:
                    log(f"::warning::Private Listen nicht lesbar: {str(e)[:120]}")
            anmeldungen_lesen(push, state)
        except Exception as e:
            log(f"::warning::Push-Einrichtung: {str(e)[:160]}")
            push = None

    # 1) Markt-Scanner
    kandidaten = []
    for region in ("us", "de"):
        if not boerse_offen(region, jetzt):
            continue
        try:
            s = scanner(region, jetzt)
        except Exception as e:
            log(f"::warning::Scanner {region}: {str(e)[:160]}")
            continue
        scan[region] = s
        for r in s["hoch"] + s["tief"]:
            alt = state["gemeldet"].get(r["s"])
            if wichtig(r, region) and (alt is None or abs(r["p"]) - abs(alt) >= 10):
                kandidaten.append(dict(r, region=region))
            elif alt is None and frueh(r, region) and state.get("frueh_n", 0) < FRUEH_PRO_TAG and not any(k["s"] == r["s"] for k in kandidaten):
                kandidaten.append(dict(r, region=region, frueh=True))
    # 2) unsere Werte (Live-Kurse der App)
    namen = entity_namen()
    for t, q in (quotes or {}).items():
        if t not in namen or re.search(r"[=^]|-USD$", t) or q[2] != jetzt.astimezone(NY if "." not in t else BERLIN).strftime("%Y-%m-%d"):
            continue
        alt = state["gemeldet"].get(t)
        if abs(q[1]) >= 6 and (alt is None or abs(q[1]) - abs(alt) >= 10) and not any(k["s"] == t for k in kandidaten):
            kandidaten.append({"s": t, "n": namen[t], "p": round(q[1], 2), "k": round(q[0], 2), "w": "", "m": None, "unser": True})
        elif alt is None and FRUEH_AB <= q[1] < 6 and state.get("frueh_n", 0) < FRUEH_PRO_TAG and not any(k["s"] == t for k in kandidaten):
            kandidaten.append({"s": t, "n": namen[t], "p": round(q[1], 2), "k": round(q[0], 2), "w": "", "m": None, "unser": True, "frueh": True})
    # 3) Übernahme-Radar (06–23 Uhr, höchstens alle 10 Minuten)
    deals = []
    if 6 <= jetzt.astimezone(BERLIN).hour < 23 and time.time() - state.get("deal_zeit", 0) >= 590:
        state["deal_zeit"] = time.time()
        deals = deal_kandidaten(gesehen, jetzt.astimezone(timezone.utc))

    neue = []
    if kandidaten or deals:
        kandidaten.sort(key=lambda r: -abs(r["p"]) * (3 if r.get("unser") else 1 + math.log10(max(r["m"] or 1, 1))) * (1 if r.get("frueh") else 2))
        kandidaten = kandidaten[:6]
        items = []
        for r in kandidaten:
            it = {"id": r["s"], "typ": "fruehsignal" if r.get("frueh") else "bewegung", "name": r["n"], "ticker": r["s"], "veraenderung_heute_prozent": r["p"],
                  "kurs": r["k"], "waehrung": r["w"], "boersenwert_mrd": r["m"], "in_unserer_app": bool(r.get("unser")),
                  "schlagzeilen": [f"{x['t']} ({x['q']}, {x['z'][:10]})" for x in schlagzeilen(r["s"], name=r["n"])]}
            if r.get("frueh"):
                it.update(serie(r["s"]))
                r["serie"] = {k: it.get(k) for k in ("anstieg_tage_in_folge", "veraenderung_5_tage_prozent")}
            items.append(it)
        for i, d in enumerate(deals):
            items.append({"id": f"deal{i}", "typ": "deal_kandidat", "schlagzeilen": [f"{d['t']} ({d['q']}, {d['z'][11:16]} UTC)"]})
        texte = {}
        mit_frueh = any(r.get("frueh") for r in kandidaten)
        if (os.getenv("CLAUDE_CODE_OAUTH_TOKEN") or os.getenv("COCKPIT_KI_LOKAL")) and (state["ki"] < KI_PRO_TAG or (mit_frueh and state.get("ki_frueh", 0) < FRUEH_KI_EXTRA)):
            if state["ki"] < KI_PRO_TAG:
                state["ki"] += 1
            else:
                state["ki_frueh"] = state.get("ki_frueh", 0) + 1
            try:
                texte = {m.get("id"): m for m in ki_schreiben(items, state["deals"])}
            except Exception as e:
                log(f"::warning::KI-Meldung: {str(e)[:160]}")
        import ki
        import radar
        spx = ((quotes or {}).get("^GSPC") or [None])[0]
        zeit = jetzt.astimezone(timezone.utc).isoformat(timespec="minutes")
        for r, it in zip(kandidaten, items):
            t = texte.get(r["s"]) or {}
            news = schlagzeilen(r["s"], name=r["n"])
            wort = r["n"].split()[0].lower()
            news = sorted(news, key=lambda x: wort not in x["t"].lower())
            quellen = [news[i] for i in t.get("quellen", []) if isinstance(i, int) and 0 <= i < len(news)] or news[:2]
            vz = "+" if r["p"] > 0 else "−"
            m = {"id": f"{heute}-{r['s']}-{'f' if r.get('frueh') else int(abs(r['p']) // 10)}", "z": zeit, "typ": "frueh" if r.get("frueh") else "unser" if r.get("unser") else "bewegung",
                 "s": r["s"], "n": r["n"], "p": r["p"], "k": r["k"], "w": r["w"],
                 "titel": ki.text(t.get("titel"), 90, 14) or (("Frühsignal: " if r.get("frueh") else "") + f"{r['n']} {vz}{abs(r['p']):.1f} %").replace(".", ","),
                 "was": ki.text(t.get("was"), 400, 50) or (f"Neueste Schlagzeile: „{news[0]['t']}“" if news else "Grund noch unklar – keine Schlagzeile gefunden."),
                 "markt": ki.text(t.get("markt"), 400, 50), "tipp": ki.text(t.get("tipp"), 400, 50),
                 "richtung": t.get("richtung") if t.get("richtung") in ("long", "short", "abwarten") else "", "ki": bool(t), "quellen": quellen[:3],
                 "impact": radar.impact_aus(t, quotes), "basis": {"k": r["k"], "spx": spx, "z": zeit} if r.get("k") else None,
                 **({"serie": r["serie"]} if r.get("serie") else {})}
            if r.get("frueh") and not m["titel"].startswith("Frühsignal"):
                m["titel"] = ("Frühsignal: " + m["titel"])[:90]
            if r.get("frueh"):
                state["frueh_n"] = state.get("frueh_n", 0) + 1
            state["gemeldet"][r["s"]] = r["p"]
            neue.append(m)
        for i, d in enumerate(deals):
            t = texte.get(f"deal{i}")
            if not t or not t.get("relevant"):
                continue
            sym = ticker_pruefen(t.get("firma"), t.get("ticker"))
            if sym and sym in state["gemeldet"]:
                continue
            k, p, w = kurs(sym) if sym else (None, None, "")
            m = {"id": f"{heute}-deal-{sym or hashlib.sha1(d['t'].encode()).hexdigest()[:8]}", "z": zeit, "typ": "deal",
                 "s": sym, "n": kurzname(t.get("firma") or ""), "p": p, "k": k, "w": w,
                 "titel": ki.text(t.get("titel"), 90, 14), "was": ki.text(t.get("was"), 400, 50), "markt": ki.text(t.get("markt"), 400, 50),
                 "tipp": ki.text(t.get("tipp"), 400, 50), "richtung": t.get("richtung") if t.get("richtung") in ("long", "short", "abwarten") else "",
                 "ki": True, "quellen": [d], "impact": radar.impact_aus(t, quotes), "basis": {"k": k, "spx": spx, "z": zeit} if k else None}
            if sym:
                state["gemeldet"][sym] = p or 0
            state["deals"].append(m["titel"])
            neue.append(m)

    if neue:
        alte = {m["id"] for m in meldungen}
        neue = [m for m in neue if m["id"] not in alte]
        meldungen = neue + meldungen
        log(f"{len(neue)} neue Meldung(en): " + " | ".join(m["titel"] for m in neue))

    # Push: höchstens eine Benachrichtigung pro Durchgang (mehrere werden gebündelt), nachts keine
    std = jetzt.astimezone(BERLIN).hour
    ruhe = std >= 23 or std < 7
    if push and state.get("_subs") and not ruhe:
        payload = None
        frueh_neu = [m for m in neue if m["typ"] == "frueh"]
        frueh_push = bool(frueh_neu) and state["pushes"] >= MAX_PUSH_PRO_TAG and state.get("pushes_frueh", 0) < FRUEH_PUSH_EXTRA
        if frueh_push:
            neue_push, state["pushes_frueh"] = frueh_neu, state.get("pushes_frueh", 0) + 1
        else:
            neue_push = neue
        if neue and (state["pushes"] < MAX_PUSH_PRO_TAG or frueh_push):
            if len(neue_push) == 1:
                m = neue_push[0]
                payload = {"title": m["titel"], "body": (m["was"] + (" 💡 " + m["tipp"] if m["tipp"] else ""))[:230], "url": f"{APP_URL}#m={m['id']}"}
            else:
                payload = {"title": f"{len(neue_push)} neue Meldungen", "body": " · ".join(m["titel"] for m in neue_push)[:230], "url": f"{APP_URL}#meldungen"}
        elif not state.get("briefing") and jetzt.astimezone(BERLIN).weekday() < 5 and std >= 7 and std < 10:
            b = briefing_heute(heute)
            if b:
                payload = {"title": "☕ Morning Briefing", "body": b[:230], "url": f"{APP_URL}#briefing"}
                state["briefing"] = True
        if payload:
            state["pushes"] += 1 if neue else 0
            for g, v in list(state["_subs"].items()):
                url = payload["url"]
                if v.get("p") and "?" not in url:
                    payload = dict(payload, url=url.replace(APP_URL, f"{APP_URL}?p={v['p']}"))
                if not push.senden(v["s"], payload):
                    state["_subs"].pop(g, None)
                payload = dict(payload, url=url)
    if push:
        state["subs"] = push.sichern(state.get("_subs", {}))
    try:
        tr_hinweis(meldungen[:40], scan, state)
    except Exception as e:
        log(f"Trade-Republic-Hinweis übersprungen: {e}")
    live["scan"] = scan
    live["meldungen"] = meldungen[:40]
    try:
        import radar
        radar.auswirkung_nachfuehren(live, quotes)
    except Exception as e:
        log(f"::warning::Auswirkung: {str(e)[:160]}")
    live["meldungen_an"] = len(state.get("_subs", {})) if push else None


def eingang_schnell(state):
    """Zwischen den Durchgängen (alle 15 s): neue Nachrichten vom Handy holen – vor allem Spielgeld-Orders, damit sie
    sofort ausgeführt werden. Gleiche Verarbeitung wie im Durchgang (anmeldungen_lesen). Nur wenn der letzte Durchgang
    die Anmeldungen schon geladen hat; sonst passiert nichts."""
    priv = re.sub(r"\s", "", os.getenv("VAPID_PRIVATE", ""))
    if not priv or "_subs" not in state:
        return False
    push = Push(priv)
    anmeldungen_lesen(push, state)
    state["subs"] = push.sichern(state.get("_subs", {}))
    return bool(state.get("_orders"))


def push_alle(state, payload, an=None, nachts=False):
    """Eine Benachrichtigung an alle angemeldeten Handys, mit an={"max"} nur an diese Personen.
    Nachts (23–7 Uhr) nur mit nachts=True (Chat-Nachrichten). Nutzt die in zyklus geladenen Anmeldungen."""
    std = datetime.now(BERLIN).hour
    priv = re.sub(r"\s", "", os.getenv("VAPID_PRIVATE", ""))
    if not priv or not state.get("_subs") or (not nachts and (std >= 23 or std < 7)):
        return
    push = Push(priv)
    url = payload.get("url", "")
    for g, v in list(state["_subs"].items()):
        if an is not None and v.get("p") not in an:
            continue
        u = APP_URL + (f"?p={v['p']}" if v.get("p") else "") + (url if url.startswith("#") else "")
        if not push.senden(v["s"], dict(payload, url=u)):
            state["_subs"].pop(g, None)
    state["subs"] = push.sichern(state.get("_subs", {}))


def briefing_heute(heute):
    try:
        with open(os.path.join(HERE, "out", "desk.json"), encoding="utf-8") as f:
            d = json.load(f)
        if d.get("datum") == heute and d.get("briefing"):
            return d["briefing"][0]
    except Exception:
        pass
    return ""
