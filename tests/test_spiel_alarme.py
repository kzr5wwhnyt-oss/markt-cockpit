"""Tests Spielgeld-Duell und Alarme. Aufruf: python3 tests/test_spiel_alarme.py (lokal, sendet nichts)."""
import os, sys
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cockpit"))
import spiel, alarme

B = ZoneInfo("Europe/Berlin")
fehler = 0
def ok(bed, text):
    global fehler
    print(("OK   " if bed else "FEHL ") + text); fehler += 0 if bed else 1

di = datetime(2026, 12, 22, 16, 0, tzinfo=B)  # Dienstag, US-Börse offen
q = {"NVDA": [100.0, 1.0, "2026-12-22", 99.0], "EURUSD=X": [1.25, 0.1, "2026-12-22", 1.249], "SAP.DE": [200.0, -2.0, "2026-12-22", 204.0],
     "BTC-USD": [50000.0, 6.0, "2026-12-21", 47000.0]}
st = {"_orders": [{"p": "simon", "s": "NVDA", "art": "kauf", "eur": 1000, "id": "a1"}]}
live = {"q": dict(q)}
spiel.zyklus(di, live, st)
k = live["spiel"]["konten"]["simon"]
ok(len(k["pos"]) == 1 and abs(k["cash"] - (spiel.START - 1000 - 1)) < 0.01, f"Kauf für 1000 € + 1 € Gebühr (Kasse {k['cash']})")
ok(abs(k["pos"][0]["ek"] - 100 / 1.25 * 1.001) < 1e-6, "Einstand in EUR inkl. 0,1 % Spread, Kurs vom Live-Dienst")
ok(live["spiel"]["konten"]["max"]["wert"] == spiel.START, "Max unverändert beim Startgeld")
st["_orders"] = [{"p": "max", "s": "SAP.DE", "art": "kauf", "n": 5}]
abend = datetime(2026, 12, 22, 18, 0, tzinfo=B)
spiel.zyklus(abend, live, st)
ok(len(live["spiel"]["warte"]) == 1 and live["spiel"]["warte"][0]["grund"] == "Börse zu", "Xetra zu → Order wartet")
mi = datetime(2026, 12, 23, 9, 5, tzinfo=B)
live["q"]["SAP.DE"] = [190.0, -5.0, "2026-12-23", 200.0]
spiel.zyklus(mi, live, st)
km = live["spiel"]["konten"]["max"]
ok(not live["spiel"]["warte"] and km["pos"][0]["s"] == "SAP.DE" and abs(km["pos"][0]["ek"] - 190 * 1.001) < 1e-6, "nach Öffnung zum ersten Kurs ausgeführt")
st["_orders"] = [{"p": "max", "s": "NVDA", "art": "verkauf", "n": 3}]
live["q"]["NVDA"] = [100.0, 0, "2026-12-22", 100.0]
spiel.zyklus(di, live, st)
ok(live["spiel"]["log"][-1]["status"] == "keine passende Position", "Verkauf ohne Bestand wird abgelehnt")
st["_orders"] = [{"p": "simon", "s": "BTC-USD", "art": "kauf", "eur": 900000}]
spiel.zyklus(di, live, st)
ok(live["spiel"]["log"][-1]["status"] == "nicht genug Spielgeld", "kein Kredit")
st["_orders"] = [{"p": "simon", "s": "NVDA", "art": "verkauf", "n": 1000}]
live["q"]["NVDA"] = [110.0, 10, "2026-12-22", 100.0]
spiel.zyklus(di, live, st)
k = live["spiel"]["konten"]["simon"]
ok(not k["pos"] and k["geschlossen"] == 1 and k["treffer"] == 100, "Verkauf schließt Position, Gewinn gezählt")
st["_orders"] = [{"p": "simon", "s": "NVDA", "art": "short", "eur": 500}, {"p": "fremd", "s": "NVDA", "art": "kauf", "eur": 5}, {"p": "max", "s": "x; rm", "art": "kauf", "eur": 5}]
spiel.zyklus(di, live, st)
k = live["spiel"]["konten"]["simon"]
ok(k["pos"][0]["n"] < 0 and len(live["spiel"]["konten"]) == 2, "Short erlaubt; fremde Person und kaputter Ticker ignoriert")
alt = {"spiel": {"konten": {"simon": {"cash": 10000.0, "pos": {}, "start": "2026-12-23", "real": []},
                                "max": {"cash": 9500.0, "pos": {"NVDA": {"n": 4.0, "ek": 100.0}}, "start": "2026-12-23", "real": []}}, "warte": [], "log": [], "verlauf": {"simon": [["2026-12-23", 10000.0]]}}}
lv0 = {"q": dict(q)}; spiel.zyklus(di, lv0, alt)
ok(alt["spiel"]["konten"]["simon"]["cash"] == 500000 and lv0["spiel"]["konten"]["simon"]["rendite"] == 0, "unberührtes 10.000-€-Konto → 500.000 €, Rendite 0 %")
ok(alt["spiel"]["konten"]["max"]["cash"] == 9500.0, "Konto mit Positionen bleibt unangetastet")
ok(sorted(spiel.ticker(st)) == ["NVDA", "SAP.DE"], "Ticker-Liste für den Live-Dienst")

gesendet = []
st2 = {"_privat": {"simon": {"al": [{"id": "abc123", "s": "NVDA", "typ": "ueber", "w": 105, "n": "Nvidia"}, {"id": "def456", "s": "SAP.DE", "typ": "tag", "w": 3}], "k": ["TSLA"]},
                   "max": {"al": [{"id": "zzz999", "s": "NVDA", "typ": "unter", "w": 50}], "k": []}}}
lv = {"q": {"NVDA": [110.0, 10.0, "2026-12-22", 100], "SAP.DE": [190.0, -5.0, "2026-12-22", 200]}}
n = alarme.pruefen(di, lv, st2, lambda p, an: gesendet.append((an, p["title"])))
ok(n == 2 and all(a == "simon" for a, _ in gesendet), f"2 Alarme nur an Simon ({[t for _, t in gesendet]})")
ok(alarme.pruefen(di, lv, st2, lambda p, an: gesendet.append(an)) == 0, "ausgelöster Alarm kommt nicht doppelt")
ok(lv["alarme_aus"] == ["abc123", "def456"], "öffentlich nur zufällige IDs")
st3 = {"_privat": {"max": {"al": [{"id": "nacht1", "s": "NVDA", "typ": "ueber", "w": 1}]}}}
ok(alarme.pruefen(datetime(2026, 12, 22, 23, 30, tzinfo=B), lv, st3, lambda p, an: None) == 0 and "nacht1" not in st3["alarme_aus"], "nachts nicht ausgelöst, bleibt scharf")
ok(alarme.privat_ticker(st2) == ["NVDA", "SAP.DE", "TSLA"], "Kurswünsche für den Live-Dienst")
print(f"\n{fehler} Fehler"); sys.exit(1 if fehler else 0)
