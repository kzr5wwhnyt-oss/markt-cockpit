"""Private Listen: Lesefehler dürfen Push nicht stören und nie die Liste des anderen überschreiben. Sendet nichts."""
import base64, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "cockpit"))
from cryptography.hazmat.primitives.asymmetric import ec
import meldungen as M
fehler = 0
def ok(b, t):
    global fehler; print(("OK   " if b else "FEHLT") + " " + t); fehler += 0 if b else 1
k = ec.generate_private_key(ec.SECP256R1()); raw = base64.urlsafe_b64encode(k.private_numbers().private_value.to_bytes(32, "big")).decode().rstrip("=")
push = M.Push(raw)
M.holen = lambda url: "\n".join(json.dumps({"event": "message", "id": f"m{i}", "time": 1, "message": "x"}) for i in range(1))
M.Push.entschluesseln = lambda self, msg: {"g": "geraet1", "p": "simon", "pv": {"al": [{"id": "a1", "s": "NVDA", "typ": "ueber", "w": 200}], "k": ["NVDA"]}}
# 1) Liste lesbar geladen → Simons Eintrag wird geschrieben, Max bleibt erhalten
st = {"_privat": {"max": {"al": [{"id": "m1"}], "k": ["AAPL"]}}}; st["privat"] = push.sichern(st["_privat"])
M.anmeldungen_lesen(push, st)
ok(st["_privat"]["max"]["k"] == ["AAPL"] and st["_privat"]["simon"]["k"] == ["NVDA"], "normal: Simon neu, Max unverändert")
ok(push.laden(st["privat"])["max"]["k"] == ["AAPL"], "verschlüsselt gespeichert, Max erhalten")
# 2) gespeicherte Liste vorhanden, aber nicht geladen (Lesefehler) → nichts überschreiben
alt = push.sichern({"max": {"al": [], "k": ["AAPL"]}}); st2 = {"privat": alt}
M.anmeldungen_lesen(push, st2)
ok(st2["privat"] == alt and "_privat" not in st2, "Lesefehler: gespeicherte Liste bleibt unangetastet")
# 3) zyklus-Einrichtung mit kaputter Liste: Push bleibt an
st3 = {"privat": "kaputt", "subs": push.sichern({})}
os.environ["VAPID_PRIVATE"] = raw
gesendet = []; M.Push.senden = lambda self, sub, p: gesendet.append(p) or True
try:
    p = None
    if st3.get("subs"): st3["_subs"] = push.laden(st3["subs"])
    import io, contextlib
    src = open(M.__file__).read(); i = src.index('            if state.get("privat") and "_privat" not in state:'); j = src.index("            anmeldungen_lesen(push, state)")
    block = "\n".join(l[12:] for l in src[i:j].splitlines())
    exec(block, {"state": st3, "push": push, "log": lambda m: None})
    ok("_privat" not in st3, "kaputte Liste: Fehler abgefangen, Push-Einrichtung läuft weiter")
except Exception as e:
    ok(False, "kaputte Liste wirft weiter: " + str(e)[:80])
ok(not gesendet, "nichts gesendet")
print(f"{fehler} Fehler")
