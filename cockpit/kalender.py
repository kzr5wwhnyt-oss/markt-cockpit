"""Kalender (Master-Prompt 3.7) – Morgen-Build, schreibt out/kalender.json.

Quellen (alle kostenlos, nichts geschätzt):
- Zinsentscheide Fed: federalreserve.gov (FOMC-Kalender), Entscheid = letzter Sitzungstag, 20:00 Uhr deutscher Zeit
- Zinsentscheide EZB: ecb.europa.eu (Sitzungskalender), Entscheid = Tag mit Pressekonferenz, 14:15 Uhr deutscher Zeit
- US-Inflation (CPI): FRED-Veröffentlichungstermine (nur mit FRED_API_KEY), 14:30 Uhr deutscher Zeit
- Quartalszahlen und Dividenden: Yahoo Finance (Unternehmenskalender) für Big Player, Geheimtipps, Top 50 und Tipps
- Quartalszahlen ALLER in den USA gehandelten Aktien (auch europäische Werte mit US-Notiz, z. B. SAP, ASML): Yahoo-Kalender,
  90 Tage, als eigene Datei out/kalender_alle.json (die App lädt sie erst bei Bedarf)
- Aktiensplits weltweit: Yahoo-Kalender
- Weitere US-Daten (Arbeitsmarkt, BIP, PCE): FRED – nur wenn der Name der Veröffentlichung zur ID passt
- Optionsverfall (3. Freitag, großer Verfall im März/Juni/September/Dezember) und Börsenfeiertage NYSE/Xetra: nach festen Regeln berechnet
Termine ohne bestätigte Uhrzeit stehen ohne Uhrzeit da. Yahoo nennt bei Quartalszahlen oft nur „vor Börsenbeginn“ oder
„nach Börsenschluss“ – genau so steht es dann auch in der App, nie eine erfundene Uhrzeit.
"""
import html, json, os, re, sys

import requests
from datetime import date, datetime, timedelta, timezone

import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
UA = {"User-Agent": "Mozilla/5.0 (Macintosh) markt-cockpit"}
MONATE = {m: i + 1 for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"])}


def holen(url):
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    return r.text


def fed():
    f = holen("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")
    koepfe = [(m.start(), int(m.group(1))) for m in re.finditer(r"(\d{4}) FOMC Meetings", f)]
    out = []
    for i, (pos, jahr) in enumerate(sorted(koepfe)):
        seg = f[pos:(sorted(koepfe) + [(len(f), 0)])[i + 1][0]]
        for mon, tage in re.findall(r'fomc-meeting__month[^>]*><strong>([^<]+)</strong>.*?fomc-meeting__date[^>]*>([^<]+)<', seg, re.S):
            mon_letzt = mon.split("/")[-1].strip()
            tag = re.findall(r"\d+", tage)
            if mon_letzt in MONATE and tag:
                out.append({"datum": f"{jahr}-{MONATE[mon_letzt]:02d}-{int(tag[-1]):02d}", "zeit": "20:00", "art": "zinsen", "titel": "Fed: Zinsentscheid",
                            "info": "mit Projektionen" if "*" in tage else "", "quelle": "federalreserve.gov"})
    return out


def ezb():
    e = holen("https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html")
    out = []
    for d, txt in re.findall(r"<dt>\s*(\d{2}/\d{2}/\d{4})\s*</dt>\s*<dd>(.*?)</dd>", e, re.S):
        t = html.unescape(re.sub(r"<[^>]+>", " ", txt))
        if "monetary policy meeting" in t and "non-monetary" not in t and "press conference" in t:
            tt, mm, jj = d.split("/")
            out.append({"datum": f"{jj}-{mm}-{tt}", "zeit": "14:15", "art": "zinsen", "titel": "EZB: Zinsentscheid", "info": "mit Pressekonferenz", "quelle": "ecb.europa.eu"})
    return out


def cpi(heute):
    key = os.getenv("FRED_API_KEY")
    if not key:
        return []
    u = (f"https://api.stlouisfed.org/fred/release/dates?release_id=10&api_key={key}&file_type=json&include_release_dates_with_no_data=true"
         f"&realtime_start={heute}&sort_order=asc&limit=20")
    d = json.loads(holen(u))
    return [{"datum": x["date"], "zeit": "14:30", "art": "inflation", "titel": "USA: Verbraucherpreise (CPI)", "info": "", "quelle": "FRED"}
            for x in d.get("release_dates", [])]


FRED_EXTRA = ((50, "employment situation", "USA: Arbeitsmarktbericht", "arbeit"), (53, "gross domestic product", "USA: Wirtschaftswachstum (BIP)", "konjunktur"),
              (54, "personal income and outlays", "USA: Konsumausgaben & PCE-Inflation", "inflation"))


def fred_weitere(heute):
    key = os.getenv("FRED_API_KEY")
    if not key:
        return []
    out = []
    for rid, muss, titel, art in FRED_EXTRA:
        name = (json.loads(holen(f"https://api.stlouisfed.org/fred/release?release_id={rid}&api_key={key}&file_type=json")).get("releases") or [{}])[0].get("name", "")
        if muss not in name.lower():  # ID passt nicht (mehr) zum erwarteten Bericht → lieber weglassen als Falsches zeigen
            continue
        d = json.loads(holen(f"https://api.stlouisfed.org/fred/release/dates?release_id={rid}&api_key={key}&file_type=json"
                             f"&include_release_dates_with_no_data=true&realtime_start={heute}&sort_order=asc&limit=12"))
        out += [{"datum": x["date"], "zeit": "14:30", "art": art, "titel": titel, "info": "", "quelle": "FRED"} for x in d.get("release_dates", [])]
    return out


def _ostern(j):
    a, b, c = j % 19, j // 100, j % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mon = (h + l - 7 * m + 114) // 31
    return date(j, mon, (h + l - 7 * m + 114) % 31 + 1)


def _nter(j, m, wtag, n):  # n-ter Wochentag (0=Mo) im Monat; n=-1 = letzter
    if n > 0:
        d = date(j, m, 1)
        return d + timedelta(days=(wtag - d.weekday()) % 7 + 7 * (n - 1))
    d = (date(j, m + 1, 1) if m < 12 else date(j + 1, 1, 1)) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - wtag) % 7)


def _beobachtet(d):  # NYSE: Samstag → Freitag davor, Sonntag → Montag danach
    return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d


def feiertage(heute, bis):
    out = []
    for j in range(heute.year, bis.year + 1):
        o = _ostern(j)
        nyse = [(_beobachtet(date(j, 1, 1)), "Neujahr"), (_nter(j, 1, 0, 3), "Martin Luther King Day"), (_nter(j, 2, 0, 3), "Presidents' Day"),
                (o - timedelta(days=2), "Karfreitag"), (_nter(j, 5, 0, -1), "Memorial Day"), (_beobachtet(date(j, 6, 19)), "Juneteenth"),
                (_beobachtet(date(j, 7, 4)), "Unabhängigkeitstag"), (_nter(j, 9, 0, 1), "Labor Day"), (_nter(j, 11, 3, 4), "Thanksgiving"),
                (_beobachtet(date(j, 12, 25)), "Weihnachten")]
        xetra = [(date(j, 1, 1), "Neujahr"), (o - timedelta(days=2), "Karfreitag"), (o + timedelta(days=1), "Ostermontag"), (date(j, 5, 1), "Tag der Arbeit"),
                 (date(j, 12, 24), "Heiligabend"), (date(j, 12, 25), "1. Weihnachtstag"), (date(j, 12, 26), "2. Weihnachtstag"), (date(j, 12, 31), "Silvester")]
        for d, n in nyse:
            if d.weekday() < 5 and not (d.year != j):
                out.append({"datum": d.isoformat(), "zeit": "", "art": "feiertag", "titel": f"US-Börsen geschlossen: {n}", "info": "NYSE & Nasdaq", "quelle": "Regel"})
        for d, n in xetra:
            if d.weekday() < 5:
                out.append({"datum": d.isoformat(), "zeit": "", "art": "feiertag", "titel": f"Xetra geschlossen: {n}", "info": "deutsche Börsen", "quelle": "Regel"})
    return [x for x in out if heute.isoformat() <= x["datum"] <= bis.isoformat()]


def verfall(heute, bis):
    out, d = [], date(heute.year, heute.month, 1)
    while d <= bis:
        f = _nter(d.year, d.month, 4, 3)
        if f.isoformat() in {x["datum"] for x in feiertage(f, f) if x["titel"].startswith("US-")}:
            f -= timedelta(days=1)  # Börsenfeiertag (z. B. Karfreitag) → Verfall am Donnerstag davor
        gross = d.month in (3, 6, 9, 12)
        if heute <= f <= bis:
            out.append({"datum": f.isoformat(), "zeit": "", "art": "verfall", "titel": "Großer Verfall (Hexensabbat)" if gross else "Optionsverfall",
                        "info": "Optionen und Futures auf Aktien und Indizes laufen aus – oft mehr Bewegung" if gross else "monatliche Optionen laufen aus",
                        "quelle": "Regel (3. Freitag)"})
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


ZEITPUNKT = {"BMO": "vor Börsenbeginn", "AMC": "nach Börsenschluss", "TAS": "während der Börse", "TNS": ""}


def alle_zahlen(heute, bis):
    """Quartalszahlen aller US-gelisteten Aktien (Yahoo-Kalender), wochenweise abgerufen."""
    import time
    C, rows, start = yf.Calendars(), {}, heute
    while start <= bis:
        ende = min(start + timedelta(days=6), bis)
        for off in range(0, 5000, 100):
            df = C.get_earnings_calendar(filter_most_active=False, start=start, end=ende + timedelta(days=1), limit=100, offset=off, force=True)
            if df is None or not len(df):
                break
            for s, r in df.iterrows():
                try:
                    d = r["Event Start Date"].date().isoformat()
                except Exception:
                    continue
                if not (heute.isoformat() <= d <= bis.isoformat()):
                    continue
                mc = r.get("Marketcap")
                eps = r.get("EPS Estimate")
                rows[(str(s), d)] = [str(s), str(r.get("Company") or s)[:60], d, ZEITPUNKT.get(str(r.get("Timing") or ""), ""),
                                     round(float(mc) / 1e9, 1) if mc == mc and mc is not None else None,
                                     round(float(eps), 2) if eps == eps and eps is not None else None]
            if len(df) < 100:
                break
            time.sleep(0.4)
        start = ende + timedelta(days=1)
    return sorted(rows.values(), key=lambda x: (x[2], -(x[4] or 0)))


def splits(heute, bis):
    C, out = yf.Calendars(), []
    for off in range(0, 1000, 100):
        df = C.get_splits_calendar(start=heute, end=bis, limit=100, offset=off, force=True)
        if df is None or not len(df):
            break
        for s, r in df.iterrows():
            try:
                d = r["Payable On"].date().isoformat()
                alt, neu = int(r["Old Share Worth"]), int(r["Share Worth"])
            except Exception:
                continue
            out.append({"datum": d, "zeit": "", "art": "split", "s": str(s), "titel": f"{r.get('Company') or s}: Aktiensplit",
                        "info": f"{neu} neue für {alt} alte" if neu > alt else f"Zusammenlegung {alt} : {neu}", "quelle": "Yahoo Finance"})
        if len(df) < 100:
            break
    return out


def firmen(ticker, namen, heute, bis):
    out = []
    for t in ticker:
        try:
            c = yf.Ticker(t).calendar or {}
        except Exception:
            continue
        ed = c.get("Earnings Date") or []
        for d in ed[:1]:
            d = d if isinstance(d, date) else None
            if d and heute <= d <= bis:
                out.append({"datum": d.isoformat(), "zeit": "", "art": "zahlen", "titel": f"{namen.get(t, t)}: Quartalszahlen", "s": t,
                            "info": "Termin laut Unternehmen/Yahoo" + (" (Spanne)" if len(ed) > 1 else ""), "quelle": "Yahoo Finance"})
        for feld, txt in (("Ex-Dividend Date", "Dividende: Ex-Tag"), ("Dividend Date", "Dividende: Zahltag")):
            d = c.get(feld)
            if isinstance(d, date) and heute <= d <= bis:
                out.append({"datum": d.isoformat(), "zeit": "", "art": "dividende", "titel": f"{namen.get(t, t)}: {txt}", "s": t, "info": "", "quelle": "Yahoo Finance"})
    return out



# ---------- Abo-Kalender für Apple/Google Kalender (öffentlich: nur allgemeine Termine, nie Depots) ----------
ICS_ARTEN = {"zinsen", "inflation", "arbeit", "konjunktur", "zahlen", "feiertag", "verfall"}


def _ics_text(s):
    return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _ics_falten(zeile):  # RFC 5545: Zeilen höchstens 75 Bytes
    b, out = zeile.encode("utf-8"), []
    while len(b) > 75:
        n = 75 if not out else 74
        while (b[n] & 0xC0) == 0x80:  # nicht mitten in einem UTF-8-Zeichen trennen
            n -= 1
        out.append(b[:n].decode("utf-8")); b = b[n:]
    out.append(b.decode("utf-8"))
    return "\r\n ".join(out)


def ics_text(termine, stand):
    from zoneinfo import ZoneInfo
    import hashlib
    berlin = ZoneInfo("Europe/Berlin")
    jetzt = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    z = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Kursfalke//Termine//DE", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
         "X-WR-CALNAME:Kursfalke Börsentermine", "X-WR-TIMEZONE:Europe/Berlin",
         "X-WR-CALDESC:Zinsentscheide\\, US-Daten\\, Quartalszahlen\\, Börsenfeiertage und großer Verfall. Erinnerung am Vortag um 9 Uhr.",
         "REFRESH-INTERVAL;VALUE=DURATION:PT6H", "X-PUBLISHED-TTL:PT6H"]
    n = 0
    for t in termine:
        if t.get("art") not in ICS_ARTEN or (t["art"] == "verfall" and "Großer" not in t.get("titel", "")):
            continue
        d = datetime.strptime(t["datum"], "%Y-%m-%d").date()
        titel = t["titel"]
        info = t.get("info") or ""
        if t["art"] == "zahlen":
            zp = info.split(" · ")[0] if info.split(" · ")[0] in ("vor Börsenbeginn", "nach Börsenschluss", "während der Börse") else ""
            titel = f"{titel} ({t['s']})" + (f" – {zp}" if zp else "")
        uid = hashlib.sha1(f"{t['art']}|{t.get('s') or titel}|{t['datum']}".encode()).hexdigest()[:20] + "@kursfalke"
        beschr = " · ".join(x for x in [info, "Quelle: " + t.get("quelle", "")] if x.strip(" ·"))
        z += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{jetzt}", _ics_falten("SUMMARY:" + _ics_text(titel))]
        zeit = (t.get("zeit") or "").strip()
        if len(zeit) == 5 and zeit[2] == ":":
            start = datetime(d.year, d.month, d.day, int(zeit[:2]), int(zeit[3:]), tzinfo=berlin)
            ende = start + timedelta(minutes=30)
            fmt = lambda x: x.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            z += [f"DTSTART:{fmt(start)}", f"DTEND:{fmt(ende)}"]
            vortag9 = datetime(d.year, d.month, d.day, 9, 0, tzinfo=berlin) - timedelta(days=1)
            vor_min = int((start - vortag9).total_seconds() // 60)
        else:
            z += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}", "TRANSP:TRANSPARENT"]
            vor_min = 15 * 60  # Tagesbeginn 0 Uhr minus 15 Std. = Vortag 9 Uhr
        if beschr:
            z.append(_ics_falten("DESCRIPTION:" + _ics_text(beschr)))
        z += ["BEGIN:VALARM", "ACTION:DISPLAY", _ics_falten("DESCRIPTION:" + _ics_text("Morgen: " + titel)),
              f"TRIGGER:-PT{vor_min}M", "END:VALARM", "END:VEVENT"]
        n += 1
    z.append("END:VCALENDAR")
    return "\r\n".join(_ics_falten(x) if "\r\n" not in x else x for x in z) + "\r\n", n


def ics_schreiben(res):
    txt, n = ics_text(res["termine"], res["stand"])
    if n:  # leerer Kalender würde Abos leeren – dann alte Datei behalten
        with open(os.path.join(OUT, "kalender.ics"), "w", encoding="utf-8", newline="") as f:
            f.write(txt)
    print("Abo-Kalender:", n, "Termine")


def main():
    heute = datetime.now(timezone.utc).date()
    bis = heute + timedelta(days=120)
    info = json.load(open(os.path.join(OUT, "info.json"), encoding="utf-8"))
    namen = {e["ticker"]: e["name"] for e in info.get("entities", []) if e.get("art") == "firma" and e.get("ticker")}
    for r in json.load(open(os.path.join(OUT, "signale.json"), encoding="utf-8"))["rows"]:
        namen.setdefault(r["ticker"], r.get("name") or r["ticker"])
    try:
        d = json.load(open(os.path.join(OUT, "desk.json"), encoding="utf-8"))
        for t in (d.get("tipps") or []) + (d.get("geheimtipps") or []):
            if "=" not in t["ticker"] and "^" not in t["ticker"] and "-USD" not in t["ticker"]:
                namen.setdefault(t["ticker"], t.get("name") or t["ticker"])
    except Exception:
        pass
    termine, fehler = [], []
    for name, fn in (("Fed", fed), ("EZB", ezb), ("US-Inflation", lambda: cpi(heute.isoformat())), ("US-Konjunkturdaten", lambda: fred_weitere(heute.isoformat())),
                     ("Börsenfeiertage", lambda: feiertage(heute, bis)), ("Optionsverfall", lambda: verfall(heute, bis))):
        try:
            termine += [x for x in fn() if heute.isoformat() <= x["datum"] <= bis.isoformat()]
        except Exception as e:
            fehler.append(f"{name}: {str(e)[:60]}")
    termine += firmen(sorted(namen), namen, heute, bis)
    alle = []
    try:
        alle = alle_zahlen(heute, heute + timedelta(days=90))
    except Exception as e:
        fehler.append(f"Quartalszahlen aller US-Aktien: {str(e)[:60]}")
    zp = {(r[0], r[2]): r[3] for r in alle}
    for t in termine:  # bekannte Firmen: Zeitpunkt (vor/nach Börse) ergänzen
        if t["art"] == "zahlen" and zp.get((t.get("s"), t["datum"])):
            t["info"] = zp[(t["s"], t["datum"])] + " · " + t["info"]
    try:  # Splits nur bei bekannten oder größeren Werten (ab 2 Mrd. $), sonst Rauschen
        gross = {r[0] for r in alle if (r[4] or 0) >= 2}
        termine += [x for x in splits(heute, bis) if x["s"] in namen or x["s"] in gross]
    except Exception as e:
        fehler.append(f"Aktiensplits: {str(e)[:60]}")
    seen, uniq = set(), []
    for t in termine:
        k = (t["datum"], t["titel"])
        if k not in seen:
            seen.add(k); uniq.append(t)
    termine = uniq
    termine.sort(key=lambda x: (x["datum"], x.get("zeit") or "99", x["titel"]))
    res = {"stand": datetime.now(timezone.utc).isoformat(timespec="minutes"), "von": heute.isoformat(), "bis": bis.isoformat(), "termine": termine,
           "fehlt": fehler + ([] if os.getenv("FRED_API_KEY") else ["US-Inflation: ohne FRED-Schlüssel keine Termine"]),
           "quellen": "federalreserve.gov, ecb.europa.eu, FRED, Yahoo Finance", "alle_anzahl": len(alle)}
    with open(os.path.join(OUT, "kalender.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    if alle:  # sonst bleibt die alte Datei stehen
        with open(os.path.join(OUT, "kalender_alle.json"), "w", encoding="utf-8") as f:
            json.dump({"stand": res["stand"], "felder": ["s", "name", "datum", "zeitpunkt", "boersenwert_mrd_usd", "eps_schaetzung"], "zeilen": alle},
                      f, ensure_ascii=False, separators=(",", ":"))
    try:
        ics_schreiben(res)
    except Exception as e:
        print("::warning::Abo-Kalender:", str(e)[:200])
    from collections import Counter
    print("Kalender:", dict(Counter(t["art"] for t in termine)), "| alle US-Quartalszahlen:", len(alle), "| fehlt:", res["fehlt"])


if __name__ == "__main__" and "--nur-ics" in sys.argv:
    ics_schreiben(json.load(open(os.path.join(OUT, "kalender.json"), encoding="utf-8")))
elif __name__ == "__main__":
    main()
