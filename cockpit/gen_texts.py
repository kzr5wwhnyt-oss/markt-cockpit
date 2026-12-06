"""Erzeugt verständliche Texte (einfache Sprache) mit Claude Haiku – sparsam, nach den Regeln in ki.py:
  1) Tageslage, „Das Wichtigste heute“ und Weltlage – nur aus unseren Kennzahlen und Schlagzeilen (keine Websuche)
  2) Je Unternehmen/Thema: was ist es, warum interessant, Vorjahresvergleich, Experten, Prognose, Weltlage-Bezug
Unveränderte Daten → letzter Text bleibt. Über dem Tageslimit oder bei Fehlern → Grundtexte aus info.json.
Schreibt out/texte.json.
"""
import json, os, re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import ki

OUT = ki.OUT
T = ki.text
info = json.load(open(os.path.join(OUT, "info.json"), encoding="utf-8"))
STAND = info["stand"]


def load(name, default):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


# Nummerierte Nachrichtenliste: Claude darf nur diese Nummern als Quelle angeben
NEWS = [n for n in info.get("marktnews", []) if n.get("titel")][:15]
QUELLEN = [{"name": T(n.get("quelle") or "Nachricht", 60), "url": n["link"] if str(n.get("link", "")).startswith("http") else "",
            "datum": str(n.get("datum", ""))[:10]} for n in NEWS]


# ------------------------------------------------------------------ 1) Welt & Tag
def welt_fp():
    return ki.fingerprint({"news": sorted(n["titel"] for n in NEWS),
                           "makro": [(m["id"], ki.stufe(m.get("diff"), 0.25) if m.get("punkte") else ki.stufe(m.get("diff_pct"), 2)) for m in info["makro"]]})


def world():
    makro = []
    for m in info["makro"]:
        x = {k: (round(m[k], 2) if isinstance(m.get(k), float) else m.get(k)) for k in ("name", "wert", "einheit", "datum", "vorjahr_wert", "vorjahr_datum", "diff_pct")}
        if m.get("tag_pct") is not None and m.get("wert"):
            x["heute_pct"] = round(m["tag_pct"], 2)
            x["heute_diff"] = round(m["wert"] - m["wert"] / (1 + m["tag_pct"] / 100), 2)  # Veränderung zum Vortag in der Einheit des Werts
        makro.append(x)
    tickers = sorted({e["ticker"] for e in info["entities"]})
    # Am Wochenende und an Feiertagen stammen die Börsenkurse vom letzten Handelstag – dann darf nicht „heute“ stehen
    WT = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
    spx = next((m for m in info["makro"] if m["id"] == "^GSPC"), None)
    handelstag = ""
    try:
        d_spx = datetime.strptime(str(spx["datum"])[:10], "%Y-%m-%d")
        if d_spx.date() != datetime.now().date():
            handelstag = (f"WICHTIG: Heute ({WT[datetime.now().weekday()]}) wurde an den Börsen noch nicht gehandelt. Die Kurse von Aktien, Indizes, Öl und Gold "
                          f"sind vom letzten Handelstag, {WT[d_spx.weekday()]}, {d_spx:%d.%m.}. Schreibe für deren Bewegung nie „heute“, sondern "
                          f"„am {WT[d_spx.weekday()]}“ oder „zuletzt“. Nur Bitcoin wird rund um die Uhr gehandelt.\n")
    except Exception:
        pass
    prompt = f"""{handelstag}Heute ist der {STAND}. Du schreibst für eine Info-App über Wirtschaft und Börse – für Laien, in einfachem Deutsch
(kurze Sätze, Fachbegriffe sofort erklären, keine Disclaimer). Jeder einzelne Text höchstens {ki.MAX_WOERTER} Wörter.

Nutze AUSSCHLIESSLICH diese Kennzahlen (Wert heute und genau ein Jahr vorher) und diese nummerierten Schlagzeilen. Erfinde nichts,
nimm nur Themen auf, die in den Schlagzeilen oder Kennzahlen vorkommen.
Regeln für Zahlen: Was HEUTE passiert ist (gestiegen/gefallen, um wie viel), steht in "heute_pct" (Prozent) und "heute_diff"
(in der Einheit des Werts) – übernimm diese Zahlen gerundet und genau mit dieser Richtung. Schlagzeilen können einige Stunden älter sein
und eine andere Richtung zeigen; dann gilt die Kennzahl. Gib als Quelle nur Schlagzeilen an, die deine Aussage stützen, nie widersprechende.
Kennzahlen: {json.dumps(makro, ensure_ascii=False)}
Schlagzeilen: {json.dumps([{"nr": i, "titel": n["titel"], "quelle": n.get("quelle"), "datum": str(n.get("datum"))[:16]} for i, n in enumerate(NEWS)], ensure_ascii=False)}

Antworte NUR mit einem JSON-Objekt, ohne weiteren Text:
{{
 "tageslage": "2 Sätze: Was ist heute an den Märkten und in der Wirtschaft das Wichtigste?",
 "wichtigstes": [ 3 bis 5 Einträge:
   {{"id": "kurz-slug", "titel": "max. 60 Zeichen", "text": "2 Sätze, einfach erklärt",
     "vorjahr": "1 Satz: Wie war das vor genau einem Jahr – mit Zahl aus den Kennzahlen, wenn passend", "quellen": [Nummern der Schlagzeilen oder "K" für Kennzahlen]}}
 ],
 "weltlage": [ 4 bis 7 Themen (Konjunktur, Zinsen, Inflation, Handel, Energie, Krisen/Konflikte – soweit in den Daten enthalten):
   {{"id": "slug", "kategorie": "Konjunktur|Zinsen|Inflation|Handel|Energie|Krise|Konflikt",
     "titel": "max. 50 Zeichen", "kurz": "1 Satz, worum es geht", "bedeutung": "2–3 Sätze: Was bedeutet das – einfach erklärt",
     "betroffen": {{"branchen": ["..."], "unternehmen": ["Ticker nur aus dieser Liste: {', '.join(tickers)}"], "verbraucher": "1 Satz für normale Menschen"}},
     "details": "2–4 Sätze Hintergrund", "vorjahr": "1 Satz: Wie war die Lage vor einem Jahr",
     "trend": "besser|schlechter|unverändert", "quellen": [Nummern der Schlagzeilen oder "K"]}}
 ]
}}"""
    d = ki.ask(prompt)
    res = {"tageslage": T(d.get("tageslage"), 400), "wichtigstes": [], "weltlage": []}
    valid = set(tickers)
    for w in (d.get("wichtigstes") or [])[:6]:
        q = ki.quellen_aus(w.get("quellen"), QUELLEN)
        if q:
            res["wichtigstes"].append({"id": T(w.get("id"), 40), "titel": T(w.get("titel"), 80), "text": T(w.get("text"), 600),
                                       "vorjahr": T(w.get("vorjahr"), 300), "quellen": q})
    for w in (d.get("weltlage") or [])[:8]:
        q = ki.quellen_aus(w.get("quellen"), QUELLEN)
        if not q:
            continue
        b = w.get("betroffen") or {}
        res["weltlage"].append({
            "id": T(w.get("id"), 40), "kategorie": T(w.get("kategorie"), 20), "titel": T(w.get("titel"), 70),
            "kurz": T(w.get("kurz"), 240), "bedeutung": T(w.get("bedeutung"), 700), "details": T(w.get("details"), 800),
            "vorjahr": T(w.get("vorjahr"), 300), "trend": T(w.get("trend"), 15),
            "betroffen": {"branchen": [T(x, 40) for x in (b.get("branchen") or [])][:6],
                          "unternehmen": [x for x in (b.get("unternehmen") or []) if x in valid][:8],
                          "verbraucher": T(b.get("verbraucher"), 300)},
            "quellen": q})
    return res


# ------------------------------------------------------------------ 2) Unternehmen & Themen
def kern_fp(e):
    """Kerndaten, auf die sich ein Text stützt (Werte zum Zeitpunkt, als der Text geschrieben wurde)."""
    v, a = e.get("vorjahr") or {}, e.get("analysten") or {}
    ziel = a.get("ziel_mittel") / e["kurs"] * 100 - 100 if a.get("ziel_mittel") and e.get("kurs") else None
    r = lambda x: round(x, 1) if isinstance(x, (int, float)) else None
    return {"pos": r(a.get("positiv_pct")), "ziel": r(ziel), "kurs": r(v.get("kurs_pct")), "umsatz": r(v.get("umsatz_pct")), "gewinn": r(v.get("gewinn_pct"))}


# Ab welcher Änderung ein Text inhaltlich nicht mehr stimmt (Prozentpunkte). Umsatz/Gewinn ändern sich nur mit neuen Quartalszahlen.
SCHWELLE = {"pos": 10, "ziel": 15, "kurs": 15, "umsatz": 2, "gewinn": 2}


def kern_geaendert(alt, neu):
    if not isinstance(alt, dict):
        return False  # alter Fingerabdruck (Umstellung): Text gilt als passend, Werte werden neu gemerkt
    for k, grenze in SCHWELLE.items():
        x, y = alt.get(k), neu.get(k)
        if (x is None) != (y is None) and k in ("umsatz", "gewinn"):
            return True
        if x is not None and y is not None and abs(x - y) >= grenze:
            return True
    return False


def news_fp(e):
    """Nur Schlagzeilen: Der alte Text bleibt gültig; mit freiem Kontingent wird er aufgefrischt."""
    return ki.fingerprint(sorted(n["titel"] for n in e.get("news", [])[:4]))


def compact(e):
    v, a = e.get("vorjahr", {}), e.get("analysten") or {}
    return {"ticker": e["ticker"], "name": e["name"], "art": e["art"], "gruppe": e["gruppe"], "sektor": e.get("sektor"),
            "branche": e.get("branche"), "beschreibung": T(e.get("beschreibung_en") or e["texte"].get("was"), 350),
            "kurs": e.get("kurs"), "boersenwert_mrd": round(e["boersenwert"] / 1e9, 1) if e.get("boersenwert") else None,
            "vorjahr": {k: (round(x, 2) if isinstance(x, float) else x) for k, x in v.items()},
            "analysten": {k: a.get(k) for k in ("positiv", "neutral", "negativ", "ziel_mittel", "ziel_tief", "ziel_hoch", "einigkeit",
                                                  "eps_dieses_jahr_wachstum", "eps_naechstes_jahr_wachstum", "umsatz_naechstes_jahr_wachstum")} if a else None,
            "news": [n["titel"] for n in e.get("news", [])][:4]}


def entity_batch(batch, weltthemen):
    prompt = f"""Heute ist der {STAND}. Schreibe für eine Info-App für Laien in einfachem Deutsch (kurze Sätze, Fachbegriffe erklären,
keine Kauf-/Verkaufsempfehlung, keine Disclaimer). Nutze NUR die folgenden Daten und Schlagzeilen, erfinde keine Zahlen.
Jeder Text höchstens {ki.MAX_WOERTER} Wörter.
"vorjahr" vergleicht heute mit genau einem Jahr vorher (Kurs, Umsatz und Gewinn der letzten 12 Monate).
Nenne NIE den heutigen Kurs oder Börsenwert als Zahl (die App zeigt sie live; feste Zahlen würden veralten) – Kursveränderungen nur in Prozent.
Aktuelle Weltthemen: {json.dumps(weltthemen, ensure_ascii=False)}
Daten: {json.dumps(batch, ensure_ascii=False)}

Antworte NUR mit JSON: {{"TICKER": {{
 "was": "1 Satz: Was macht die Firma / was ist das Thema – so, dass es jeder versteht",
 "warum": "1–2 Sätze: Warum ist das gerade interessant (bei Geheimtipps: warum es nicht jeder auf dem Schirm hat)",
 "fakten": ["3 bis 4 kurze Fakten (je max. 70 Zeichen) mit Zahlen aus den Daten – nicht Kurs oder Börsenwert"],
 "vorjahr": "1–2 Sätze: Was hat sich seit einem Jahr am meisten verändert und warum",
 "experten": "1–2 Sätze: Was erwarten Analysten und wie einig sind sie (nur wenn Analystendaten vorhanden, sonst null)",
 "prognose": "1–2 Sätze: Was wird für dieses/nächstes Jahr erwartet – sonst null",
 "weltlage": "1 Satz: Welches aktuelle Weltthema betrifft das am meisten und wie"
}}, ...}} – für jeden Ticker aus den Daten."""
    d = ki.ask(prompt)
    out = {}
    for t, x in d.items():
        if isinstance(x, dict):
            out[t] = {k: T(x.get(k), 600) if x.get(k) else None for k in ("was", "warum", "vorjahr", "experten", "prognose", "weltlage")}
            out[t]["fakten"] = [T(f, 90) for f in (x.get("fakten") or [])][:4]
    return {t: bereinigen(x) for t, x in out.items()}


FEST_KURS = re.compile(r"^\s*(Kurs|Aktienkurs|Börsenwert|Marktwert|Preis)\b[^:]*:", re.I)
OHNE_DATEN = re.compile(r"keine (aktuellen )?schlagzeilen", re.I)


def bereinigen(x):
    """Feste Tageskurse/Börsenwerte und Platzhalter-Fakten entfernen: Die App zeigt Kurse live, gespeicherte Texte würden veralten."""
    if isinstance(x, dict) and isinstance(x.get("fakten"), list):
        x = dict(x, fakten=[f for f in x["fakten"] if f and not FEST_KURS.match(f) and not OHNE_DATEN.search(f)])
    return x


def main():
    heute = datetime.now().strftime("%Y-%m-%d")
    old = load("texte.json", {}) or {}
    old_fp = old.get("fp") or {}
    if not old_fp and old.get("stand") == STAND:  # Umstellung: heute erzeugte Texte gelten als aktuell
        old_fp = {"welt": welt_fp(), "entities": {}}
    seed = old.get("stand") == STAND  # alte Fingerabdrücke ohne Kern/News-Trennung: heutige Texte gelten als aktuell

    res = {"stand": STAND, "erstellt": datetime.now().strftime("%d.%m.%Y %H:%M"), "modell": ki.MODEL,
           "hinweis": f"Texte: KI-Zusammenfassung (Claude) aus den genannten Daten und Quellen, Stand {STAND}",
           "tageslage": None, "wichtigstes": [], "weltlage": [], "entities": {}, "fp": {"welt": None, "entities": {}},
           "status": {"datum": heute, "welt": None, "limit": [], "fehler": []}}

    # 1) Welt
    wfp = welt_fp()
    if old_fp.get("welt") == wfp and old.get("weltlage"):
        res.update({k: old.get(k) for k in ("tageslage", "wichtigstes", "weltlage", "stand", "hinweis")})
        res["fp"]["welt"], res["status"]["welt"] = wfp, "behalten"
        print("Weltlage: Daten unverändert – letzter Text bleibt")
    elif ki.rest() >= 2:  # 1 Text bleibt immer fürs Morgen-Briefing (Start-Reiter) frei
        ki.verbrauchen(1)
        try:
            res.update(world())
            res["fp"]["welt"], res["status"]["welt"] = wfp, "neu"
            print(f"Weltlage: neu, {len(res['weltlage'])} Themen, {len(res['wichtigstes'])} Tagesthemen")
        except Exception as e:
            res["status"]["welt"] = "fehler"
            print(f"::warning::Weltlage fehlgeschlagen – letzter Text bleibt: {str(e)[:250]}")
    else:
        res["status"]["welt"] = "limit"
        print("Weltlage: Tageslimit erreicht – letzter Text bleibt")
    if res["status"]["welt"] in ("fehler", "limit") and old.get("weltlage"):
        # nie leer anzeigen: den letzten Text (mit seinem Stand) behalten; der alte Fingerabdruck sorgt für die Erneuerung beim nächsten Lauf
        res.update({k: old.get(k) for k in ("tageslage", "wichtigstes", "weltlage", "stand", "hinweis")})
        res["fp"]["welt"] = old_fp.get("welt")

    # 2) Unternehmen & Themen
    themen = [w["titel"] for w in res["weltlage"]]
    old_e, old_efp = old.get("entities") or {}, old_fp.get("entities") or {}
    pflicht, auffrischen, behalten = [], [], 0
    for e in info["entities"]:
        t, k, n = e["ticker"], kern_fp(e), news_fp(e)
        alt = old_efp.get(t)
        if isinstance(alt, str) or (alt is None and seed and old_e.get(t)):
            alt = {"kern": k, "news": n, "datum": heute}
        if alt and old_e.get(t) and not kern_geaendert(alt.get("kern"), k):
            if not isinstance(alt.get("kern"), dict):
                alt = dict(alt, kern=k)
            res["entities"][t], res["fp"]["entities"][t] = bereinigen(old_e[t]), alt
            behalten += 1
            if alt.get("news") != n:
                auffrischen.append((e, k, n, alt.get("datum", "")))
        else:
            pflicht.append((e, k, n))
    wichtig = {p["ticker"] for p in (load("picks.json", {}) or {}).get("rows", [])}
    prio = lambda e: (e["ticker"] not in wichtig, e["gruppe"] != "big", -(e.get("boersenwert") or 0))
    pflicht.sort(key=lambda x: prio(x[0]))
    auffrischen.sort(key=lambda x: (x[3], prio(x[0])))  # älteste Texte zuerst
    limit = max(0, ki.rest() - 1)  # 1 Text fürs Morgen-Briefing (gen_desk.py) freihalten
    dran_p = pflicht[:limit]
    res["status"]["limit"] = [e["ticker"] for e, _, _ in pflicht[limit:]]
    dran = [(e, k, n) for e, k, n in dran_p] + [(e, k, n) for e, k, n, _ in auffrischen[:limit - len(dran_p)]]
    fps = {e["ticker"]: {"kern": k, "news": n, "datum": heute} for e, k, n in dran}
    if dran:
        ki.verbrauchen(len(dran))
        ents = [compact(e) for e, _, _ in dran]

        def run(b):
            try:
                return entity_batch(b, themen)
            except Exception as ex:
                print(f"::warning::Batch fehlgeschlagen: {str(ex)[:250]}")
                return {}

        with ThreadPoolExecutor(3) as ex:
            for part in ex.map(run, [ents[i:i + 7] for i in range(0, len(ents), 7)]):
                for t, x in part.items():
                    if t in fps:
                        res["entities"][t], res["fp"]["entities"][t] = x, fps[t]
    res["status"]["fehler"] = [e["ticker"] for e, _, _ in dran_p if res["fp"]["entities"].get(e["ticker"], {}).get("datum") != heute]
    neu_ok = sum(1 for t in fps if res["fp"]["entities"].get(t, {}).get("datum") == heute and t in res["entities"])
    print(f"Unternehmen/Themen: {behalten} behalten, {neu_ok} neu geschrieben ({len(dran_p)} wegen neuer Kerndaten, "
          f"{len(dran) - len(dran_p)} aufgefrischt), {len(res['status']['limit'])} Grundtexte wegen Tageslimit, "
          f"{len(res['status']['fehler'])} wegen Fehler · KI-Texte heute noch frei: {ki.rest()}")
    with open(os.path.join(OUT, "texte.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
