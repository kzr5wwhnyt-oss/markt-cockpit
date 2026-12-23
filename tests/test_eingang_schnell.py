"""Spielgeld-Orders sofort: eingang_schnell liest den Eingang wie der Durchgang. Sendet nichts, liest kein echtes ntfy."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cockpit"))
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
import base64
import meldungen as M
fehler = 0
def ok(b, t):
    global fehler
    print(("OK   " if b else "FEHL ") + t); fehler += 0 if b else 1
k = ec.generate_private_key(ec.SECP256R1())
raw = base64.urlsafe_b64encode(k.private_numbers().private_value.to_bytes(32, "big")).decode().rstrip("=")
os.environ["VAPID_PRIVATE"] = raw
abrufe = []
def holen(url):
    abrufe.append(url)
    return json.dumps({"event": "message", "id": "neu1", "time": 5, "message": "x"})
M.holen = holen
M.Push.entschluesseln = lambda self, msg: {"g": "geraet1", "p": "max", "o": {"s": "NVDA", "art": "kauf", "eur": 100, "id": "o1"}}
gesendet = []; M.Push.senden = lambda self, sub, p: gesendet.append(p) or True
st = {}
ok(M.eingang_schnell(st) is False and not abrufe, "vor dem ersten Durchgang: nichts tun")
st = {"_subs": {}, "ntfy_seit": "alt9"}
ok(M.eingang_schnell(st) is True and st["_orders"][0]["p"] == "max" and st["_orders"][0]["id"] == "o1", "Order aus dem Eingang übernommen (Person vom verschlüsselten Absender)")
ok("since=alt9" in abrufe[-1] and st["ntfy_seit"] == "neu1", "liest nur Neues seit der letzten Nachricht")
ok(isinstance(st.get("subs"), str) and not gesendet, "Anmeldungen weiter verschlüsselt gespeichert, nichts gesendet")
os.environ["VAPID_PRIVATE"] = ""
ok(M.eingang_schnell({"_subs": {}}) is False, "ohne Schlüssel: nichts")
print(f"\n{fehler} Fehler")
