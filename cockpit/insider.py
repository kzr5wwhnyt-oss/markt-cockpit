"""Insider-Käufe (SEC Form 4) und Depots großer Investoren (SEC 13F) für den Schnell-Radar.

Form 4: Vorstände, Aufsichtsräte und Großaktionäre (>10 %) müssen eigene Geschäfte binnen 2 Werktagen melden.
Gezählt werden nur Käufe über die Börse (Code „P“) – Aktienzuteilungen, Optionen und Verkäufe sind kein Kaufsignal.
13F: Fonds ab 100 Mio. $ melden ihr US-Depot einmal pro Quartal (bis 45 Tage nach Quartalsende).
"""
import html, re, time
from datetime import datetime, timedelta, timezone

import meldungen as M
import radar

FEED4 = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=4&count=100&output=atom"
MAX_ABRUFE = 14            # Form-4-Dokumente pro Durchgang (SEC erlaubt 10 Abrufe/Sekunde)
LISTE_MIN = 50_000         # ab diesem Kaufwert in die Insider-Liste
EIL_MIN = 500_000          # Eilmeldung ab diesem Wert …
EIL_CHEF_MIN = 200_000     # … bzw. bei Chef/Finanzchef schon ab diesem
EIL_GRUPPE_MIN = 300_000   # … oder wenn mehrere Insider binnen 14 Tagen kaufen
MIN_BW = 2e8               # Mindest-Börsenwert

# Bekannte Investoren (SEC-Nummern geprüft am 22.12.2026)
FONDS = [(1067983, "Berkshire Hathaway", "Warren Buffett / Greg Abel"), (1336528, "Pershing Square", "Bill Ackman"),
         (1536411, "Duquesne Family Office", "Stanley Druckenmiller"), (1656456, "Appaloosa", "David Tepper"),
         (1040273, "Third Point", "Dan Loeb"), (1061768, "Baupost", "Seth Klarman"), (921669, "Icahn", "Carl Icahn"),
         (1029160, "Soros Fund Management", "George Soros"), (1350694, "Bridgewater", "größter Hedgefonds der Welt"),
         (1167483, "Tiger Global", "Chase Coleman"), (1135730, "Coatue", "Philippe Laffont"), (1697748, "ARK Invest", "Cathie Wood")]


def _sec(url, timeout=20):
    time.sleep(0.12)
    return radar._get(url, radar.SEC_UA, timeout)


def _f(x, tag):
    m = re.search(rf"<(?:\w+:)?{tag}>\s*(?:<value>)?\s*(.*?)\s*(?:</value>)?\s*</(?:\w+:)?{tag}>", x, re.S)
    return m.group(1).strip() if m else ""


def _num(s):
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return 0.0


# ---------- Form 4 ----------
def form4_lesen(index_url):
    """Liest eine Form-4-Meldung: Firma, Käufer, Rolle, Käufe über die Börse."""
    idx = _sec(index_url).text
    xs = [u for u in re.findall(r'href="(/Archives/[^"]+\.xml)"', idx) if "/xsl" not in u]
    if not xs:
        return None
    x = _sec("https://www.sec.gov" + xs[0]).text
    rel = _f(x, "reportingOwnerRelationship")
    rolle = []
    titel = _f(rel, "officerTitle")
    if _f(rel, "isOfficer") in ("1", "true"):
        rolle.append(titel or "Vorstand")
    if _f(rel, "isDirector") in ("1", "true"):
        rolle.append("Aufsichtsrat")
    if _f(rel, "isTenPercentOwner") in ("1", "true"):
        rolle.append("Großaktionär (>10 %)")
    kaeufe, nach, datum = [], 0.0, ""
    for t in re.findall(r"<nonDerivativeTransaction>(.*?)</nonDerivativeTransaction>", x, re.S):
        if _f(t, "transactionCode") != "P" or _f(t, "transactionAcquiredDisposedCode") != "A":
            continue
        stk, px = _num(_f(t, "transactionShares")), _num(_f(t, "transactionPricePerShare"))
        if stk and px:
            kaeufe.append(stk * px)
            nach = max(nach, _num(_f(t, "sharesOwnedFollowingTransaction")))
            datum = max(datum, _f(t, "transactionDate")[:10])
    if not kaeufe:
        return {"kauf": False}
    wert = sum(kaeufe)
    return {"kauf": True, "s": _f(x, "issuerTradingSymbol").upper().replace(".", "-"), "firma": _f(x, "issuerName"),
            "wer": _f(x, "rptOwnerName"), "rolle": ", ".join(rolle) or "Insider", "chef": bool(re.search(r"\b(CEO|CFO|Chief Executive|Chief Financial|President)\b", titel, re.I)),
            "wert": round(wert), "nach": nach, "datum": datum}


def _wer_lesbar(n):
    """SEC schreibt „Nachname Vorname“ – für die Anzeige umdrehen."""
    t = n.replace(",", " ").split()
    return " ".join(t[1:] + t[:1]).title() if len(t) >= 2 else n.title()


def insider_ereignisse(R, jetzt):
    """Neue Insider-Käufe aus dem SEC-Strom der letzten Minuten."""
    L = R.setdefault("ins_liste", [])
    grenze = (jetzt - timedelta(days=7)).isoformat()
    R["ins_liste"] = L = [x for x in L if x["z"] >= grenze]
    alt = (jetzt - timedelta(days=1)).isoformat()
    R["gesehen"] = {k: v for k, v in R["gesehen"].items() if not k.startswith("f4-") or v >= alt}  # Form 4 kommt hundertfach am Tag
    s = radar._get(FEED4, radar.SEC_UA, 20).text
    out, abrufe = [], 0
    for e in re.findall(r"<entry>(.*?)</entry>", s, re.S):
        tm = re.search(r"<title>4 - (.+?) \((\d{10})\) \(Issuer\)</title>", e)
        if not tm:
            continue
        link = re.search(r'href="([^"]+)"', e).group(1)
        acc = re.search(r"(\d{10}-\d{2}-\d{6})", link)
        key = "f4-" + (acc.group(1) if acc else link)
        if key in R["gesehen"]:
            continue
        upd = re.search(r"<updated>(.*?)</updated>", e)
        dt = datetime.fromisoformat(upd.group(1)) if upd else jetzt
        if abrufe >= MAX_ABRUFE:
            break  # Rest im nächsten Durchgang
        R["gesehen"][key] = jetzt.isoformat()
        if not radar._frisch(dt, jetzt):
            continue
        abrufe += 1
        try:
            f4 = form4_lesen(link)
        except Exception as ex:
            M.log(f"::warning::Form 4 {link[-30:]}: {str(ex)[:100]}")
            continue
        if not f4 or not f4["kauf"] or f4["wert"] < LISTE_MIN or not f4["s"]:
            continue
        sym, bw = f4["s"], radar.boersenwert(f4["s"])
        if bw and bw < MIN_BW:
            continue
        eintrag = {"s": sym, "n": M.kurzname(f4["firma"]), "wer": _wer_lesbar(f4["wer"]), "rolle": f4["rolle"], "chef": f4["chef"],
                   "wert": f4["wert"], "datum": f4["datum"], "u": link, "z": jetzt.isoformat(timespec="minutes")}
        L.append(eintrag)
        gruppe = [x for x in L if x["s"] == sym and x["z"] >= (jetzt - timedelta(days=14)).isoformat()]
        n_pers = len({x["wer"] for x in gruppe})
        summe = sum(x["wert"] for x in gruppe)
        eil = f4["wert"] >= EIL_MIN or (f4["chef"] and f4["wert"] >= EIL_CHEF_MIN) or (n_pers >= 2 and summe >= EIL_GRUPPE_MIN)
        if not eil or not bw:
            continue
        sperre = f"{sym}-insider"
        if R["sec_tk"].get(sperre, "") >= (jetzt - timedelta(days=3)).isoformat() and n_pers < 3:
            continue
        R["sec_tk"][sperre] = jetzt.isoformat()
        out.append({"typ": "insider", "art": "Insider-Kauf", "form": "4", "s": sym, "n": M.kurzname(f4["firma"]), "mcap": bw,
                    "z": dt.astimezone(timezone.utc).isoformat(timespec="seconds"), "u": link,
                    "titel_roh": f"{_wer_lesbar(f4['wer'])} ({f4['rolle']}) kauft für {f4['wert']:,.0f} $".replace(f"{f4['wert']:,.0f}", f"{f4['wert']:,.0f}".replace(",", ".")),
                    "daten": {"kaeufer": _wer_lesbar(f4["wer"]), "rolle": f4["rolle"], "kaufwert_usd": f4["wert"], "handelstag": f4["datum"],
                              "aktien_danach": f4["nach"], "insider_14_tage": n_pers, "summe_14_tage_usd": summe,
                              "anteil_am_boersenwert_promille": round(summe / bw * 1000, 3)}})
    return out


def insider_liste(R):
    L = sorted(R.get("ins_liste", []), key=lambda x: -x["wert"])[:25]
    return {"stand": datetime.now(timezone.utc).isoformat(timespec="minutes"), "liste": L}


# ---------- 13F ----------
_STOP = set("INC CORP CORPORATION CO COMPANY LTD LIMITED PLC HLDGS HLDG HOLDINGS HOLDING GROUP GRP THE CL CLASS A B C COM NEW DEL "
            "SA NV AG SE LLC LP ADR SPONSORED SPON SHS ORD N V TR TRUST INTL".split())
_LISTE = []


def _norm(s):
    s = re.sub(r"/.*", "", s.upper())
    s = re.sub(r"[^A-Z0-9 ]", " ", s.replace("&", " AND "))
    return [w for w in s.split() if w not in _STOP]


def name_zu_ticker(name):
    """13F nennt nur Firmennamen (abgekürzt). Zuordnung über die SEC-Firmenliste; unsicher → None."""
    if not _LISTE:
        for cik, (tk, titel) in radar.cik_ticker().items():
            _LISTE.append((tk, _norm(titel)))
    n = _norm(name)
    if not n:
        return None
    for t, w in _LISTE:
        if w == n:
            return t
    ok = lambda a, b: b.startswith(a) or a.startswith(b) or (len(a) >= 3 and a[:3] == b[:3] and len(a) <= 5)
    for t, w in _LISTE:
        if len(w) >= len(n) and n[0][:4] == w[0][:4] and all(ok(a, b) for a, b in zip(n, w)):
            return t
    return None


def depot(cik, acc):
    a = acc.replace("-", "")
    idx = _sec(f"https://www.sec.gov/Archives/edgar/data/{cik}/{a}/{acc}-index.htm").text
    x = ""
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", idx, re.S):
        if "INFORMATION TABLE" in r.upper():
            u = [u for u in re.findall(r'href="([^"]+\.xml)"', r) if "xsl" not in u]
            if u:
                x = _sec("https://www.sec.gov" + u[0], 40).text
                break
    H = {}
    for it in re.findall(r"<(?:\w+:)?infoTable>(.*?)</(?:\w+:)?infoTable>", x, re.S):
        if _f(it, "putCall"):
            continue  # Optionen nicht mitzählen
        c = _f(it, "cusip")
        h = H.setdefault(c, {"n": html.unescape(_f(it, "nameOfIssuer")), "wert": 0.0, "stk": 0.0})
        h["wert"] += _num(_f(it, "value"))
        h["stk"] += _num(_f(it, "sshPrnamt"))
    # Manche Fonds melden (veraltet) in Tausend Dollar: dann liegt der rechnerische Preis je Aktie fast immer unter 1 $
    px = sorted(h["wert"] / h["stk"] for h in H.values() if h["stk"])
    if px and px[len(px) // 2] < 0.5:
        for h in H.values():
            h["wert"] *= 1000
    return H


def _pos(c, h, tot):
    return {"n": h["n"].title(), "s": name_zu_ticker(h["n"]), "wert": round(h["wert"]), "anteil": round(h["wert"] / tot * 100, 1) if tot else None}


def vergleich(neu, alt):
    tot = sum(h["wert"] for h in neu.values()) or 1
    top = [_pos(c, h, tot) for c, h in sorted(neu.items(), key=lambda kv: -kv[1]["wert"])[:10]]
    rein = [_pos(c, h, tot) for c, h in sorted(neu.items(), key=lambda kv: -kv[1]["wert"]) if c not in alt][:6]
    raus = [{"n": h["n"].title(), "s": name_zu_ticker(h["n"]), "wert": round(h["wert"])} for c, h in sorted(alt.items(), key=lambda kv: -kv[1]["wert"]) if c not in neu][:6]
    mehr, weniger = [], []
    for c, h in neu.items():
        if c in alt and alt[c]["stk"]:
            d = (h["stk"] / alt[c]["stk"] - 1) * 100
            p = dict(_pos(c, h, tot), d=round(d))
            if d >= 20 and h["wert"] >= tot * 0.003:
                mehr.append(p)
            elif d <= -20 and alt[c]["wert"] >= tot * 0.003:
                weniger.append(p)
    mehr.sort(key=lambda p: -p["wert"])
    weniger.sort(key=lambda p: -p["wert"])
    return {"summe": round(tot), "anzahl": len(neu), "top": top, "neu": rein, "raus": raus, "mehr": mehr[:6], "weniger": weniger[:6]}


def fonds_pruefen(R, jetzt):
    """Prüft, ob ein bekannter Investor ein neues Quartalsdepot gemeldet hat. Neue Meldung → Ereignis (nicht beim ersten Einlesen)."""
    F = R.setdefault("fonds", {})
    out = []
    for cik, name, wer in FONDS:
        try:
            d = radar._get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", radar.SEC_UA, 20).json()
            time.sleep(0.12)
            r = d["filings"]["recent"]
            idx = [i for i, f in enumerate(r["form"]) if f == "13F-HR"]
            if not idx:
                continue
            acc = r["accessionNumber"][idx[0]]
            if (F.get(str(cik)) or {}).get("acc") == acc:
                continue
            neu = depot(cik, acc)
            alt = depot(cik, r["accessionNumber"][idx[1]]) if len(idx) > 1 else {}
            v = vergleich(neu, alt)
            erst = str(cik) not in F
            F[str(cik)] = {"acc": acc, "cik": cik, "n": name, "wer": wer, "quartal": r["reportDate"][idx[0]], "eingereicht": r["filingDate"][idx[0]],
                           "u": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.htm", **v}
            M.log(f"13F {name}: {r['reportDate'][idx[0]]} – {v['anzahl']} Positionen, neu {len(v['neu'])}, raus {len(v['raus'])}")
            if erst:
                continue
            haupt = next((p for p in v["neu"] + v["mehr"] if p.get("s")), None)
            if not haupt:
                continue
            bw = radar.boersenwert(haupt["s"]) or 0
            out.append({"typ": "fonds", "art": "Depot-Update", "form": "13F", "s": haupt["s"], "n": name, "mcap": bw,
                        "z": jetzt.isoformat(timespec="seconds"), "u": F[str(cik)]["u"],
                        "titel_roh": f"{name} ({wer}): Depot zum {r['reportDate'][idx[0]]}",
                        "daten": {"investor": name, "kopf": wer, "quartal_ende": r["reportDate"][idx[0]], "depotwert_mrd_usd": round(v["summe"] / 1e9, 1),
                                  "neu_gekauft": [f"{p['n']} ({p['s'] or '?'}) {p['wert'] / 1e6:,.0f} Mio. $" for p in v["neu"]],
                                  "aufgestockt": [f"{p['n']} ({p['s'] or '?'}) +{p['d']} %" for p in v["mehr"]],
                                  "verkauft": [f"{p['n']} ({p['s'] or '?'})" for p in v["raus"]],
                                  "reduziert": [f"{p['n']} ({p['s'] or '?'}) {p['d']} %" for p in v["weniger"]]}})
        except Exception as ex:
            M.log(f"::warning::13F {name}: {str(ex)[:120]}")
    return out


def fonds_liste(R):
    F = sorted((R.get("fonds") or {}).values(), key=lambda f: f.get("eingereicht", ""), reverse=True)
    return [{k: f.get(k) for k in ("n", "wer", "quartal", "eingereicht", "u", "summe", "anzahl", "top", "neu", "raus", "mehr", "weniger")} for f in F]
