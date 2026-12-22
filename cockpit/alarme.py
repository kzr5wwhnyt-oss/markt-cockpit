"""Eigene Alarme (Master-Prompt 3.5) – nutzt die bestehende Push-Anmeldung, Push nur an die Person, der der Alarm gehört.

Die App schickt ihre Alarm-Liste verschlüsselt (wie die Push-Anmeldung) an den Live-Dienst; gespeichert wird sie nur
Fernet-verschlüsselt in state.json („privat“). Öffentlich wird nur die zufällige ID ausgelöster Alarme (live.json → alarme_aus).
Arten: über (Kurs ≥ Wert), unter (Kurs ≤ Wert), tag (Tagesveränderung ≥ Wert % in beide Richtungen).
Einmal-Alarme: ausgelöst = erledigt. Nachts (23–7 Uhr) wird nicht ausgelöst, sondern morgens erneut geprüft.
"""
import re
from datetime import datetime, timedelta

ID = re.compile(r"^[A-Za-z0-9_-]{6,24}$")


def privat_ticker(state):
    out = set()
    for d in (state.get("_privat") or {}).values():
        out |= {s for s in d.get("k", []) if isinstance(s, str)}
        out |= {a.get("s") for a in d.get("al", []) if isinstance(a, dict) and isinstance(a.get("s"), str)}
    return sorted(out)


def pruefen(jetzt, live, state, push_an):
    """push_an(payload, person) sendet an eine Person. Gibt die Zahl ausgelöster Alarme zurück."""
    q = live.get("q") or {}
    aus = state.setdefault("alarme_aus", {})
    for k in [k for k, z in aus.items() if z < (jetzt - timedelta(days=60)).isoformat()]:
        aus.pop(k)
    nachts = jetzt.hour >= 23 or jetzt.hour < 7
    n = 0
    for p, d in (state.get("_privat") or {}).items():
        for a in d.get("al", []):
            if not isinstance(a, dict) or not ID.match(str(a.get("id", ""))) or a["id"] in aus:
                continue
            r, typ = q.get(a.get("s")), a.get("typ")
            try:
                w = float(a.get("w"))
            except (TypeError, ValueError):
                continue
            if not r:
                continue
            treffer = (typ == "ueber" and r[0] >= w) or (typ == "unter" and r[0] <= w) or (typ == "tag" and abs(r[1]) >= w)
            if not treffer or nachts:
                continue
            aus[a["id"]] = jetzt.isoformat(timespec="minutes")
            name = str(a.get("n") or a["s"])[:40]
            was = {"ueber": f"über {w:g}", "unter": f"unter {w:g}", "tag": f"heute {r[1]:+.1f} %"}[typ].replace(".", ",")
            push_an({"title": f"Alarm: {name} {was}", "body": f"Kurs {r[0]:,.2f} ({r[1]:+.1f} % heute, Stand {r[2]})".replace(",", "X").replace(".", ",").replace("X", "."),
                     "url": "#alarm=" + a["id"]}, p)
            n += 1
    live["alarme_aus"] = sorted(aus)
    return n
