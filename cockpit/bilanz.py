"""Langzeit-Bilanz der Tipps und Meldungen (Master-Prompt 3.2) – Morgen-Build, schreibt out/bilanz.json.

Grundlage ist das Tipp-Archiv (Branch „archiv“), gewertet wird immer Version 1 (Original-Empfehlung).
Je Tipp: Einstieg = Kurs der Empfehlung. Danach werden die Tageskurse (Hoch/Tief/Schluss, Yahoo Finance) ab dem Tag nach dem
Kursdatum durchgegangen: Stop berührt → Ergebnis am Stop, Ziel berührt → Ergebnis am Ziel; beides am selben Tag → Stop (vorsichtig).
Sonst Ende: Schließung im Archiv (bei Live-Schließungen das dort gespeicherte Ergebnis), bei übernommenen Tipps ohne überliefertes Ende
der Schlusskurs am letzten Tag in der Morgenliste (als Annahme gekennzeichnet). Offene Tipps: letzter Schlusskurs, „offen“.
Vergleich: S&P 500 über denselben Zeitraum. Kosten (Gebühr, Spread) zieht die App nach deiner Einstellung ab.
Meldungen: erwartete Richtung (steigt/fällt) gegen die tatsächliche Kursveränderung bis 3 Handelstage danach.
"""
import json, os, re, urllib.request
from datetime import datetime, timezone

import pandas as pd
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.getenv("GITHUB_REPOSITORY", "kzr5wwhnyt-oss/markt-cockpit")


def archiv_laden(name):
    lokal = os.getenv("ARCHIV_DIR")
    if lokal:
        p = os.path.join(lokal, name)
        roh = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
    else:
        try:
            with urllib.request.urlopen(f"https://raw.githubusercontent.com/{REPO}/archiv/{name}", timeout=30) as r:
                roh = r.read().decode("utf-8")
        except Exception as e:
            print(f"Bilanz: {name} nicht geladen ({str(e)[:80]})")
            return []
    return [json.loads(z) for z in roh.splitlines() if z.strip()]


def tipps_aus(kette):
    T = {}
    for e in kette:
        x = T.setdefault(e["id"], {"orig": None, "raus": None})
        if e["art"] == "neu" and not x["orig"]:
            x["orig"] = e
        if e["art"] == "raus":
            x["raus"] = e
    return {k: v for k, v in T.items() if v["orig"]}


def kurse(ticker, start):
    raw = yf.download(sorted(set(ticker)), start=start, auto_adjust=False, progress=False, group_by="ticker")
    out = {}
    for t in set(ticker):
        try:
            d = raw[t][["High", "Low", "Close"]].dropna()
        except Exception:
            continue
        if len(d):
            d.index = [i.strftime("%Y-%m-%d") for i in d.index]
            out[t] = d
    return out


def werten(tid, x, K, spx, heute):
    t, o = x["orig"]["tipp"], x["orig"]
    E, S, Z, rich = t.get("kurs"), t.get("stop"), t.get("ziel"), t.get("richtung")
    start = t.get("kurs_datum") or tid[:10]
    basis = {"id": tid, "t": t.get("ticker"), "name": t.get("name") or t.get("ticker"), "richtung": rich, "geheim": bool(t.get("geheim")),
             "quelle": "update" if re.search(r"-\d{4}$", tid[:-2]) or (o.get("quelle") == "update") else "morgen", "start": tid[:10]}
    d = K.get(t.get("ticker"))
    if d is None or not E or rich not in ("long", "short"):
        return dict(basis, status="keine Kursdaten")
    sg = 1 if rich == "long" else -1
    r = x["raus"]
    annahme = None
    if r and r.get("herkunft") == "Live-Dienst":
        ende = r["zeit"][:10]
    elif r:
        m = re.search(r"am (\d\d)\.(\d\d)\.(\d{4})", (r.get("raus") or {}).get("grund", ""))
        ende = f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else tid[:10]
        annahme = "Ende nicht überliefert – gewertet bis Schluss am letzten Tag in der Morgenliste"
    else:
        ende = heute
    fenster = d[(d.index > start) & (d.index <= ende)]
    if not len(fenster) and r:  # z. B. am Wochenende empfohlen und vor dem nächsten Handelstag ersetzt
        fenster = d[d.index > start].iloc[:1]
        if len(fenster):
            annahme = "vor dem ersten Handelstag ersetzt – gewertet am nächsten Handelstag"
    status, aus, aus_tag = None, None, None
    for tag, z in fenster.iterrows():
        stop_hit = S and ((z.Low <= S) if sg > 0 else (z.High >= S))
        ziel_hit = Z and ((z.High >= Z) if sg > 0 else (z.Low <= Z))
        if stop_hit:
            status, aus, aus_tag = "Stop", S, tag
            break
        if ziel_hit:
            status, aus, aus_tag = "Ziel", Z, tag
            break
    if status is None:
        if not len(fenster):
            return dict(basis, status="noch kein Handelstag", ende=ende)
        aus_tag = fenster.index[-1]
        aus = float(fenster.Close.iloc[-1])
        status = "offen" if not r else "geschlossen"
        live_perf = ((r or {}).get("raus") or {}).get("perf")
        if r and r.get("herkunft") == "Live-Dienst" and isinstance(live_perf, (int, float)):
            pct = float(live_perf)
            aus = E * (1 + sg * pct / 100)
    pct = (aus / E - 1) * 100 * sg
    s0 = spx[spx.index <= start]
    s1 = spx[spx.index <= aus_tag]
    spx_pct = (float(s1.iloc[-1]) / float(s0.iloc[-1]) - 1) * 100 if len(s0) and len(s1) else None
    return dict(basis, status=status, ende=aus_tag, pct=round(pct, 3), spx_pct=None if spx_pct is None else round(spx_pct, 3),
                tage=int(len(fenster[fenster.index <= aus_tag])), annahme=annahme)


def meldungen_werten(mk, K):
    out = []
    for e in mk:
        m = e.get("meldung") or {}
        d = K.get(m.get("s"))
        tag = (e.get("zeit") or "")[:10]
        if d is None or m.get("richtung") not in ("steigt", "faellt"):
            out.append({"id": e["id"], "typ": m.get("typ"), "richtung": m.get("richtung"), "staerke": m.get("staerke"), "status": "nicht wertbar"})
            continue
        vor = d[d.index < tag]
        nach = d[d.index >= tag]
        basis = m.get("k") if isinstance(m.get("k"), (int, float)) else (float(vor.Close.iloc[-1]) if len(vor) else None)
        if basis is None or len(nach) < 2:
            out.append({"id": e["id"], "typ": m.get("typ"), "richtung": m["richtung"], "staerke": m.get("staerke"), "status": "zu früh"})
            continue
        bis = nach.iloc[1:4]
        pct = (float(bis.Close.iloc[-1]) / basis - 1) * 100
        ok = pct > 0 if m["richtung"] == "steigt" else pct < 0
        out.append({"id": e["id"], "typ": m.get("typ"), "s": m.get("s"), "richtung": m["richtung"], "staerke": m.get("staerke"),
                    "status": "eingetreten" if ok else "nicht eingetreten", "pct": round(pct, 2), "tage": len(bis)})
    return out


def main():
    tk = archiv_laden("tipps.jsonl")
    mk = archiv_laden("meldungen.jsonl")
    heute = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    T = tipps_aus(tk)
    ticker = [x["orig"]["tipp"].get("ticker") for x in T.values() if x["orig"]["tipp"].get("ticker")]
    ticker += [(e.get("meldung") or {}).get("s") for e in mk if (e.get("meldung") or {}).get("s")]
    anfang = min([k[:10] for k in T] + [(e.get("zeit") or heute)[:10] for e in mk] + [heute])
    start = (pd.Timestamp(anfang) - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
    K = kurse(ticker + ["^GSPC"], start) if ticker else {}
    spx = K.get("^GSPC", pd.DataFrame({"Close": []})).Close
    trades = [werten(tid, x, K, spx, heute) for tid, x in sorted(T.items())]
    res = {"stand": datetime.now(timezone.utc).isoformat(timespec="minutes"), "trades": trades, "meldungen": meldungen_werten(mk, K),
           "methode": __doc__.split("\n\n", 1)[1].strip(), "quellen": "Tipp-Archiv, Yahoo Finance (Tageskurse)"}
    with open(os.path.join(HERE, "out", "bilanz.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    gew = [t for t in trades if "pct" in t]
    print(f"Bilanz: {len(trades)} Tipps, {len(gew)} gewertet, {sum(1 for t in gew if t['status'] == 'offen')} offen, "
          f"{len(res['meldungen'])} Meldungen")


if __name__ == "__main__":
    main()
