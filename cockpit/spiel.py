"""Spielgeld-Duell Simon gegen Max (Master-Prompt 3.4) – läuft im Live-Dienst.

Regeln (für beide gleich): Start 10.000 €, je Order 1 € Gebühr + 0,1 % Spread, Long und Short, kein Kredit.
Der Ausführungskurs kommt immer vom Live-Dienst (live.json → q), nie vom Handy. Ist die Börse zu oder der Kurs nicht von heute,
wartet die Order und wird zum ersten Kurs nach Öffnung ausgeführt. Kurse sind die Abrufkurse des Live-Dienstes (Yahoo, ggf. verzögert).
Orders kommen verschlüsselt über ntfy (meldungen.anmeldungen_lesen → state["_orders"]).
Öffentlich in live.json["spiel"] (Spielgeld, beide sehen alles).
"""
import re
from datetime import datetime, timedelta

START, GEBUEHR, SPREAD = 10000.0, 1.0, 0.001
PERSONEN = ("simon", "max")
TICKER = re.compile(r"^[A-Z0-9^][A-Z0-9.\-=^]{0,14}$")


def waehrung(s):
    return "EUR" if s.endswith((".DE", ".F", ".PA", ".AS", ".MI", ".MC")) or s in ("^GDAXI", "^STOXX50E") else "USD"


def boerse_offen(s, jetzt):
    """Handelszeit in deutscher Zeit (jetzt in Europe/Berlin). Krypto immer."""
    if s.endswith("-USD") or s.endswith("-EUR"):
        return True
    if jetzt.weekday() >= 5:
        return False
    t = jetzt.hour * 60 + jetzt.minute
    if waehrung(s) == "EUR":
        return 9 * 60 <= t < 17 * 60 + 30
    return 15 * 60 + 30 <= t < 22 * 60


def kurs_eur(s, q):
    r = q.get(s)
    if not r:
        return None
    if waehrung(s) == "EUR":
        return r[0]
    fx = (q.get("EURUSD=X") or [None])[0]
    return r[0] / fx if fx else None


def _konto(S, p, heute):
    return S["konten"].setdefault(p, {"cash": START, "pos": {}, "start": heute, "real": []})


def _ausfuehren(k, o, q, jetzt):
    """Gibt (ok, text, trade) zurück. Positionen: n > 0 long, n < 0 short; ek = Durchschnittskurs in EUR."""
    s, art = o["s"], o["art"]
    px = kurs_eur(s, q)
    if not px:
        return False, "kein Kurs", None
    kauf = art in ("kauf", "eindecken")
    eff = px * (1 + SPREAD) if kauf else px * (1 - SPREAD)
    pos = k["pos"].get(s, {"n": 0.0, "ek": 0.0})
    n = float(o.get("n") or 0) or (float(o.get("eur") or 0) / eff)
    if art == "verkauf":
        n = min(n, max(pos["n"], 0)) if pos["n"] > 0 else 0
    if art == "eindecken":
        n = min(n, max(-pos["n"], 0)) if pos["n"] < 0 else 0
    if n <= 0:
        return False, "keine passende Position", None
    menge = n if kauf else -n
    wert = n * eff
    eq = equity(k, q)
    if art == "kauf" and wert + GEBUEHR > k["cash"]:
        return False, "nicht genug Spielgeld", None
    if art == "short":
        short_neu = sum(-v["n"] * (kurs_eur(t, q) or v["ek"]) for t, v in k["pos"].items() if v["n"] < 0) + wert
        if short_neu > eq:
            return False, "Short größer als das Depot", None
    pnl = None
    if (pos["n"] > 0 and menge < 0) or (pos["n"] < 0 and menge > 0):  # Position wird (teilweise) geschlossen
        pnl = (eff - pos["ek"]) * n * (1 if pos["n"] > 0 else -1) - GEBUEHR
        k["real"].append(round(pnl, 2))
        neu_n = pos["n"] + menge
        pos = {"n": neu_n, "ek": pos["ek"] if abs(neu_n) > 1e-9 else 0.0}
    else:
        neu_n = pos["n"] + menge
        pos = {"n": neu_n, "ek": (pos["ek"] * abs(pos["n"]) + eff * n) / abs(neu_n)}
    k["cash"] += (-wert if kauf else wert) - GEBUEHR
    if abs(pos["n"]) < 1e-9:
        k["pos"].pop(s, None)
    else:
        k["pos"][s] = {"n": round(pos["n"], 6), "ek": round(pos["ek"], 6)}
    r = q[s]
    return True, "ausgeführt", {"z": jetzt.isoformat(timespec="minutes"), "s": s, "art": art, "n": round(n, 6), "kurs": r[0], "kurs_datum": r[2],
                                "kurs_eur": round(eff, 4), "wert": round(wert, 2), "geb": GEBUEHR, "pnl": None if pnl is None else round(pnl, 2)}


def sofort(jetzt, live, state, holen):
    """Orders sofort ausführen (zwischen den 5-Minuten-Durchgängen): frische Kurse nur für die bestellten Werte
    und den Euro-Kurs holen (holen(liste) -> {ticker: [kurs, pct, datum, vortag]}), dann wie gewohnt zyklus()."""
    if not state.get("_orders"):
        return False
    T = {str(o.get("s", "")).upper()[:16] for o in state.get("_orders", []) if o.get("art") != "storno"}
    T = sorted(t for t in T if TICKER.match(t))[:10]
    try:
        frisch = holen(sorted(set(T) | {"EURUSD=X", "^GDAXI"})) if T else {}  # mindestens zwei Werte, damit der Abruf einheitlich bleibt
    except Exception:
        frisch = {}
    q = dict(live.get("q") or {})
    q.update(frisch)
    live["q"] = q
    zyklus(jetzt, live, state)
    return True


def equity(k, q):
    return k["cash"] + sum(v["n"] * (kurs_eur(s, q) or v["ek"]) for s, v in k["pos"].items())


def ticker(state):
    """Werte, für die der Live-Dienst Kurse braucht (Positionen und wartende Orders)."""
    S = state.get("spiel") or {}
    out = {s for k in (S.get("konten") or {}).values() for s in k.get("pos", {})}
    out |= {o["s"] for o in S.get("warte", [])}
    out |= {o.get("s") for o in state.get("_orders", []) if isinstance(o.get("s"), str)}
    return sorted(s for s in out if s and TICKER.match(s))


def zyklus(jetzt, live, state):
    q = live.get("q") or {}
    heute = jetzt.strftime("%Y-%m-%d")
    S = state.setdefault("spiel", {"konten": {}, "warte": [], "log": [], "verlauf": {}})
    for p in PERSONEN:
        _konto(S, p, heute)
    neu = []
    for o in state.pop("_orders", []):
        if o.get("art") == "storno":  # wartende eigene Order zurückziehen (nur die eigene, nur solange sie noch wartet)
            ziel = str(o.get("ziel", ""))[:24]
            treffer = [w for w in S.get("warte", []) if w.get("id") == ziel and w.get("p") == o.get("p")]
            S["warte"] = [w for w in S.get("warte", []) if w not in treffer]
            for w in treffer:
                S.setdefault("log", []).append({"z": jetzt.isoformat(timespec="minutes"), "p": w["p"], "s": w["s"], "art": w["art"], "id": w["id"], "status": "zurückgezogen"})
            if o.get("p") in PERSONEN:
                S.setdefault("log", []).append({"z": jetzt.isoformat(timespec="minutes"), "p": o["p"], "s": str(o.get("s", ""))[:16], "art": "storno", "id": str(o.get("id", ""))[:24],
                                                "status": "zurückgezogen" if treffer else "nichts mehr offen"})
            continue
        s = str(o.get("s", "")).upper()[:16]
        if o.get("p") not in PERSONEN or not TICKER.match(s) or o.get("art") not in ("kauf", "verkauf", "short", "eindecken"):
            continue
        try:
            n, eur = float(o.get("n") or 0), float(o.get("eur") or 0)
        except (TypeError, ValueError):
            continue
        if not (0 < n < 1e7 or 0 < eur < 1e6):
            continue
        neu.append({"id": str(o.get("id", ""))[:24], "p": o["p"], "s": s, "art": o["art"], "n": n or None, "eur": eur or None,
                    "seit": jetzt.isoformat(timespec="minutes")})
    warte, log = [], S.setdefault("log", [])
    for o in S.get("warte", []) + neu:
        r = q.get(o["s"])
        aktuell = r and (o["s"].endswith("-USD") or r[2] == heute)
        if not r or not boerse_offen(o["s"], jetzt) or not aktuell:
            alt = datetime.fromisoformat(o["seit"]) < jetzt - timedelta(days=5)
            if alt:
                log.append({"z": jetzt.isoformat(timespec="minutes"), "p": o["p"], "s": o["s"], "art": o["art"], "status": "verfallen", "grund": "5 Tage kein handelbarer Kurs"})
            else:
                warte.append(dict(o, grund="kein Kurs" if not r else "Börse zu" if not boerse_offen(o["s"], jetzt) else "noch kein Kurs von heute"))
            continue
        ok, text, tr = _ausfuehren(S["konten"][o["p"]], o, q, jetzt)
        log.append(dict(tr or {"z": jetzt.isoformat(timespec="minutes"), "s": o["s"], "art": o["art"]}, p=o["p"], id=o.get("id"), status=text if not ok else "ausgeführt"))
    S["warte"], S["log"] = warte, log[-200:]
    ver = S.setdefault("verlauf", {})
    out = {"regeln": {"start": START, "gebuehr": GEBUEHR, "spread_pct": SPREAD * 100}, "konten": {}, "warte": warte, "log": S["log"][-60:]}
    for p in PERSONEN:
        k = S["konten"][p]
        eq = equity(k, q)
        v = ver.setdefault(p, [])
        if v and v[-1][0] == heute:
            v[-1][1] = round(eq, 2)
        else:
            v.append([heute, round(eq, 2)])
        del v[:-400]
        spitze, dd = 0.0, 0.0
        for _, w in v:
            spitze = max(spitze, w)
            dd = min(dd, (w / spitze - 1) * 100 if spitze else 0)
        real = k.get("real", [])
        out["konten"][p] = {
            "cash": round(k["cash"], 2), "wert": round(eq, 2), "rendite": round((eq / START - 1) * 100, 2), "start": k["start"],
            "pos": [{"s": s, "n": x["n"], "ek": round(x["ek"], 4), "kurs_eur": round(kurs_eur(s, q) or x["ek"], 4), "kurs_datum": (q.get(s) or [0, 0, None])[2],
                     "wert": round(x["n"] * (kurs_eur(s, q) or x["ek"]), 2), "pct": round(((kurs_eur(s, q) or x["ek"]) / x["ek"] - 1) * 100 * (1 if x["n"] > 0 else -1), 2)}
                    for s, x in sorted(k["pos"].items())],
            "trades": sum(1 for e in S["log"] if e.get("p") == p and e.get("status") == "ausgeführt"),
            "geschlossen": len(real), "treffer": round(sum(1 for x in real if x > 0) / len(real) * 100) if real else None,
            "drawdown": round(dd, 2), "verlauf": v[-120:]}
    live["spiel"] = out
