"""Tests für das Tipp-Archiv. Aufruf: python3 tests/test_archiv.py  (nur lokal, sendet nichts, schreibt nur in einen Temp-Ordner)."""
import copy, json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cockpit"))
import archiv

T = {"id": "2026-12-22-AAA-l", "ticker": "AAA", "richtung": "long", "titel": "A", "idee": "x", "kurs": 10.0, "call_kurs": 10.0,
     "stop": 9.0, "ziel": 12.0, "quelle": "morgen", "seit": "2026-12-22", "z": None}
TL = {"datum": "2026-12-22", "liste": [T], "raus": []}
fehler = 0
def ok(bed, text):
    global fehler
    print(("OK   " if bed else "FEHL ") + text); fehler += 0 if bed else 1

k = []
archiv.anhaengen(k, archiv.ereignisse(k, TL, "2026-12-22T06:00+01:00"))
ok(len(k) == 1 and k[0]["art"] == "neu" and k[0]["v"] == 1, "neuer Tipp wird Version 1")
ok(archiv.ereignisse(k, TL, "x") == [], "gleiche Liste erzeugt keinen doppelten Eintrag")
tl2 = copy.deepcopy(TL); tl2["liste"][0]["kurs"] = 10.7; tl2["liste"][0]["votes"] = {"simon": 1}
ok(archiv.ereignisse(k, tl2, "x") == [], "Kursbewegung und Likes sind kein Update")
tl3 = copy.deepcopy(TL); tl3["liste"][0]["stop"] = 9.5
archiv.anhaengen(k, archiv.ereignisse(k, tl3, "2026-12-22T09:15+01:00"))
ok(k[-1]["art"] == "update" and k[-1]["v"] == 2 and k[-1]["geaendert"] == ["stop"], "geänderter Stop wird Version 2")
ok(k[0]["tipp"]["stop"] == 9.0, "Original-Empfehlung bleibt unverändert")
tl4 = copy.deepcopy(tl3); tl4["liste"] = [dict(T, id="2026-12-22-BBB-s", ticker="BBB", richtung="short")]
tl4["raus"] = [{"ticker": "AAA", "richtung": "long", "grund": "beim Update 15:45 ausgetauscht", "perf": 1.2, "z": "2026-12-22T15:46+01:00"}]
archiv.anhaengen(k, archiv.ereignisse(k, tl4, "2026-12-22T15:46+01:00"))
ok([e["art"] for e in k[-2:]] == ["neu", "raus"] and k[-1]["raus"]["perf"] == 1.2, "Austausch: neuer Tipp + raus mit Grund (ohne ID über Ticker zugeordnet)")
ok(archiv.ereignisse(k, tl3, "x") == [], "geschlossener Tipp wird nicht wieder geöffnet")
tl5 = {"datum": "2026-12-23", "liste": [dict(T, id="2026-12-23-CCC-l", ticker="CCC", seit="2026-12-23")], "raus": []}
e5 = archiv.ereignisse(k, tl5, "2026-12-23T05:00+01:00")
ok(any(e["art"] == "raus" and e["id"] == "2026-12-22-BBB-s" and "Tagesliste" in e["raus"]["grund"] for e in e5), "nicht mehr gelisteter Tipp wird am Folgetag geschlossen")
ok(archiv.ereignisse(k, {"datum": "2026-12-23", "liste": [], "raus": []}, "x") == [], "leere Liste (Neustart) schließt nichts")

d = tempfile.mkdtemp(); p = os.path.join(d, "tipps.jsonl")
archiv.schreiben(p, [], k[:3]); archiv.schreiben(p, [], k[3:])
ok(archiv.pruefen(archiv.laden(p)) == (True, None), "Kette aus Datei ist gültig (zweimal angehängt)")
z = open(p).read().split("\n"); e = json.loads(z[1]); e["tipp"]["stop"] = 8.0; z[1] = json.dumps(e, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
open(p, "w").write("\n".join(z))
ok(archiv.pruefen(archiv.laden(p)) == (False, 2), "nachträglich geänderter Eintrag 2 wird erkannt")
z = open(p).read().split("\n"); del z[2]; open(p, "w").write("\n".join(z))
ok(archiv.pruefen(archiv.laden(p))[0] is False, "gelöschter Eintrag wird erkannt")
print(f"\n{fehler} Fehler"); sys.exit(1 if fehler else 0)
