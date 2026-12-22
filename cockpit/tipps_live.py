"""Tipps über den Tag (läuft im Live-Dauerlauf, nach meldungen.zyklus).

- Morgens: übernimmt die Tipps aus dem Morgen-Update (out/desk.json). Tipps, die Simon oder Max auf „Behalten“ gewischt haben,
  laufen mit ihrem ursprünglichen Einstiegskurs weiter. „Seit“ zählt, wie viele Tage ein Tipp schon am Stück dabei ist.
- Bewertung wie bei Tinder: Die App schickt „behalten“/„raus“ verschlüsselt über ntfy (meldungen.anmeldungen_lesen sammelt sie).
  „Raus“ entfernt den Tipp für beide sofort, „Behalten“ schützt ihn vor dem Austausch und nimmt ihn in den nächsten Tag mit.
- Ziel oder Stop erreicht → Tipp wandert nach „Raus heute“.
- Tipp-Updates werktags um 09:15 und 15:45 Uhr: freie Plätze werden aufgefüllt, und mindestens ein nicht behaltener,
  schwacher Tipp vom Vortag wird gegen eine frische Idee getauscht. Kandidaten: der ganze Markt (Markt-Scanner) plus das Screening.
  Nach „Raus“ oder Stop/Ziel wird auch zwischendurch nachgefüllt (höchstens alle 20 Minuten).
- KI (Haiku, keine Tools) nur aus unseren Daten; höchstens KI_PRO_TAG Aufrufe, darüber regelbasiert aus dem Screening.
"""
import json, os, time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
BERLIN = ZoneInfo("Europe/Berlin")
SLOTS = ((9, 15), (15, 45))
ANZAHL = 6            # reguläre Tipps
KI_PRO_TAG = 6        # KI-Aufrufe für Tipp-Updates (zählen zusätzlich zum Meldungs-Kontingent)
NACHFUELL_PAUSE = 20 * 60


def log(*a):
    print(*a, flush=True)


def _load(name, default=None):
    try:
        with open(os.path.join(OUT, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _id(datum, t):
    return f"{datum}-{t['ticker']}-{t['richtung'][0]}"


def _name(p):
    return {"simon": "Simon", "max": "Max"}.get(str(p).lower(), "Jemand")


def _perf(t, kurs):
    if not kurs or not t.get("call_kurs"):
        return 0.0
    return (kurs / t["call_kurs"] - 1) * 100 * (1 if t["richtung"] == "long" else -1)


def _kurse_ergaenzen(tipps, q):
    """Kurse für Tipp-Werte holen, die nicht in der Kursliste der App stehen (z. B. neue Ideen aus dem Markt-Scanner)."""
    fehlt = sorted({t["ticker"] for t in tipps} - set(q))
    if not fehlt:
        return
    try:
        df = yf.download(fehlt, period="5d", interval="1d", group_by="ticker", threads=True, progress=False, auto_adjust=False)
    except Exception as e:
        log(f"::warning::Tipp-Kurse: {str(e)[:120]}")
        return
    for t in fehlt:
        try:
            c = (df[t] if len(fehlt) > 1 else df)["Close"].dropna()
            last, prev = float(c.iloc[-1]), float(c.iloc[-2])
            q[t] = [round(last, 6), round((last / prev - 1) * 100, 4), c.index[-1].strftime("%Y-%m-%d"), round(prev, 6)]
        except Exception:
            continue


def _morgen(desk, alt):
    """Neue Tagesliste aus dem Morgen-Update; behaltene Tipps von gestern laufen weiter."""
    datum = desk["datum"]
    alt_liste = (alt or {}).get("liste", [])
    alt_by = {(t["ticker"], t["richtung"]): t for t in alt_liste}
    behalten = [t for t in alt_liste if t.get("behalten")]
    aussortiert = {r["ticker"] for r in (alt or {}).get("raus", []) if "aussortiert" in r.get("grund", "")} | set((alt or {}).get("aussortiert", []))
    liste = []
    for geheim, quelle in ((False, desk.get("tipps") or []), (True, desk.get("geheimtipps") or [])):
        for t in quelle:
            vorher = alt_by.get((t["ticker"], t["richtung"]))
            if any(b["ticker"] == t["ticker"] for b in behalten) or t["ticker"] in aussortiert:
                continue  # behaltene Version (mit ursprünglichem Einstieg) hat Vorrang
            liste.append(dict(t, id=_id(datum, t), geheim=geheim, call_kurs=t["kurs"], seit=(vorher or {}).get("seit") or datum,
                              z=None, quelle="morgen", votes={}))
    for b in behalten:
        liste.append(dict(b, behalten=True))
    return {"datum": datum, "liste": liste, "raus": []}


def _scanner_kandidaten(live, verboten):
    out = []
    for reg, s in (live.get("scan") or {}).items():
        for r in (s.get("hoch") or [])[:6] + (s.get("tief") or [])[:6]:
            if r["s"] in verboten or (r.get("m") or 0) < 2:
                continue
            out.append({"ticker": r["s"], "name": r["n"], "region": "US" if reg == "us" else "EU", "heute_pct": r["p"],
                        "boersenwert_mrd": r.get("m"), "schlagzeile": (r.get("h") or {}).get("t")})
    return out[:14]


def _neue_ideen(n, live, tl, verboten, state):
    """n neue Tipps: KI aus Markt-Scanner + Screening, sonst regelbasiert aus dem Screening."""
    import gen_desk
    picks = [p for p in ((_load("picks.json", {}) or {}).get("rows") or []) if p["ticker"] not in verboten]
    scan = _scanner_kandidaten(live, verboten)
    desk = _load("desk.json", {}) or {}
    board = [{k: b.get(k) for k in ("name", "ticker", "tag_pct")} for b in desk.get("board") or []]
    neu = []
    if (os.getenv("CLAUDE_CODE_OAUTH_TOKEN") or os.getenv("COCKPIT_KI_LOKAL")) and state.get("tipp_ki", 0) < KI_PRO_TAG:
        state["tipp_ki"] = state.get("tipp_ki", 0) + 1
        import ki
        quellen = [{"name": s["schlagzeile"][:60], "url": "", "datum": ""} for s in scan if s.get("schlagzeile")]
        jetzt = datetime.now(BERLIN)
        prompt = f"""Es ist {jetzt:%d.%m.%Y, %H:%M} Uhr (Berlin). Du bist der Trading-Desk von Simon und Max (Long und Short, auch mit Hebel).
Gib {n} NEUE Trade-Ideen für jetzt. Nutze NUR die Daten unten, erfinde keine Nachrichten oder Zahlen. Auf Deutsch, knackig.
Bevorzuge, was sich HEUTE bewegt (Markt-Scanner, ganzer Markt), mische Long und Short. Keine dieser Ticker: {', '.join(sorted(verboten))}.
- Aktuelle Tipps (nicht wiederholen): {json.dumps([(t['ticker'], t['richtung']) for t in tl['liste']], ensure_ascii=False)}
- Markt-Scanner heute (größte Bewegungen, ganzer Markt): {json.dumps(scan, ensure_ascii=False)}
- Screening (Score 0–10, Trend und Bewertung): {json.dumps([{k: p.get(k) for k in ('ticker', 'seite', 'score', 'these', 'perf_1m')} for p in picks[:12]], ensure_ascii=False)}
- Weltbörsen: {json.dumps(board, ensure_ascii=False)}
Antworte NUR mit JSON: {{"tipps": [{{"ticker": "Yahoo-Ticker exakt wie oben", "name": "...", "region": "US|EU", "richtung": "long|short",
 "titel": "max. 50 Zeichen, catchy", "idee": "2 Sätze: das Setup", "katalysator": "1 Satz", "risiko": "1 Satz", "horizont": "Intraday|Swing (Tage)|Position (Wochen)",
 "conviction": 1-5, "quellen": ["K"]}}]}}
Kurse, Stops und Ziele rechnen wir selbst – nenne keine Kursniveaus. Höchstens {120} Wörter pro Idee."""
        try:
            erlaubt = {s["ticker"] for s in scan} | {p["ticker"] for p in picks}
            for t in (ki.ask(prompt, timeout=240).get("tipps") or [])[: n + 2]:
                sym = str(t.get("ticker", "")).upper()
                if sym in erlaubt and sym not in verboten and not any(x["ticker"] == sym for x in neu):
                    e = gen_desk.enrich(t, quellen)
                    if e:
                        neu.append(e)
                if len(neu) >= n:
                    break
        except Exception as e:
            log(f"::warning::Tipp-Update KI: {str(e)[:160]}")
    namen = {e["ticker"]: e.get("name") for e in ((_load("info.json", {}) or {}).get("entities") or [])}
    for p in sorted(picks, key=lambda p: -(p.get("score") or 0)):
        if len(neu) >= n or (p.get("score") or 0) < 5:
            break
        if any(x["ticker"] == p["ticker"] for x in neu):
            continue
        nm = namen.get(p["ticker"]) or p["ticker"]
        e = gen_desk.enrich({"ticker": p["ticker"], "name": nm, "region": "US", "richtung": p["seite"],
                             "titel": f"{nm[:28]}: {'Trend intakt' if p['seite'] == 'long' else 'Schwäche hält an'} ({p['score']}/10)", "idee": p.get("these"),
                             "conviction": max(1, min(5, round((p.get("score") or 5) / 2))), "horizont": "Swing (Tage)", "quellen": ["K"]})
        if e:
            neu.append(e)
    return neu


def _sortieren(liste):
    liste.sort(key=lambda t: (t.get("geheim", False), not t.get("super"), not t.get("behalten"), -(t.get("conviction") or 3), t.get("z") or ""))


PERSONEN = ("simon", "max")
WORT = {"keep": "♥ geliked", "super": "⭐ super-geliked"}


def _verlauf(tl, heute):
    """Schlusskurse der letzten 12 Monate je Tipp (für Chart mit Hilfslinien und Szenario-Rechnung in der App), einmal am Tag."""
    import yfinance as yf
    tks = {t["ticker"] for t in tl.get("liste", [])}
    V = {k: v for k, v in (tl.get("verlauf") or {}).items() if k in tks}
    fehlt = sorted(s for s in tks if (V.get(s) or {}).get("d") != heute)
    if fehlt:
        df = yf.download(fehlt, period="1y", interval="1d", group_by="ticker", progress=False, auto_adjust=False, threads=True)
        for s in fehlt:
            try:
                c = (df[s]["Close"] if s in df.columns.get_level_values(0) else df["Close"]).dropna()
                V[s] = {"d": heute, "d0": c.index[0].strftime("%Y-%m-%d"), "c": [round(float(x), 4) for x in c.tolist()][-260:]}
            except Exception:
                V[s] = {"d": heute, "c": []}
    tl["verlauf"] = V


def zyklus(jetzt, live, state, alt_live, push_senden=None):
    jetzt = jetzt.astimezone(BERLIN)
    heute = jetzt.strftime("%Y-%m-%d")
    desk = _load("desk.json", {}) or {}
    tl = (alt_live or {}).get("tipps")
    if desk.get("datum") and (not tl or tl.get("datum", "") < desk["datum"]):
        tl = _morgen(desk, tl)
        state["tipp_slots"] = []
        log(f"Tipps: Morgenliste übernommen ({len(tl['liste'])})")
    if not tl:
        return
    if state.get("tipp_tag") != heute:
        state.update(tipp_tag=heute, tipp_ki=0)
        state["tipp_slots"] = (state.get("tipp_slots") or []) if tl["datum"] == heute else []
    liste, raus = tl["liste"], tl.setdefault("raus", [])
    by_id = {t["id"]: t for t in liste}
    geaendert = False

    # 1) Bewertungen aus der App (für beide sichtbar; Likes und Super-Likes bekommt der andere als Push)
    akt = tl.setdefault("aktivitaet", [])
    likes = {}
    for v in state.pop("_votes", []):
        t = by_id.get(v["id"])
        if not t:
            continue
        p = v["p"] or "?"
        if v["a"] == "undo":  # Bewertung zurücknehmen (Like/Super-Like)
            t.setdefault("votes", {}).pop(p, None)
            if not any(a in ("keep", "super") for a in t["votes"].values()):
                t.pop("behalten", None); t.pop("super", None)
            akt[:] = [x for x in akt if not (x.get("id") == t["id"] and x.get("p") == p)]
            for k in list(likes):
                likes[k] = [x for x in likes[k] if not x.endswith(t["ticker"].split(".")[0].replace("-USD", "").replace("=F", "").replace("^", ""))] if k == p else likes[k]
            geaendert = True
            continue
        if t.setdefault("votes", {}).get(p) == v["a"]:
            continue  # doppelt gesendet – nichts tun
        t["votes"][p] = v["a"]
        akt.append({"p": v["p"], "a": v["a"], "ticker": t["ticker"], "titel": t["titel"], "id": t["id"], "z": jetzt.isoformat(timespec="minutes")})
        if v["a"] in WORT and v["p"] in PERSONEN:
            likes.setdefault(v["p"], []).append(f"{WORT[v['a']]}: {t['ticker'].split('.')[0].replace('-USD', '').replace('=F', '').replace('^', '')}")
        if v["a"] == "drop":
            liste.remove(t); by_id.pop(t["id"])
            tl["aussortiert"] = sorted(set(tl.get("aussortiert", [])) | {t["ticker"]})
            raus.append({"ticker": t["ticker"], "name": t["name"], "richtung": t["richtung"], "titel": t["titel"], "grund": f"von {_name(v['p'])} aussortiert",
                         "perf": round(_perf(t, t.get("kurs")), 2), "z": jetzt.isoformat(timespec="minutes")})
            log(f"Tipps: {t['ticker']} aussortiert ({v['p']})")
        else:
            t["behalten"] = True
            if v["a"] == "super":
                t["super"] = True
        geaendert = True
    tl["aktivitaet"] = akt[-40:]
    for p, was in likes.items():
        if push_senden:
            andere = {x for x in PERSONEN if x != p}
            push_senden({"title": f"{_name(p)} hat Tipps bewertet", "body": " · ".join(was)[:230], "url": "#ideen"}, andere)

    # 2) Kurse, Ziel/Stop
    q = live.setdefault("q", {})
    _kurse_ergaenzen(liste, q)
    for t in list(liste):
        x = q.get(t["ticker"])
        if not x:
            continue
        t["kurs"], t["tag_pct"], t["kurs_datum"] = x[0], x[1], x[2]
        lg = t["richtung"] == "long"
        hit = ("Stop erreicht" if (x[0] <= t["stop"] if lg else x[0] >= t["stop"]) else
               "Ziel erreicht ✓" if (x[0] >= t["ziel"] if lg else x[0] <= t["ziel"]) else None)
        if hit:
            liste.remove(t)
            raus.append({"ticker": t["ticker"], "name": t["name"], "richtung": t["richtung"], "titel": t["titel"], "grund": hit,
                         "perf": round(_perf(t, x[0]), 2), "z": jetzt.isoformat(timespec="minutes")})
            log(f"Tipps: {t['ticker']} {hit}")
            geaendert = True

    # 3) Update-Zeiten und Nachfüllen (werktags 8–22 Uhr)
    werktag, t_min = jetzt.weekday() < 5, jetzt.hour * 60 + jetzt.minute
    slot = next((f"{h:02d}:{m:02d}" for h, m in SLOTS if t_min >= h * 60 + m and f"{h:02d}:{m:02d}" not in state.get("tipp_slots", [])
                 and t_min < h * 60 + m + 120), None)
    regulaer = [t for t in liste if not t.get("geheim")]
    fehlt = max(0, ANZAHL - len(regulaer))
    neue = []
    if werktag and 8 * 60 <= t_min < 22 * 60 and tl["datum"] == heute and (slot or (fehlt and time.time() - state.get("tipp_fuell_z", 0) >= NACHFUELL_PAUSE)):
        weg = []
        if slot:
            state.setdefault("tipp_slots", []).append(slot)
            alt = [t for t in regulaer if not t.get("behalten") and (t.get("z") or "")[:10] != heute]
            if alt:  # mindestens ein Austausch pro Update: der schwächste nicht behaltene Tipp (Tipps aus den Updates von heute bleiben)
                w = min(alt, key=lambda t: (t.get("conviction") or 3) + _perf(t, t.get("kurs")) / 2)
                weg.append(w)
        n = fehlt + len(weg)
        if n:
            state["tipp_fuell_z"] = time.time()
            verboten = {t["ticker"] for t in liste} | {r["ticker"] for r in raus} | set(tl.get("aussortiert", []))
            ideen = _neue_ideen(n, live, tl, verboten, state)
            for w in weg[: max(0, len(ideen) - fehlt)]:
                liste.remove(w)
                raus.append({"ticker": w["ticker"], "name": w["name"], "richtung": w["richtung"], "titel": w["titel"], "grund": f"beim Update {slot} ausgetauscht",
                             "perf": round(_perf(w, w.get("kurs")), 2), "z": jetzt.isoformat(timespec="minutes")})
            for e in ideen:
                t = dict(e, id=_id(heute, e) + jetzt.strftime("%H%M"), geheim=False, call_kurs=e["kurs"], kurs_datum_call=e.get("kurs_datum"),
                         seit=heute, z=jetzt.isoformat(timespec="minutes"), quelle="update", votes={})
                liste.append(t)
                neue.append(t)
            if neue:
                log(f"Tipps: neu {', '.join(t['ticker'] for t in neue)}" + (f" (Update {slot})" if slot else ""))
                geaendert = True

    # Geheimtipps: fehlende regelbasiert aus den kleinen Werten nachfüllen (ohne KI)
    geheim = [t for t in liste if t.get("geheim")]
    if len(geheim) < 2 and tl["datum"] == heute:
        try:
            import gen_desk
            verboten = {t["ticker"] for t in liste} | {r["ticker"] for r in raus} | set(tl.get("aussortiert", []))
            ud = [e for e in ((_load("info.json", {}) or {}).get("entities") or []) if e.get("gruppe") == "underdog" and e["ticker"] not in verboten and e.get("kurs")]
            for e in gen_desk.geheim_regel(ud)[: 2 - len(geheim)]:
                t = dict(e, id=_id(heute, e) + jetzt.strftime("%H%M"), geheim=True, call_kurs=e["kurs"], seit=heute,
                         z=jetzt.isoformat(timespec="minutes"), quelle="update", votes={})
                liste.append(t)
                log(f"Tipps: Geheimtipp neu {t['ticker']}")
        except Exception as e:
            log(f"::warning::Geheimtipp nachfüllen: {str(e)[:120]}")

    _sortieren(liste)
    tl["raus"] = raus[-15:]
    tl["stand"] = jetzt.isoformat(timespec="minutes")
    nxt = next((f"{h:02d}:{m:02d}" for h, m in SLOTS if t_min < h * 60 + m), None) if werktag else None
    tl["naechstes"] = nxt
    tl["slots"] = [f"{h:02d}:{m:02d}" for h, m in SLOTS]
    try:
        _verlauf(tl, heute)
    except Exception as e:
        log(f"::warning::Tipp-Verlauf: {str(e)[:120]}")
    live["tipps"] = tl
    if neue and push_senden:
        txt = " · ".join(f"{'▲' if t['richtung'] == 'long' else '▼'} {t['titel']}" for t in neue)
        push_senden({"title": f"🔄 Neue Tipps{' – Update ' + slot if slot else ''}", "body": txt[:230], "url": "#ideen"})
