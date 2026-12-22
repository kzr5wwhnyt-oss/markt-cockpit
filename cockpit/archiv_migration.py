"""Einmalige Übernahme der bisherigen Tipps ins Tipp-Archiv.

Aufruf:  python cockpit/archiv_migration.py ZIELORDNER [live.json]
Quellen: cockpit/out/desk_history.json (134 Morgen-Tipps seit 03.12.2026, nur Kernzahlen)
         Git-Verlauf von cockpit/out/desk.json (vollständige Morgen-Tipps mit Analyse, Zeitpunkt = Commit-Zeit)
         optional live.json (heutige Liste inkl. Zwischen-Updates und entfernte Tipps)
Nichts wird erfunden: fehlende Felder stehen in „fehlt“, Uhrzeiten nur aus Git-Commits.
Schreibt ZIELORDNER/tipps.jsonl, ZIELORDNER/sicherung/* und ZIELORDNER/RUECKWEG.md. Verändert keine bestehende Datei.
"""
import json, os, shutil, subprocess, sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import archiv  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESK = "cockpit/out/desk.json"


def git(*a):
    return subprocess.run(["git", *a], cwd=REPO, capture_output=True, text=True, check=True).stdout


def _id(datum, t):
    return f"{datum}-{t['ticker']}-{t['richtung'][0]}"


def main(ziel, live_pfad=None):
    os.makedirs(os.path.join(ziel, "sicherung"), exist_ok=True)
    if os.path.exists(os.path.join(ziel, "tipps.jsonl")):
        sys.exit("tipps.jsonl existiert schon – Übernahme läuft nur einmal")
    jetzt = datetime.now(timezone.utc).astimezone().isoformat(timespec="minutes")
    hist = json.load(open(os.path.join(REPO, "cockpit/out/desk_history.json"), encoding="utf-8"))
    shutil.copy(os.path.join(REPO, "cockpit/out/desk_history.json"), os.path.join(ziel, "sicherung/desk_history.json"))

    # letzter Stand von desk.json je Tagesdatum aus dem Git-Verlauf
    staende = {}
    for zeile in git("log", "--format=%H %aI", "--", DESK).split("\n"):
        if not zeile.strip():
            continue
        sha, zeit = zeile.split()
        try:
            d = json.loads(git("show", f"{sha}:{DESK}"))
        except Exception:
            continue
        if d.get("datum") and d["datum"] not in staende:  # git log ist neueste zuerst → erster Treffer = letzter Stand des Tages
            staende[d["datum"]] = (sha[:7], zeit, d)
    with open(os.path.join(ziel, "sicherung/desk_staende.json"), "w", encoding="utf-8") as f:
        json.dump({k: {"commit": v[0], "zeit": v[1], "desk": v[2]} for k, v in staende.items()}, f, ensure_ascii=False)

    eintraege, gesehen, letzter_tag = [], set(), {}
    for datum in sorted(set(h["datum"] for h in hist) | set(staende)):
        st = staende.get(datum)
        voll = {}
        if st:
            for geheim, quelle in ((False, st[2].get("tipps") or []), (True, st[2].get("geheimtipps") or [])):
                for t in quelle:
                    voll[(t["ticker"], t["richtung"])] = dict(t, geheim=geheim)
        kurz = {(h["ticker"], h["richtung"]): h for h in hist if h["datum"] == datum}
        for key in list(voll) + [k for k in kurz if k not in voll]:
            t = voll.get(key) or dict(kurz[key])
            tid = _id(datum, t)
            letzter_tag[tid] = datum
            if tid in gesehen:
                continue
            gesehen.add(tid)
            cut = archiv._schnitt(dict(t, seit=datum))
            e = {"art": "neu", "id": tid, "v": 1, "quelle": "migration", "tipp": cut}
            if key in voll:
                e.update(zeit=st[1], herkunft=f"Git-Verlauf desk.json, Commit {st[0]}")
            else:
                e.update(zeit=datum, herkunft="desk_history.json (ohne Uhrzeit)")
            # „fehlt“ nur, wenn die Quelle weniger enthält als ein vollständiger Tipp (leere Felder wie warum_geheim zählen nicht)
            fehlt = [] if key in voll else [k for k in archiv.FELDER if k not in cut and k != "warum_geheim"] + ["uhrzeit"]
            if fehlt:
                e["fehlt"] = fehlt
            eintraege.append(e)

    live = json.load(open(live_pfad, encoding="utf-8")) if live_pfad else {}
    tl = live.get("tipps") or {}
    if live_pfad:
        shutil.copy(live_pfad, os.path.join(ziel, "sicherung/live.json"))
    noch_offen = {t.get("id") for t in tl.get("liste", [])}
    heute_raus = {(r.get("ticker"), r.get("richtung")) for r in tl.get("raus", [])}
    for tid in sorted(gesehen - noch_offen):
        if letzter_tag[tid] == tl.get("datum") and (tid.split("-")[3], {"l": "long", "s": "short"}[tid[-1]]) in heute_raus:
            continue  # heute beim Update entfernt: echter Grund kommt aus live.json
        eintraege.append({"zeit": jetzt, "art": "raus", "id": tid, "v": 2, "quelle": "migration", "herkunft": "Übernahme",
                          "raus": {"grund": f"Ende nicht überliefert – zuletzt in der Morgenliste am {'.'.join(reversed(letzter_tag[tid].split('-')))}"}})

    kette = []
    archiv.anhaengen(kette, eintraege)
    archiv.anhaengen(kette, archiv.ereignisse(kette, tl, jetzt))  # heutige Zwischen-Updates und entfernte Tipps
    archiv.schreiben(os.path.join(ziel, "tipps.jsonl"), [], kette)
    mk = []
    archiv.anhaengen(mk, archiv.meldung_eintraege(mk, live.get("meldungen")))
    archiv.schreiben(os.path.join(ziel, "meldungen.jsonl"), [], mk)
    ok, _ = archiv.pruefen(archiv.laden(os.path.join(ziel, "tipps.jsonl")))
    with open(os.path.join(ziel, "RUECKWEG.md"), "w", encoding="utf-8") as f:
        f.write(f"""# Tipp-Archiv – Übernahme vom {jetzt}

Sicherung (vor der Übernahme kopiert, unverändert):
- sicherung/desk_history.json – bisherige 7-Tage-Bilanz-Grundlage (wird weiter vom Morgen-Build benutzt, nicht verändert)
- sicherung/desk_staende.json – letzter Stand von desk.json je Tag aus dem Git-Verlauf
- sicherung/live.json – live.json zum Zeitpunkt der Übernahme

Rückweg: Die Übernahme ändert keine bestehende Datei. Zum Zurücknehmen genügt es, den Branch „archiv“ zu löschen
(git push origin --delete archiv) und im Live-Dienst ARCHIV_AKTIV auf 0 zu setzen. Die App zeigt dann „Archiv nicht verfügbar“.

Ergebnis: {len(kette)} Einträge, Prüfsummen-Kette {'in Ordnung' if ok else 'FEHLERHAFT'}.
""")
    print(f"{len(kette)} Einträge ({sum(e['art'] == 'neu' for e in kette)} Tipps), Kette ok={ok}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
