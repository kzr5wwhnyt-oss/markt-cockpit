"""Erzeugt verständliche Texte (einfache Sprache) mit Claude Code im Headless-Modus:
  1) Tageslage, „Das Wichtigste heute“ und Weltlage (Konjunktur, Zinsen, Inflation, Krisen, Kriege) – mit Websuche und Quellen
  2) Je Unternehmen/Thema: was ist es, warum interessant, Vorjahresvergleich, Experten, Prognose, Weltlage-Bezug
Schreibt out/texte.json. Schlägt etwas fehl, nutzt die App die regelbasierten Grundtexte aus info.json.
"""
import json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
MODEL = os.getenv("COCKPIT_MODEL", "sonnet")
info = json.load(open(os.path.join(OUT, "info.json"), encoding="utf-8"))
STAND = info["stand"]


def ask(prompt, tools=None, turns=4, timeout=900):
    cmd = ["claude", "-p", prompt, "--model", MODEL, "--max-turns", str(turns), "--output-format", "text"]
    if tools:
        cmd += ["--allowedTools", ",".join(tools)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=HERE)
    txt = r.stdout.strip()
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        raise ValueError(f"keine JSON-Antwort: {txt[:300]} {r.stderr[:300]}")
    return json.loads(m.group(0))


def short(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def good_sources(qs):
    out = []
    for q in qs or []:
        url = str(q.get("url", ""))
        if url.startswith("https://") or url.startswith("http://"):
            out.append({"name": short(q.get("name") or url.split("/")[2], 60), "url": url, "datum": str(q.get("datum", ""))[:10]})
    return out[:4]


# ------------------------------------------------------------------ 1) Welt & Tag
def world():
    makro = [{k: m.get(k) for k in ("name", "wert", "einheit", "datum", "vorjahr_wert", "vorjahr_datum", "diff_pct")} for m in info["makro"]]
    tickers = sorted({e["ticker"] for e in info["entities"]})
    prompt = f"""Heute ist der {STAND}. Du schreibst für eine Info-App über Wirtschaft und Börse – für Laien, in einfachem Deutsch
(kurze Sätze, Fachbegriffe sofort erklären, keine Disclaimer).

Recherchiere mit WebSearch die aktuelle Lage (letzte 7 Tage): Konjunktur, Zinsen/Notenbanken, Inflation, Handel/Zölle,
Energie, sowie aktuelle Krisen und Kriege/Konflikte mit wirtschaftlicher Bedeutung. Nutze nur Fakten aus deinen Suchergebnissen
und aus diesen Kennzahlen (Wert heute und genau ein Jahr vorher):
{json.dumps(makro, ensure_ascii=False)}
Aktuelle Börsen-Schlagzeilen: {json.dumps([n['titel'] for n in info['marktnews']], ensure_ascii=False)}

Antworte NUR mit einem JSON-Objekt, ohne weiteren Text:
{{
 "tageslage": "2 Sätze: Was ist heute an den Märkten und in der Wirtschaft das Wichtigste?",
 "wichtigstes": [  // 4 bis 5 Einträge, die wichtigsten Entwicklungen des Tages/der Woche
   {{"id": "kurz-slug", "titel": "max. 60 Zeichen", "text": "2 Sätze, einfach erklärt",
     "vorjahr": "1 Satz: Wie war das vor genau einem Jahr – mit Zahl, wenn bekannt",
     "quellen": [{{"name": "Medium", "url": "https://...", "datum": "YYYY-MM-DD"}}]}}
 ],
 "weltlage": [  // 7 bis 9 Themen; mindestens je eines zu Konjunktur, Zinsen, Inflation und mindestens 2 Krisen/Konflikte
   {{"id": "slug", "kategorie": "Konjunktur|Zinsen|Inflation|Handel|Energie|Krise|Konflikt",
     "titel": "max. 50 Zeichen", "kurz": "1 Satz, worum es geht",
     "bedeutung": "2–3 Sätze: Was bedeutet das – einfach erklärt",
     "betroffen": {{"branchen": ["..."], "unternehmen": ["Ticker aus dieser Liste: {', '.join(tickers)}"], "verbraucher": "1 Satz, was es für normale Menschen heißt"}},
     "details": "3–5 Sätze Hintergrund", "vorjahr": "1 Satz: Wie war die Lage vor einem Jahr",
     "trend": "besser|schlechter|unverändert", "quellen": [{{"name": "...", "url": "https://...", "datum": "YYYY-MM-DD"}}]}}
 ]
}}
Jeder Eintrag braucht mindestens eine echte Quelle mit URL aus deiner Suche. Erfinde keine Zahlen."""
    d = ask(prompt, tools=["WebSearch", "WebFetch"], turns=25, timeout=1500)
    res = {"tageslage": short(d.get("tageslage"), 400), "wichtigstes": [], "weltlage": []}
    valid = set(tickers)
    for w in d.get("wichtigstes", [])[:6]:
        q = good_sources(w.get("quellen"))
        if q:
            res["wichtigstes"].append({"id": short(w.get("id"), 40), "titel": short(w.get("titel"), 80), "text": short(w.get("text"), 420),
                                       "vorjahr": short(w.get("vorjahr"), 260), "quellen": q})
    for w in d.get("weltlage", [])[:10]:
        q = good_sources(w.get("quellen"))
        if not q:
            continue
        b = w.get("betroffen") or {}
        res["weltlage"].append({
            "id": short(w.get("id"), 40), "kategorie": short(w.get("kategorie"), 20), "titel": short(w.get("titel"), 70),
            "kurz": short(w.get("kurz"), 220), "bedeutung": short(w.get("bedeutung"), 600), "details": short(w.get("details"), 900),
            "vorjahr": short(w.get("vorjahr"), 260), "trend": short(w.get("trend"), 15),
            "betroffen": {"branchen": [short(x, 40) for x in (b.get("branchen") or [])][:6],
                          "unternehmen": [x for x in (b.get("unternehmen") or []) if x in valid][:8],
                          "verbraucher": short(b.get("verbraucher"), 260)},
            "quellen": q})
    return res


# ------------------------------------------------------------------ 2) Unternehmen & Themen
def compact(e):
    v, a = e.get("vorjahr", {}), e.get("analysten") or {}
    return {"ticker": e["ticker"], "name": e["name"], "art": e["art"], "gruppe": e["gruppe"], "sektor": e.get("sektor"),
            "branche": e.get("branche"), "beschreibung": short(e.get("beschreibung_en") or e["texte"].get("was"), 350),
            "kurs": e.get("kurs"), "boersenwert_mrd": round(e["boersenwert"] / 1e9, 1) if e.get("boersenwert") else None,
            "vorjahr": {k: (round(x, 2) if isinstance(x, float) else x) for k, x in v.items()},
            "analysten": {k: a.get(k) for k in ("positiv", "neutral", "negativ", "ziel_mittel", "ziel_tief", "ziel_hoch", "einigkeit",
                                                  "eps_dieses_jahr_wachstum", "eps_naechstes_jahr_wachstum", "umsatz_naechstes_jahr_wachstum")} if a else None,
            "news": [n["titel"] for n in e.get("news", [])][:4]}


def entity_batch(batch, weltthemen):
    prompt = f"""Heute ist der {STAND}. Schreibe für eine Info-App für Laien in einfachem Deutsch (kurze Sätze, Fachbegriffe erklären,
keine Kauf-/Verkaufsempfehlung). Nutze NUR die folgenden Daten und Schlagzeilen, erfinde keine Zahlen.
"vorjahr" vergleicht heute mit genau einem Jahr vorher (Kurs, Umsatz und Gewinn der letzten 12 Monate).
Aktuelle Weltthemen: {json.dumps(weltthemen, ensure_ascii=False)}
Daten: {json.dumps(batch, ensure_ascii=False)}

Antworte NUR mit JSON: {{"TICKER": {{
 "was": "1 Satz: Was macht die Firma / was ist das Thema – so, dass es jeder versteht",
 "warum": "1–2 Sätze: Warum ist das gerade interessant (bei Geheimtipps: warum es nicht jeder auf dem Schirm hat)",
 "fakten": ["3 bis 4 kurze Fakten (je max. 70 Zeichen) für einen Blick, mit Zahlen aus den Daten"],
 "vorjahr": "1–2 Sätze: Was hat sich seit einem Jahr am meisten verändert und warum (aus Daten/Schlagzeilen ableiten)",
 "experten": "1–2 Sätze: Was erwarten Analysten und wie einig sind sie (nur wenn Analystendaten vorhanden, sonst null)",
 "prognose": "1–2 Sätze: Was wird für dieses/nächstes Jahr erwartet (Gewinn-/Umsatzwachstum, Kursziel) – sonst null",
 "weltlage": "1 Satz: Welches aktuelle Weltthema betrifft das am meisten und wie"
}}, ...}} – für jeden Ticker aus den Daten."""
    d = ask(prompt, turns=2, timeout=900)
    out = {}
    for t, x in d.items():
        if not isinstance(x, dict):
            continue
        out[t] = {k: short(x.get(k), 420) if x.get(k) else None for k in ("was", "warum", "vorjahr", "experten", "prognose", "weltlage")}
        out[t]["fakten"] = [short(f, 90) for f in (x.get("fakten") or [])][:4]
    return out


def main():
    res = {"stand": STAND, "erstellt": datetime.now().strftime("%d.%m.%Y %H:%M"),
           "hinweis": f"Texte: KI-Zusammenfassung (Claude) aus den genannten Daten und Quellen, Stand {STAND}",
           "tageslage": None, "wichtigstes": [], "weltlage": [], "entities": {}}
    try:
        res.update(world())
        print(f"Weltlage: {len(res['weltlage'])} Themen, {len(res['wichtigstes'])} Tagesthemen")
    except Exception as e:
        print(f"::warning::Weltlage fehlgeschlagen: {str(e)[:250]}")
    themen = [w["titel"] for w in res["weltlage"]]
    ents = [compact(e) for e in info["entities"]]
    batches = [ents[i:i + 20] for i in range(0, len(ents), 20)]

    def run(b):
        try:
            return entity_batch(b, themen)
        except Exception as e:
            print(f"::warning::Batch fehlgeschlagen: {str(e)[:250]}")
            return {}

    with ThreadPoolExecutor(4) as ex:
        for part in ex.map(run, batches):
            res["entities"].update(part)
    print(f"Texte für {len(res['entities'])} von {len(ents)} Einträgen")
    old_p = os.path.join(OUT, "texte.json")
    if os.path.exists(old_p):  # bei Fehlern lieber die letzten guten Texte behalten
        old = json.load(open(old_p, encoding="utf-8"))
        if not res["weltlage"] and old.get("weltlage"):
            res.update({k: old.get(k) for k in ("tageslage", "wichtigstes", "weltlage", "stand", "hinweis")})
        if not res["entities"]:
            res["entities"] = old.get("entities", {})
    if not res["weltlage"] and not res["entities"]:
        sys.exit("::error::KI-Texte komplett fehlgeschlagen")
    with open(os.path.join(OUT, "texte.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
