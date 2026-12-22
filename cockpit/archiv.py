"""Tipp-Archiv: unveränderliche, versionierte Ablage aller Tipps (Master-Prompt 3.1).

Datei:   tipps.jsonl auf dem Git-Branch „archiv“ (echte Commits, kein Überschreiben, kein Force-Push).
Format:  eine JSON-Zeile je Ereignis, nur Anhängen.
         {"n": laufende Nummer, "zeit": ISO, "art": "neu"|"update"|"raus", "id": Tipp-ID, "v": Version je Tipp,
          "quelle": "morgen"|"update"|"migration", "herkunft": Text, "tipp": {...} | "raus": {...},
          "fehlt": [Felder, die es damals nicht gab], "vor": Prüfsumme des vorigen Eintrags, "h": eigene Prüfsumme}
Schutz:  h = SHA-256(vor + Eintrag ohne h). Wird eine alte Zeile verändert, passen alle folgenden Prüfsummen nicht mehr.
         Ausgewertet wird immer Version 1 (die Original-Empfehlung); spätere Versionen sind Updates mit Zeitstempel.
"""
import hashlib, json, os

FELDER = ["ticker", "name", "region", "richtung", "titel", "idee", "katalysator", "risiko", "horizont", "conviction", "geheim",
          "warum_geheim", "quellen", "kurs", "waehrung", "kurs_datum", "stop", "ziel", "crv", "atr_pct", "seit"]
# Eine Änderung an diesen Feldern ist ein Update der Empfehlung (Kurs/Votes/Bewegung allein nicht).
INHALT = ["richtung", "titel", "idee", "katalysator", "risiko", "horizont", "conviction", "stop", "ziel"]
START = "0" * 64


def _h(vor, e):
    roh = json.dumps({k: v for k, v in e.items() if k != "h"}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((vor + roh).encode("utf-8")).hexdigest()


def laden(pfad):
    if not os.path.exists(pfad):
        return []
    with open(pfad, encoding="utf-8") as f:
        return [json.loads(z) for z in f if z.strip()]


def pruefen(kette):
    """(ok, Nummer des ersten fehlerhaften Eintrags oder None)."""
    vor = START
    for i, e in enumerate(kette):
        if e.get("n") != i + 1 or e.get("vor") != vor or e.get("h") != _h(vor, e):
            return False, i + 1
        vor = e["h"]
    return True, None


def stand(kette):
    """Letzte Version je Tipp-ID und ob er geschlossen ist: {id: {"v": int, "tipp": {...}, "raus": bool}}."""
    s = {}
    for e in kette:
        x = s.setdefault(e["id"], {"v": 0, "tipp": {}, "raus": False})
        x["v"] = max(x["v"], e.get("v", 0))
        if e["art"] == "raus":
            x["raus"] = True
        elif e.get("tipp"):
            x["tipp"] = e["tipp"]
    return s


def _schnitt(t):
    return {k: t.get(k) for k in FELDER if t.get(k) is not None}


def _unterschied(alt, neu):
    def norm(v):
        return round(v, 4) if isinstance(v, float) else v
    return [k for k in INHALT if norm(alt.get(k)) != norm(neu.get(k))]


def anhaengen(kette, neu):
    """Hängt Einträge an (setzt n, vor, h). Gibt die neuen Einträge zurück. Verändert nie bestehende Zeilen."""
    vor = kette[-1]["h"] if kette else START
    out = []
    for e in neu:
        e = dict(e, n=len(kette) + 1, vor=vor)
        e["h"] = _h(vor, e)
        kette.append(e)
        out.append(e)
        vor = e["h"]
    return out


def ereignisse(kette, tl, zeit):
    """Vergleicht die aktuelle Tipp-Liste (live.json → tipps) mit dem Archiv und liefert neue Ereignisse (noch ohne Prüfsumme)."""
    s = stand(kette)
    neu = []
    for t in (tl or {}).get("liste", []):
        tid = t.get("id")
        if not tid:
            continue
        cut = _schnitt(dict(t, kurs=t.get("call_kurs", t.get("kurs"))))
        x = s.get(tid)
        if x is None:
            neu.append({"zeit": t.get("z") or zeit, "art": "neu", "id": tid, "v": 1, "quelle": t.get("quelle") or "morgen",
                        "herkunft": "Live-Dienst", "tipp": cut})
            s[tid] = {"v": 1, "tipp": cut, "raus": False}
        elif not x["raus"]:
            diff = _unterschied(x["tipp"], cut)
            if diff:
                neu.append({"zeit": zeit, "art": "update", "id": tid, "v": x["v"] + 1, "quelle": "update", "herkunft": "Live-Dienst",
                            "geaendert": diff, "tipp": cut})
                x["v"] += 1
                x["tipp"] = cut
    offen = {tid for tid, x in s.items() if not x["raus"]}
    for r in (tl or {}).get("raus", []):
        rid = r.get("id")
        if not rid:  # ältere raus-Einträge ohne ID: über Ticker+Richtung dem offenen Tipp zuordnen
            kand = [tid for tid in offen if s[tid]["tipp"].get("ticker") == r.get("ticker") and s[tid]["tipp"].get("richtung") == r.get("richtung")]
            rid = max(kand) if kand else None
        if rid in offen:
            neu.append({"zeit": r.get("z") or zeit, "art": "raus", "id": rid, "v": s[rid]["v"] + 1, "quelle": "update", "herkunft": "Live-Dienst",
                        "raus": {k: r.get(k) for k in ("grund", "perf") if r.get(k) is not None}})
            s[rid]["v"] += 1
            s[rid]["raus"] = True
            offen.discard(rid)
    ids = {t.get("id") for t in (tl or {}).get("liste", [])}
    if ids and (tl or {}).get("datum"):  # abgelaufen: nicht mehr in der Tagesliste und nicht ausdrücklich entfernt
        for tid in sorted(offen - ids):
            if (s[tid]["tipp"].get("seit") or tid[:10]) < tl["datum"]:
                neu.append({"zeit": zeit, "art": "raus", "id": tid, "v": s[tid]["v"] + 1, "quelle": "update", "herkunft": "Live-Dienst",
                            "raus": {"grund": "nicht mehr in der Tagesliste"}})
                s[tid]["v"] += 1
                s[tid]["raus"] = True
    return neu


def meldung_eintraege(kette, meldungen):
    """Meldungen mit erwarteter Wirkung einmalig festhalten (für „Wie oft trat die erwartete Reaktion ein?“)."""
    da = {e["id"] for e in kette}
    neu = []
    for m in sorted(meldungen or [], key=lambda m: m.get("z") or ""):
        I = m.get("impact") or {}
        if not m.get("id") or m["id"] in da or not m.get("s") or I.get("richtung") not in ("steigt", "faellt", "gemischt"):
            continue
        neu.append({"zeit": m.get("z"), "art": "meldung", "id": m["id"], "v": 1, "quelle": "radar", "herkunft": "Live-Dienst",
                    "meldung": {"typ": m.get("typ"), "s": m["s"], "titel": m.get("titel"), "k": m.get("k"), "p": m.get("p"),
                                "richtung": I.get("richtung"), "staerke": I.get("staerke")}})
        da.add(m["id"])
    return neu


def schreiben(pfad, kette, neu_eintraege):
    """Nur anhängen – bestehende Zeilen werden nie neu geschrieben."""
    with open(pfad, "a", encoding="utf-8") as f:
        for e in neu_eintraege:
            f.write(json.dumps(e, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")


# ---------- Ablage auf dem Git-Branch „archiv“ (Live-Dienst) ----------
class Ablage:
    """Hält einen Klon des Branches „archiv“. Fehlt der Branch, bleibt das Archiv aus (wird erst mit der Übernahme angelegt).
    Jeder Durchgang: auf den Stand von GitHub setzen, Ereignisse bestimmen, anhängen, prüfen, normaler Commit, Push ohne -f."""

    def __init__(self, repo, token, ordner="/tmp/archiv"):
        self.url = f"https://x-access-token:{token}@github.com/{repo}.git"
        self.token, self.ordner, self.da = token, ordner, None

    def _git(self, *a):
        import subprocess
        r = subprocess.run(["git", *a], cwd=self.ordner, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"git {a[0]}: " + r.stderr.strip().replace(self.token, "***")[:200])
        return r.stdout

    def _bereit(self):
        import subprocess
        if self.da is None:
            r = subprocess.run(["git", "clone", "-q", "-b", "archiv", "--single-branch", self.url, self.ordner], capture_output=True, text=True)
            self.da = r.returncode == 0
            if self.da:
                self._git("config", "user.name", "markt-cockpit")
                self._git("config", "user.email", "markt-cockpit@users.noreply.github.com")
            else:
                print("Tipp-Archiv: Branch „archiv“ fehlt – Archiv aus", flush=True)
        return self.da

    def sichern(self, tl, zeit, meldungen=None):
        """Gibt die Zahl neuer Einträge zurück (0, wenn nichts zu tun oder Archiv aus)."""
        if os.getenv("ARCHIV_AKTIV", "1") != "1" or not (tl or meldungen) or not self._bereit():
            return 0
        self._git("fetch", "-q", "origin", "archiv")
        self._git("reset", "-q", "--hard", "origin/archiv")
        pfad = os.path.join(self.ordner, "tipps.jsonl")
        kette = laden(pfad)
        ok, nr = pruefen(kette)
        if not ok:
            print(f"::warning::Tipp-Archiv: Prüfsumme bei Eintrag {nr} passt nicht – nichts angehängt", flush=True)
            return 0
        neu = anhaengen(kette, ereignisse(kette, tl, zeit))
        mpfad = os.path.join(self.ordner, "meldungen.jsonl")
        mk = laden(mpfad)
        mneu = anhaengen(mk, meldung_eintraege(mk, meldungen)) if pruefen(mk)[0] else []
        if not neu and not mneu:
            return 0
        if neu:
            schreiben(pfad, kette, neu)
        if mneu:
            schreiben(mpfad, mk, mneu)
        self._git("add", "tipps.jsonl", *(["meldungen.jsonl"] if mneu else []))
        self._git("commit", "-q", "-m", f"Archiv: {len(neu)} Tipp-, {len(mneu)} Meldungs-Einträge ({zeit})")
        self._git("push", "-q", "origin", "HEAD:archiv")
        return len(neu) + len(mneu)
