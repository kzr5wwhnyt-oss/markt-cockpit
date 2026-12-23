"""Frühsignal ab +5 %: Auswahl, Tageslimit, eigenes KI- und Push-Kontingent. Sendet nichts und ruft keine KI auf (nur lesende Kursabfragen bei Yahoo)."""
import base64, os, sys, time
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cockpit"))
from cryptography.hazmat.primitives.asymmetric import ec
import meldungen as M
fehler = 0
def ok(b, t):
    global fehler
    print(("OK   " if b else "FEHL ") + t); fehler += 0 if b else 1
k = ec.generate_private_key(ec.SECP256R1())
raw = base64.urlsafe_b64encode(k.private_numbers().private_value.to_bytes(32, "big")).decode().rstrip("=")
os.environ["VAPID_PRIVATE"] = raw
for v in ("CLAUDE_CODE_OAUTH_TOKEN", "COCKPIT_KI_LOKAL"):
    os.environ.pop(v, None)
gesendet = []
M.Push.senden = lambda self, sub, p: gesendet.append(p) or True
M.holen = lambda url: ""                      # Eingang leer, kein Netz
M.entity_namen = lambda: {"NVDA": "Nvidia"}
M.schlagzeilen = lambda s, n=4, stunden=40, name=None: [{"t": f"{name or s} plant runs 24/7", "q": "Test", "u": "", "z": "2026-12-21T12:00+00:00"}]
M.serie = lambda s: {"anstieg_tage_in_folge": 2, "veraenderung_5_tage_prozent": 12.0}
M.boerse_offen = lambda region, jetzt: region == "us"
M.briefing_heute = lambda heute: None
ZEILEN = {"hoch": [], "tief": []}
M.scanner = lambda region, jetzt: {"datum": "2026-12-23", "stand": "", **ZEILEN}
B = ZoneInfo("Europe/Berlin")
jetzt = datetime(2026, 12, 23, 16, 0, tzinfo=B)
push = M.Push(raw)
def neuer_state():
    return {"subs": push.sichern({"g1": {"s": {"endpoint": "https://web.push.apple.com/x", "keys": {"p256dh": "x", "auth": "y"}}, "p": "simon", "z": 1}}),
            "deal_zeit": time.time()}
def zeile(s, p, m):
    return {"s": s, "n": s.title() + " Corp", "p": p, "k": 10.0, "w": "USD", "m": m}

st = neuer_state(); live = {}
ZEILEN["hoch"] = [zeile("ALM", 5.6, 2.7)]
M.zyklus(jetzt, live, st, {})
m = live["meldungen"][0]
ok(m["typ"] == "frueh" and m["titel"].startswith("Frühsignal: ") and m["s"] == "ALM", f"ALM +5,6 % → Frühsignal ({m['titel']})")
ok(m.get("serie", {}).get("anstieg_tage_in_folge") == 2, "Serie (Tage in Folge, 5 Tage) in der Meldung")
ok(len(gesendet) == 1 and gesendet[0]["title"].startswith("Frühsignal"), "Push gesendet (nur an den nachgebildeten Empfänger)")
M.zyklus(jetzt, live, st, {})
ok(len([x for x in live["meldungen"] if x["s"] == "ALM"]) == 1 and len(gesendet) == 1, "derselbe Wert nicht nochmal bei gleicher Bewegung")
ZEILEN["hoch"] = [zeile("ALM", 15.6, 2.7)]
M.zyklus(jetzt, live, st, {})
ok(any(x["s"] == "ALM" and x["typ"] == "bewegung" for x in live["meldungen"]), "später +15,6 % → normale Kurssprung-Meldung wie bisher")

st = neuer_state(); live = {}; gesendet.clear()
ZEILEN["hoch"] = [zeile("KLEIN", 8.0, 0.4), zeile("RUNTER", -7.0, 3.0)]
M.zyklus(jetzt, live, st, {})
ok(not live.get("meldungen"), "unter 1 Mrd. Börsenwert oder fallend → kein Frühsignal")

st = neuer_state(); live = {}; gesendet.clear()
ZEILEN["hoch"] = [zeile("BIG", 8.0, 150.0)]
M.zyklus(jetzt, live, st, {})
ok(live["meldungen"][0]["typ"] == "bewegung", "große Aktie +8 % → wie bisher normale Meldung (Schwelle 7 %)")

st = neuer_state(); live = {}; gesendet.clear()
for i in range(9):
    ZEILEN["hoch"] = [zeile(f"W{i}X", 5.5, 2.0)]
    M.zyklus(jetzt, live, st, {})
ok(st["frueh_n"] == M.FRUEH_PRO_TAG and len(live["meldungen"]) == M.FRUEH_PRO_TAG, f"höchstens {M.FRUEH_PRO_TAG} Frühsignale am Tag")

st = neuer_state(); live = {}; gesendet.clear()
st.update(datum="2026-12-23", ki=20, pushes=M.MAX_PUSH_PRO_TAG, gemeldet={}, deals=[], briefing=True, frueh_n=0, ki_frueh=0, pushes_frueh=0)
ZEILEN["hoch"] = [zeile("SPAT", 6.0, 2.0)]
M.zyklus(jetzt, live, st, {})
ok(len(gesendet) == 1 and st["pushes_frueh"] == 1, "Push-Tageslimit erreicht → Frühsignal kommt trotzdem (eigenes Kontingent)")

ZEILEN["hoch"] = []
st = neuer_state(); live = {}; gesendet.clear()
M.zyklus(jetzt, live, st, {"NVDA": [100.0, 5.3, "2026-12-23", 95.0]})
ok(any(x["s"] == "NVDA" and x["typ"] == "frueh" for x in live.get("meldungen", [])), "eigener Wert (Nvidia) +5,3 % → Frühsignal")
st = neuer_state(); live = {}
M.zyklus(jetzt, live, st, {"NVDA": [100.0, -5.3, "2026-12-23", 105.0]})
ok(not live.get("meldungen"), "eigener Wert −5,3 % → wie bisher nichts (erst ab −6 %)")
print(f"\n{fehler} Fehler")
