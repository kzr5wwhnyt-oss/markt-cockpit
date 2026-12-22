"""Kalender (Master-Prompt 3.7) – Morgen-Build, schreibt out/kalender.json.

Quellen (alle kostenlos, nichts geschätzt):
- Zinsentscheide Fed: federalreserve.gov (FOMC-Kalender), Entscheid = letzter Sitzungstag, 20:00 Uhr deutscher Zeit
- Zinsentscheide EZB: ecb.europa.eu (Sitzungskalender), Entscheid = Tag mit Pressekonferenz, 14:15 Uhr deutscher Zeit
- US-Inflation (CPI): FRED-Veröffentlichungstermine (nur mit FRED_API_KEY), 14:30 Uhr deutscher Zeit
- Quartalszahlen und Dividenden: Yahoo Finance (Unternehmenskalender) für Big Player, Geheimtipps, Top 50 und Tipps
Termine ohne bestätigte Uhrzeit stehen ohne Uhrzeit da.
"""
import html, json, os, re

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
    for name, fn in (("Fed", fed), ("EZB", ezb), ("US-Inflation", lambda: cpi(heute.isoformat()))):
        try:
            termine += [x for x in fn() if heute.isoformat() <= x["datum"] <= bis.isoformat()]
        except Exception as e:
            fehler.append(f"{name}: {str(e)[:60]}")
    termine += firmen(sorted(namen), namen, heute, bis)
    termine.sort(key=lambda x: (x["datum"], x.get("zeit") or "99", x["titel"]))
    res = {"stand": datetime.now(timezone.utc).isoformat(timespec="minutes"), "von": heute.isoformat(), "bis": bis.isoformat(), "termine": termine,
           "fehlt": fehler + ([] if os.getenv("FRED_API_KEY") else ["US-Inflation: ohne FRED-Schlüssel keine Termine"]),
           "quellen": "federalreserve.gov, ecb.europa.eu, FRED, Yahoo Finance"}
    with open(os.path.join(OUT, "kalender.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    from collections import Counter
    print("Kalender:", dict(Counter(t["art"] for t in termine)), "| fehlt:", res["fehlt"])


if __name__ == "__main__":
    main()
