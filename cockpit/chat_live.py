"""Chat zwischen Simon und Max.

Die App verschlüsselt jede Nachricht Ende-zu-Ende (AES-GCM, Schlüssel aus dem Chat-Code, den nur Simon und Max kennen)
und schickt sie an ein ntfy-Thema. ntfy hält Nachrichten nur 12 Stunden – deshalb sammelt der Live-Dienst sie hier
unverändert (verschlüsselt, für uns unlesbar) in chat.json auf dem Zweig „live“ und meldet dem anderen per Push,
dass eine neue Nachricht da ist. Die Mitteilung enthält den Text nur verschlüsselt; erst das Handy
des Empfängers entschlüsselt ihn im Service Worker mit dem Schlüssel aus dem Chat-Code.
"""
import json, re

CHAT = "https://ntfy.sh/mc-chat-7ff0d61e72ef2498f7b599ed"
MAX_NACHRICHTEN = 500
B64 = re.compile(r"^[A-Za-z0-9_-]+$")
# Test-Reste vom 10.12.2026 14:06 (Profil-Test mit fremdem Code) – nie archivieren
SPERRE = {"Nrk021VRUwhb", "PMsr9at95K6e", "l4PLIAK5ng8W", "xe7G0KWqrkWt"}


def zyklus(chat, state, push_senden=None):
    import meldungen
    chat = chat if isinstance(chat, dict) else {}
    liste = [m for m in chat.setdefault("n", []) if m.get("i") not in SPERRE]
    bekannt = {m["i"] for m in liste}
    since = state.get("chat_seit") or "12h"
    try:
        roh = meldungen.holen(f"{CHAT}/json?poll=1&since={since}")
    except Exception as e:
        meldungen.log(f"::warning::Chat holen: {str(e)[:120]}")
        return chat
    neu, profil = {}, set()
    for zeile in roh.splitlines():
        try:
            ev = json.loads(zeile)
            if ev.get("event") != "message":
                continue
            state["chat_seit"] = ev["id"]
            d = json.loads(ev.get("message", ""))
            p, c, iv, k = str(d.get("p", ""))[:12], d.get("c", ""), d.get("iv", ""), str(d.get("k", ""))[:4]
        except Exception:
            continue
        if ev["id"] in bekannt or ev["id"] in SPERRE or not (isinstance(c, str) and B64.match(c) and len(c) <= 6000 and isinstance(iv, str) and B64.match(iv) and len(iv) <= 32):
            continue
        liste.append({"i": ev["id"], "t": ev.get("time"), "p": p, "c": c, "iv": iv})
        bekannt.add(ev["id"])
        if k == "pf":
            profil.add(p)
        else:
            neu.setdefault(p, []).append({"c": c, "iv": iv})
    chat["n"] = sorted(liste, key=lambda m: m.get("t") or 0)[-MAX_NACHRICHTEN:]
    for p, msgs in neu.items():
        if push_senden and p in ("simon", "max"):
            name = "Simon" if p == "simon" else "Max"
            andere = {"max"} if p == "simon" else {"simon"}
            # Bis zu 3 Nachrichten einzeln, mit verschlüsseltem Text – das Handy entschlüsselt ihn selbst (Chat-Code)
            for m in msgs[-3:]:
                pl = {"title": f"💬 {name}", "body": "Neue Nachricht im Kursfalke-Chat", "url": "#chat"}
                if len(m["c"]) <= 2800:
                    pl["chat"] = m
                push_senden(pl, andere, True)
            if len(msgs) > 3:
                push_senden({"title": f"💬 {name}", "body": f"… und {len(msgs) - 3} weitere Nachrichten", "url": "#chat"}, andere, True)
    for p in profil:
        if push_senden and p in ("simon", "max") and p not in neu:
            name = "Simon" if p == "simon" else "Max"
            push_senden({"title": f"✨ {name}", "body": f"{name} hat Profilbild oder Spruch geändert – schau's dir an.", "url": "#chat"}, {"max"} if p == "simon" else {"simon"}, False)
    return chat
