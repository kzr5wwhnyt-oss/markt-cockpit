# Trade-Republic-Hinweis: Suche bei Lang & Schwarz nachgebildet (kein Netz).
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "cockpit"))
import meldungen as M
fehler = 0
def ok(b, t):
    global fehler
    print(("OK   " if b else "FEHLT ") + t); fehler += 0 if b else 1
LS = {"CITY THERAPEUTICS": [], "CITY": [{"displayname": "CITY HOLDING CO", "categorySymbol": "STK"}], "HUB": [{"displayname": "HUB GROUP INC. A   DL-,01", "categorySymbol": "STK"}],
      "ALMONTY INDUSTRIES": [{"displayname": "ALMONTY INDUSTRY O.N.", "categorySymbol": "STK"}], "TOP FINANCIAL": [], "TOP": [{"displayname": "TOPGOLF CALLAWAY", "categorySymbol": "STK"}]}
gefragt = []
def such(q):
    gefragt.append(q)
    if q == "KAPUTT": raise RuntimeError("Netz")
    return LS.get(q, [])
scan = {"us": {"hoch": [{"s": "ALM", "m": 4.2}, {"s": "IBM", "m": 250}], "tief": [{"s": "CTY", "m": 1.1}, {"s": "HUBG", "m": 1.0}, {"s": "TOP", "m": 1.0}, {"s": "XX", "m": 2}]}}
mel = [{"s": "CTY", "n": "City Therapeutics"}, {"s": "HUBG", "n": "Hub Group"}, {"s": "ALM", "n": "Almonty Industries"}, {"s": "TOP", "n": "TOP Financial Limited"},
       {"s": "IBM", "n": "International Business Machines"}, {"s": "SAP.DE", "n": "SAP"}, {"s": "NVDA", "n": "NVIDIA"}, {"s": "XX", "n": "Kaputt"}, {"n": "ohne Ticker"}]
LS["KAPUTT"] = None
st = {}
def such2(q):
    if q == "KAPUTT": raise RuntimeError("Netz")
    return such(q)
M.tr_hinweis(mel, scan, st, suchen=such2)
tr = {m.get("s"): m.get("tr") for m in mel}
ok(tr["CTY"] is False and tr["TOP"] is False, "City Therapeutics und TOP Financial → Hinweis")
ok(tr["HUBG"] is None and tr["ALM"] is None, "Hub Group und Almonty bei L&S gefunden → kein Hinweis")
ok(tr["IBM"] is None and not any("INTERNATIONAL" in q for q in gefragt), "große Werte (IBM) werden gar nicht geprüft")
ok(tr["SAP.DE"] is None and tr["NVDA"] is None, "deutsche Werte und Werte ohne Börsenwert nie markiert")
ok(tr["XX"] is None and "XX" not in st["tr_cache"], "Netzfehler → kein Hinweis, später neu versucht")
n = len(gefragt); mel2 = [{"s": "CTY", "n": "City Therapeutics"}]
M.tr_hinweis(mel2, scan, st, suchen=such2)
ok(mel2[0].get("tr") is False and len(gefragt) == n, "Ergebnis zwischengespeichert, keine zweite Abfrage")
ok(all("tr" not in m or m["tr"] is False for m in mel) and len(mel) == 9, "nichts weggelassen")
print(fehler, "Fehler")
