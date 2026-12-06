"""Gemeinsame KI-Regeln für gen_texts.py und gen_desk.py.

- Modell Haiku, höchstens 3 Runden, keine Tools (keine Websuche): Claude bekommt nur unsere Daten und Schlagzeilen.
- Höchstens 120 Wörter pro Text (im Prompt verlangt und hier hart gekürzt).
- Neu generieren nur, wenn sich die Eingangsdaten geändert haben (Fingerabdruck), sonst den letzten Text behalten.
- Höchstens 15 KI-Texte pro Tag über beide Skripte (Zähler in out/ki_budget.json); was darüber liegt, bekommt die Grundtexte.
  Ein „Text“ = die Tageslage/Weltlage (1), das Morgen-Briefing (1) oder die Texte zu einem Unternehmen/Thema (je 1).
"""
import hashlib, json, os, re, subprocess
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
MODEL = os.getenv("COCKPIT_MODEL", "haiku")
MAX_TURNS = 3
MAX_WOERTER = 120
MAX_TEXTE_PRO_TAG = 15
BUDGET_DATEI = os.path.join(OUT, "ki_budget.json")


def ask(prompt, timeout=600):
    """Claude ohne Tools fragen und das JSON aus der Antwort lesen."""
    cmd = ["claude", "-p", prompt, "--model", MODEL, "--max-turns", str(MAX_TURNS), "--tools", "", "--output-format", "text"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=HERE)
    m = re.search(r"\{.*\}", r.stdout, re.S)
    if not m:
        raise ValueError(f"keine JSON-Antwort: {r.stdout[:300]} {r.stderr[:300]}")
    return json.loads(m.group(0))


def text(s, zeichen=900, woerter=MAX_WOERTER):
    """Leerraum glätten, auf Zeichen- und Wortgrenze kürzen (höchstens 120 Wörter)."""
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    s = re.sub(r"(?<![\w.,])-(?=\d)", "−", s)  # echtes Minuszeichen vor Zahlen (einheitlich mit der App)
    w = s.split(" ")
    if len(w) > woerter:
        s = " ".join(w[:woerter]).rstrip(",;:–-") + "…"
    return s if len(s) <= zeichen else s[: zeichen - 1].rsplit(" ", 1)[0] + "…"


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def stufe(x, schritt):
    """Grob runden, damit kleine Schwankungen nicht als „neue Daten“ zählen."""
    return None if not isinstance(x, (int, float)) else round(x / schritt) * schritt


def _budget():
    heute = datetime.now().strftime("%Y-%m-%d")
    try:
        with open(BUDGET_DATEI, encoding="utf-8") as f:
            b = json.load(f)
    except Exception:
        b = {}
    return b if b.get("datum") == heute else {"datum": heute, "texte": 0}


def rest():
    """Wie viele KI-Texte heute noch erlaubt sind."""
    return max(0, MAX_TEXTE_PRO_TAG - _budget()["texte"])


def verbrauchen(n):
    """n Texte vom Tageskontingent abziehen (vor dem Aufruf – auch ein Fehlversuch kostet)."""
    b = _budget()
    b["texte"] += n
    with open(BUDGET_DATEI, "w", encoding="utf-8") as f:
        json.dump(b, f)


def quellen_aus(nummern, liste):
    """Quellen-Nummern aus Claudes Antwort in echte Quellen übersetzen (nur aus unserer Liste, nichts Erfundenes)."""
    out = []
    for n in nummern or []:
        if n == "K":
            q = {"name": "Kennzahlen: Yahoo Finance & FRED", "url": "", "datum": ""}
        elif isinstance(n, int) and 0 <= n < len(liste):
            q = liste[n]
        else:
            continue
        if q not in out:
            out.append(q)
    return out[:3]
