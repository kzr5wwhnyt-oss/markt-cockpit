# Cockpit – Funktionsbestand

Stand: 22.12.2026, Code-Stand `4e77fcb` (main). Erstellt vor dem Ausbau laut Master-Prompt, Abschnitt 1.

## Architektur in einem Satz

Es gibt keinen eigenen Server und keine Datenbank. Die App ist **eine einzige HTML-Datei** (`index.html`, erzeugt aus `cockpit/app_template.html`) auf **GitHub Pages**. Die Daten kommen aus JSON-Dateien. Zwei **GitHub-Actions-Workflows** erzeugen sie:

| Teil | Datei(en) | Läuft | Schreibt |
|---|---|---|---|
| Morgen-Build | `.github/workflows/daily.yml` → `cockpit/run_cloud.sh` → `build_data.py`, `build_info.py`, `gen_texts.py`, `gen_desk.py`, `render_site.py` | täglich 04:45/06:15 MEZ (Cron 03:45/05:15 UTC) | `cockpit/out/*.json`, in `index.html` eingebettet, Commit auf `main` |
| Live-Dienst | `.github/workflows/live.yml` → `.github/live_loop.py` mit `meldungen.py`, `tipps_live.py`, `chat_live.py`, `radar.py`, `insider.py` | Dauerlauf je ca. 5,7 h, startet sich selbst neu; Cron um :07 und :37 als Rückfall | Branch `live`: `live.json`, `state.json`, `chat.json` (ein einziger Commit, wird jedes Mal ersetzt) |
| App | `cockpit/app_template.html`, `sw.js`, `manifest*.webmanifest` | im Browser/als Home-Bildschirm-App | nur `localStorage` und Nachrichten über ntfy.sh |
| Widget | `widget/cockpit-widget.js` (über die iPhone-App Scriptable) | wenn das iPhone das Widget auffrischt | nichts |

**Externe Dienste** (alle kostenlos):
- Yahoo Finance (yfinance), FRED, SEC EDGAR
- PR Newswire RSS, ApeWisdom, tradestie, Google News (Schlagzeilen)
- ntfy.sh (Transportweg für Chat, Likes und Push-Anmeldung), Web Push (VAPID)
- Claude Haiku über `CLAUDE_CODE_OAUTH_TOKEN`: KI-Texte, Budget je Tag begrenzt

**Geheimnisse** liegen nur in den GitHub-Secrets: `VAPID_PRIVATE`, `CLAUDE_CODE_OAUTH_TOKEN` und `FRED_API_KEY` (nur Morgen-Build). Im App-Code steht nur der öffentliche VAPID-Schlüssel.

**Wichtig für den Ausbau:**
- Das Repository ist **öffentlich**. Alles in `main` und `live` kann jeder lesen.
- `?p=simon` / `?p=max` ist **keine Anmeldung**. Es merkt sich nur, wer die App benutzt.

## Funktionen

Legende Status: ✅ funktioniert · ⚠️ funktioniert mit bekannter Einschränkung · ❌ fehlt

Wo nicht anders angegeben, sind alle Test-Skripte nur im Scratchpad vorhanden, nicht im Repository (siehe „Tests“ unten).

### Radar (Startseite) – `renderStart()`

| Funktion | Technik | Daten | Status / Test |
|---|---|---|---|
| Begrüßung, Uhrzeit, Tagesgruß | `greetParts()`, `tickClocks()` (alle 30 s) | `DK.gruesse` (KI, morgens), feste Sprüche | ✅ jsdom-Test „Begrüßung“ |
| Morning Briefing + Termine des Tages | `openBriefing()`, `maybeBriefing()` (öffnet sich beim ersten Öffnen ab 5 Uhr von selbst) | `DK.briefing`, `DK.agenda` (gen_desk, KI) | ✅ |
| S&P 500 mit Chart + Börsenstimmung | `marketHero()` | `I.makro` (Index), `rows("spx")`, `DK.stimmung` | ⚠️ Der Stimmungswert 0–100 ist eine **KI-Schätzung**, nicht berechnet (gen_desk.py, Zeile 282) |
| Kacheln Nasdaq, DAX, Bitcoin, Gold | `quoteTile()` | `I.makro`, Live-Kurse `LV.q` | ✅ |
| Jetzt wichtig (Top 3) | `wichtig()`-Rangfolge, `sigRow()` | `LV.meldungen` | ✅ |
| Tipps-Karussell mit Mini-Chart + Szenario-Kurzurteil | `tipMini()`, `tipChart()`, `mcLine()` | `DK.tipps`, `LV.tipps.verlauf` | ✅ |
| Reddit-Radar | `buzzList()` | `LV.buzz` | ✅ |
| Insider-Käufe (Top 3) | `insiderList()` | `LV.insider` | ✅ |
| Lage in 30 Sekunden | Karte zum Aufklappen | `TX.tageslage` (KI) | ✅ |
| Links „Widget fürs Handy“, „So funktioniert die App“ | `openWidget()`, `openHelp()` | – | ✅ |

### Signale – `renderMeldungen()`, Backend `meldungen.py`, `radar.py`, `insider.py`

| Funktion | Technik | Daten / Takt | Status |
|---|---|---|---|
| Übernahmen aus Schlagzeilen | `meldungen.zyklus()` | Google News + Yahoo, alle 5 Min. werktags 07:30–22:30, sonst alle 30 Min. | ✅ |
| Kurssprünge ganzer Markt (USA ab 1 Mrd., DE) | `meldungen.zyklus()`, Scanner | Yahoo-Screener, gleicher Takt | ✅ |
| Kurssprünge eigener Werte | `meldungen.zyklus()` | gleicher Takt | ✅ |
| SEC-Pflichtmitteilungen (425, SC TO-T, SC 13D, 8-K 1.03/2.02/4.02/5.02) | `radar.sec_ereignisse()` | SEC EDGAR, **jede Minute** | ✅ laufende Deals werden übersprungen |
| Pressemitteilungen | `radar.prn_ereignisse()` | PR Newswire RSS, jede Minute | ⚠️ GlobeNewswire (403) und Business Wire (Feed abgeschaltet) nicht verfügbar |
| Insider-Käufe (Form 4, Code P) | `insider.insider_ereignisse()` | SEC, jede Minute, höchstens 14 Dokumente pro Durchgang | ✅ |
| Reddit-Ansturm | `radar.buzz()` | ApeWisdom + tradestie, alle 10 Min. | ⚠️ reddit.com selbst blockt (403), daher Umweg über ApeWisdom |
| Quartalsdepots von 12 Fonds | `insider.fonds_pruefen()` | SEC 13F, alle 30 Min. | ⚠️ Ticker-Zuordnung über Firmennamen, etwa 90 % Treffer, Rest nur mit Namen |
| Je Meldung: Was / Erwartet / Bisher (Aktie, S&P, betroffene Werte) / Tipp | KI (`ki_schreiben` mit `IMPACT_REGELN`), `auswirkung_nachfuehren()` | Claude Haiku, Budget 25/Tag (Radar) + 20/Tag (Meldungen) | ✅ ältere Meldungen ohne Erwartung |
| Filter Übernahmen, Insider, Investoren, Reddit, SEC, Kurssprünge | `MFILTER`, `mPasst()` | – | ✅ |
| Markt-Scanner Gewinner/Verlierer USA/DE | eingeklappt unten | `LV.scan` | ✅ |
| Push mit Nachtruhe 23–7 Uhr, höchstens 15 Pushes pro Tag | `meldungen.push_alle()`, `push.py` | Web Push; Anmeldung über ntfy, verschlüsselt | ✅ Chat-Push auch nachts |
| Hinweis „Quartalsmeldung verzögert“ bei Investoren | Text in `fondsView()` | – | ✅ |

### Tipps – `renderDesk()`, Backend `gen_desk.py`, `tipps_live.py`

| Funktion | Technik | Daten | Status |
|---|---|---|---|
| Tägliche Trade-Ideen + Geheimtipps | `gen_desk.py` (Morgen-Build) | yfinance, Schlagzeilen, KI | ✅ |
| Updates werktags 09:15 und 15:45 | `tipps_live.SLOTS` | Live-Dienst | ✅ |
| Chart mit Kaufzone, Einstieg, Stop, Ziel, Verkaufszone, Kursmarken | `tipChart()`, `kursmarken()` | `LV.tipps.verlauf` (12 Monate Schlusskurse) | ✅ |
| Szenario-Rechnung 20.000 Verläufe + Rückblick + Entscheidung + besseres Stop/Ziel-Verhältnis | `szenarien()`, `mcPanel()` (im Browser) | `verlauf` | ⚠️ Annahmen werden genannt; eine Ergebnis-Spannweite der Wahrscheinlichkeiten selbst (Unsicherheit der Schätzung) fehlt noch → Ergänzung laut Prompt |
| Wischen: Like, Super-Like, Raus; Likes des anderen sichtbar | `openSwipe()`, Votes über ntfy → `tipps_live` | `LV.tipps` | ✅ Raus wirkt sofort und für beide |
| Hebel-Rechner | Unterseite `ideen:rechner`, `renderCalc()` | – | ✅ nur aus dem Tipp heraus erreichbar |
| Regel-Scanner, Top 50 | `renderTrading()` | `picks.json`, `signale.json`, `regime.json` | ✅ |
| Bilanz der letzten 7 Tage | `gen_desk.scorecard()` | `out/desk_history.json` | ⚠️ nur 7 Tage, nur Morgen-Tipps; Zwischen-Updates fehlen in der Historie |

### Märkte – Reiter „welt“ mit Unterseiten Heute, Aktien, Konjunktur, Themen

| Funktion | Technik | Daten | Status |
|---|---|---|---|
| Tageslage, Das Wichtigste (mit Vorjahr zum Aufklappen) | `renderHeute()` | `TX` (KI, gen_texts) | ✅ |
| Börsen weltweit, Marktkarte, Nachrichten | `renderHeute()` | `DK.board`, `I.entities`, `I.marktnews` | ✅ |
| Big Player, Geheimtipps mit Profil, Prognose, Experten, Vorjahr | `renderMaerkte()`, `openEntity()` | `info.json` (build_info: yfinance, SEC) | ✅ Vorjahr nur in den Profilen |
| Vergleich mehrerer Werte | `renderVergleich()` | `info.json` | ✅ |
| Konjunktur: Zinsen, Inflation, Zinskurve, S&P-Chart, VIX-Chart, Regime-Check | `renderWelt()`, `drawCharts()` | FRED, Yahoo | ✅ Vorjahreswerte bei den Konjunkturzahlen |
| Krisen & Konflikte | `w-list` | `TX.themen` (KI) | ✅ |
| „Zahlen des Tages“, „Größte Bewegungen“ | per CSS ausgeblendet (`.gone`) | – | ⚠️ beim Aufräumen am 22.12. versteckt, Code noch da |

### Sonstiges

| Funktion | Technik | Status |
|---|---|---|
| Chat Simon ↔ Max, Ende-zu-Ende verschlüsselt | AES-GCM, Schlüssel per PBKDF2 aus dem gemeinsamen Chat-Code (nur `localStorage`); Transport über ntfy, Archiv `chat.json` verschlüsselt | ✅ |
| Chat-Push (auch nachts), Text verschlüsselt bis zum Handy | `chat_live.py`, Service Worker entschlüsselt | ✅ |
| Tipps/Meldungen im Chat teilen | `openChat({k, id})` | ✅ |
| Profile mit Bild und Spruch | verschlüsselt über den Chat | ✅ |
| Widget (Scriptable) Home- und Sperrbildschirm | `widget/cockpit-widget.js`, liest `live.json` | ⚠️ nur in einer Nachbildung getestet, nicht auf dem iPhone |
| Kurse alle 3 Min. automatisch, Antippen der Kurszeile lädt sofort neu | `refreshAll()`, `#stamp` | ✅ |
| Hilfe | `openHelp()` | ✅ |

## Abgleich mit der Liste im Master-Prompt

Alle im Prompt genannten Funktionen sind vorhanden. Abweichungen und Präzisierungen:

1. **„SEC- und Unternehmensquellen jede Minute“:** Das gilt für SEC und PR Newswire. **Übernahmen aus Schlagzeilen** laufen weiter im 5-Minuten-Takt.
2. **„Börsenstimmung“:** Der Wert ist eine **KI-Schätzung** aus dem Morgen-Build und wird tagsüber nicht neu berechnet.
3. **„Bilanz der letzten 7 Tage“:**
   - Grundlage sind nur die Morgen-Tipps aus `desk_history.json`, ab 03.12.2026, 134 Einträge.
   - Gespeichert sind nur Datum, Kurs, Kurs-Datum, Name, Richtung, Stop, Ticker und Ziel. Uhrzeit, Analyse und Verkaufszone fehlen.
   - Die Zwischen-Updates (09:15/15:45) sind nicht in der Historie. Der Branch `live` wird jedes Mal überschrieben und hat keine Versionsgeschichte.
4. **„Hebel-Rechner“:** Er ist seit dem 22.12. nur aus dem Tipp heraus erreichbar, nicht mehr als eigener Reiter.
5. **„Dunkelmodus“:** Die App hat **nur** einen Dunkelmodus. Einen Hellmodus gibt es noch nicht.
6. **Tests:**
   - Die automatischen Tests (jsdom: 31 Prüfungen; WebKit-Bildschirmfotos) liegen bisher **nicht im Repository**, sondern nur im Arbeitsordner. Sie gingen am 22.12. schon einmal teilweise verloren.
   - Im Repository gibt es keine Tests.

## Tests (aktueller Stand)

- **jsdom:** `audit2.js` prüft 31 Punkte (alle Reiter, Fenster, Filter, alte Links, Szenario-Rechenzeit). Alle Netzwerkzugriffe sind nachgebildet; es wird nichts gesendet.
- **WebKit:** `snap.swift` macht Bildschirmfotos in 390 px Breite (iPhone) und prüft auf Überlauf. POST-Anfragen und Selbst-Update sind gesperrt.
- **Backend:** Einzeltests von Hand (SEC, Form 4, 13F, Reddit, KI-Antwort) mit `COCKPIT_KI_LOKAL=1`.

## Ausbau (Branch `ausbau`, noch nicht veröffentlicht)

### Angst-&-Gier-Index (Vorschau, wartet auf OK)
- `cockpit/angst_gier.py` im Morgen-Build. Sechs Bausteine aus Marktdaten:
  - Kursdynamik (S&P 500 gegenüber dem 125-Tage-Durchschnitt)
  - Nervosität (VIX gegenüber dem 50-Tage-Durchschnitt)
  - Marktbreite (Anteil der 50 größten US-Werte über ihrer 50-Tage-Linie)
  - 52-Wochen-Hochs gegen -Tiefs
  - Aktien gegen Staatsanleihen (20 Tage)
  - Hochzins-Aufschlag (FRED)
- Jeder Baustein wird als Rang über 252 Handelstage gewertet. Der Index ist der Durchschnitt.
- Es zählen nur abgeschlossene Handelstage.
- Radar: kompakter Tacho mit Vortag, Woche, Monat und Jahr. Antippen zeigt die Bausteine, den Verlauf über 12 Monate und den Rechenweg.
- Er ersetzt auf dem Radar den KI-Stimmungsbalken. Das ist eine Verhaltensänderung und wartet auf OK.

### Tipp-Archiv (3.1, wartet auf OK zur Veröffentlichung)

| Teil | Technik | Status / Test |
|---|---|---|
| Ablage | `tipps.jsonl` auf dem Branch `archiv`; nur anhängen; jeder Eintrag mit SHA-256-Prüfsumme des vorigen; echte Commits ohne Force-Push | ✅ `tests/test_archiv.py` (12 Prüfungen) |
| Versionen | neu (Version 1 = Original), Update bei geänderter Richtung, Text, Zeitraum, Überzeugung, Stop oder Ziel; Kurs und Likes allein zählen nicht; raus (mit Grund und Ergebnis); „nicht mehr in der Tagesliste“ am Folgetag | ✅ |
| Live-Dienst | `archiv.Ablage.sichern()` nach `tipps_live.zyklus` in jedem Durchgang. Fehler werden nur gemeldet und stören den Dienst nicht. Fehlt der Branch, ist das Archiv aus. `ARCHIV_AKTIV=0` schaltet es ab | ✅ gegen ein lokales Test-Repository |
| Übernahme | `cockpit/archiv_migration.py`: 134 Morgen-Tipps aus dem Git-Verlauf von `desk.json` (voller Text, Commit-Zeit) + `desk_history.json` + heutige `live.json`; Sicherung + `RUECKWEG.md` | ✅ Probelauf: 264 Einträge, 138 Tipps, Kette in Ordnung |
| App | Tipps → „Archiv“: Kopf mit Prüfsummen-Check auf dem Handy, Filter Alle/Offen/Geschlossen, Suche, Liste nach Tagen, Detail mit Original und Verlauf aller Versionen | ✅ `tests/app/archiv_test.js` (9 Prüfungen inkl. Manipulation), Bildschirmfotos 390 px |

**Bekannte Lücken (nicht erfunden, sondern gekennzeichnet):**
- Zwischen-Updates vor dem 22.12.2026 sind nicht überliefert.
- Für übernommene Tipps ist das Ende unbekannt. Sie stehen als „Ende nicht überliefert – zuletzt in der Morgenliste am …“ im Archiv.

**Rückweg:**
- Branch `archiv` löschen und `ARCHIV_AKTIV=0` setzen.
- Bestehende Dateien werden nicht verändert.

### Tests im Repository
- `tests/app/`: jsdom-Tests mit einer Kopie der Daten. Alle Netzwerkzugriffe sind nachgebildet, es wird nichts gesendet. Siehe `tests/app/LIESMICH.md`.
- `tests/test_archiv.py`: Archiv-Logik.

### Vorfall 22.12.2026, 16:38
- Der Push auf `ausbau` hat ein Morgen-Update auf diesem Branch gestartet, weil der Push-Auslöser von `daily.yml` keinen Branch-Filter hatte.
- Der Lauf scheiterte beim Hochladen (`src refspec main does not match any`).
- `main` und die Live-Daten blieben unverändert. Es wurde kein KI-Budget verbraucht, weil das Tageslimit schon erreicht war.
- Behoben: `daily.yml` startet per Push nur noch auf `main`.

### Radar-Entwurf Hell & Dunkel (wartet auf OK)
- **Reihenfolge laut Prompt:**
  1. Begrüßung mit Morning Briefing
  2. Depot/Watchlist (**DEMO**, erfundene Stückzahlen, echte Kurse)
  3. Jetzt wichtig (mit Warnstufen)
  4. Markt: Marktwetter, S&P 500 mit Vorjahr, Angst & Gier
  5. Kacheln, Tipps, Reddit, Insider, Lage
- **Design:**
  - Schrift Archivo (selbst gehostet, `fonts/archivo.woff2`, OFL)
  - Hell: kühles Graublau. Dunkel: Nachtblau. Dazu Tintenblau und Signalorange; Rot und Grün nur für Kurse.
  - Folgt automatisch der iPhone-Einstellung.
  - Kein Glas-Effekt, keine Schatten, keine Leuchteffekte.
- **Warnstufen** (nur Anzeige, Push-Regeln unverändert), jeweils mit Symbol und Wort:
  - Information
  - Beobachten
  - Warnung
  - Kritisch
- **Marktwetter (Isobaren):**
  - Druck je Markt = Tagesveränderung ÷ σ20, begrenzt auf ±3; bei US-Zinsen umgekehrt.
  - Fläche: Gauß-Gewicht (Reichweite 55 von 340), läuft weit weg gegen 0. Das ersetzt das im Plan vorgeschlagene 1/d², weil das nur Ringe um die Punkte ergab.
  - Linienabstand = 0,5 × 16 ÷ VIX, begrenzt auf 0,3 bis 0,8.
  - Nervosität = 50 % VIX-Rang (1 Jahr) + 30 % Rang der S&P-Schwankung (20 Tage) + 20 % Anteil fallender Big Player.
  - σ20 kommt aus `angst_gier.py` (`sigma20` in `angstgier.json`).
- **Bekannt:**
  - Auf den anderen Seiten ist der Hellmodus noch nicht angepasst. Das ist der Schritt „Design auf den anderen Seiten“.
  - Bis dahin darf der Hellmodus nicht live gehen.

### Weitere Funktionen (Branch `ausbau`, alle getestet, noch nicht veröffentlicht)

| Funktion | Technik | Datenschutz | Test |
|---|---|---|---|
| Depot & Watchlist (3.3) | `localStorage` je Person (`ck.depot.<person>`). Nur die Ticker gehen verschlüsselt an den Live-Dienst (`pv`), damit er Kurse holt (`kurse(extra)`). Teilen nur ausdrücklich als Chat-Anhang (Anteile, keine Beträge). | Stück und Einstand verlassen das Handy nie. | ausbau_test |
| Eigene Alarme (3.5) | `cockpit/alarme.py`: über/unter/Tag ±%, einmalig, nachts keine Auslösung. Push über `push_alle` nur an diese Person. Gespeichert Fernet-verschlüsselt in `state.privat`, öffentlich nur zufällige IDs. | ✅ | test_spiel_alarme, ausbau_test |
| Spielgeld-Duell (3.4) | `cockpit/spiel.py`: 10.000 €, 1 € + 0,1 % Spread, Long/Short ohne Kredit. Preis kommt vom Live-Dienst; ist die Börse zu, wartet die Order. Order verschlüsselt über ntfy; `live.json → spiel`. | Spielgeld, öffentlich lesbar | test_spiel_alarme, ausbau_test |
| Risiko-Rechner (3.6) | Tipps → Risiko; aus dem Tipp vorbelegt | – | ausbau_test |
| Langzeit-Bilanz (3.2) | `cockpit/bilanz.py` (Morgen-Build) aus dem Archiv und Yahoo-Tageskursen. Die App rechnet Kosten ab, gruppiert nach Zeitraum, Strategie, Aktie und Signaltyp, warnt bei wenig Daten und nennt die Annahmen. | – | ausbau_test |
| Meldungs-Archiv | `meldungen.jsonl` im Branch `archiv`, Grundlage für „Trat die erwartete Reaktion ein?“ | – | test_archiv |
| Kalender (3.7) | `cockpit/kalender.py`: Fed, EZB (offizielle Kalender), US-CPI (FRED, braucht Key), Quartalszahlen und Dividenden (Yahoo). Märkte → Kalender mit Filtern. | – | ausbau_test |
| Globale Suche (3.8) | Lupe im Kopf: Aktien, Tipps, Signale, Märkte, Termine, Depot, Archiv, Funktionen | – | ausbau_test |
| Vorjahresvergleich (3.9) | Kacheln (`vorjahr_wert`), S&P-Block, Angst & Gier, Tipp-Detail. „keine Daten“, wenn nichts vorhanden ist. | – | ausbau_test |
| Datenstatus (3.10) | Radar unten: jede Quelle mit Stand und aktuell/verzögert/veraltet | – | ausbau_test |
| Ideen-Zentrale (4) | Tipps → Ideen: aus vorhandenen Daten, kein zweiter Speicher. Aktionen „+ Liste“ und „Spielgeld“. | – | ausbau_test |
| Darstellung | Automatisch/Hell/Dunkel (`data-theme`), alle Seiten ohne feste Dunkelfarben, keine farbigen Kartenstreifen, Richtung ohne Rot/Grün | – | Bildschirmfotos aller Ansichten hell und dunkel |

**Unverändert geprüft:**
- Scriptable-Widget: alle 6 Größen mit den neuen Live-Daten.
- Push-Anmeldung, Chat-Verschlüsselung, Schlüsselverwaltung.
- In `meldungen.anmeldungen_lesen` sind nur neue Nachrichtenarten vor der Abmelde-Logik dazugekommen.

**Veröffentlichen (wartet auf OK):**
1. Branch `archiv` aus `archiv_migration.py` anlegen.
2. `ausbau` nach `main` bringen. Dabei starten der Live-Dienst und das Morgen-Update je einmal, weil `run_cloud.sh` geändert ist.

**Rückweg:** Revert des Merge-Commits auf `main` und Branch `archiv` löschen.

### Nachträge vom 23.12.2026 (nach Wünschen von Simon)

| Änderung | Details | Test |
|---|---|---|
| Name **Kursfalke** | Titel, Home-Bildschirm-Name, Push-Texte, Chat-Push, Widget-Überschrift und -Anleitung. Der unsichtbare Kennzeichner „Markt-Cockpit“ im Widget-Code bleibt, damit installierte Widgets sich weiter selbst aktualisieren. | Widget-Nachbau, 6 Größen |
| Logo | Wanderfalke, flach gezeichnet (`cockpit/logo.py`) nach einem Foto von Sumeet Moghe, Wikimedia Commons, CC BY-SA 4.0. Die Namensnennung steht in der Hilfe. | Sichtprüfung 512/180/60 px |
| Hell/Dunkel | Folgt immer der Einstellung des Handys. Kein Umschalter, eine gespeicherte Wahl wird gelöscht, `theme-color` gibt es je Modus. | ausbau_test |
| Radar gekürzt | Begrüßung/Briefing, Depot, Jetzt wichtig, Markt, Tipps. Reddit und Insider stehen unter Signale, die Lage unter Märkte → Heute, Widget/Hilfe/Datenstatus im Profil-Menü. Nichts wurde gelöscht. | app_test, insider_test |
| Kalender | Quartalszahlen aller US-gelisteten Aktien für 90 Tage (Yahoo-Kalender, `kalender_alle.json`, lädt bei Bedarf), Suche, Börsenfeiertage NYSE/Xetra, Optionsverfall (Feiertag → Vortag), Splits (bekannte Werte oder ab 2 Mrd. $), FRED: Arbeitsmarkt/BIP/PCE (nur wenn der Name der Veröffentlichung passt). Zeitpunkt nur „vor/nach Börse“, nie erfunden. Grenze: rein europäische Werte ohne US-Notiz nur aus den App-Listen und dem Depot. Nasdaq blockt Abrufe. | ausbau_test (5 Kalender-Prüfungen) |
| Runterziehen = aktualisieren | Normales Federn (bis ca. 70 px) bleibt ohne Wirkung, ab ca. 150 px wird aktualisiert. Lädt nur `version.json`, `live.json` und den Krypto-Kurs. Keine KI. | ausbau_test (5 Prüfungen) |
| FRED im Morgen-Build | `daily.yml` reicht `FRED_API_KEY` weiter (Commit mit `[skip ci]`). | – |
| Private Listen abgesichert | Ein Lesefehler stört Push nie, die Liste des anderen wird nie überschrieben. | test_privat_schutz |

**Offen:** Test auf dem echten iPhone (Runterziehen, Statusleiste, Depot, Spielgeld, Alarm).

### Übersichtlichkeit und Feinschliff (23.12.2026, nach Prüfung im iPhone-Format)

| Änderung | Details | Test |
|---|---|---|
| Keine Nachricht doppelt | „Das Wichtigste“ und „Themen“ zusammengeführt: gleiche Quelle = gleiches Thema. Die wichtigen Themen stehen oben in Themen mit der Marke „Heute wichtig“, unter Heute bleibt nur ein Verweis. Nachrichten, die schon in einem Thema stecken, fallen aus der Nachrichtenliste. Die Tageslage unter Heute verweist auf das Morning Briefing, statt es zu wiederholen. | ausbau_test (4 Prüfungen) |
| Tipps in vier Bereichen | Heute · Ideen (Übersicht, Scanner, Top 50) · Verlauf (Archiv, Bilanz) · Werkzeuge (Risiko-Rechner, Hebel-Rechner, Duell). Vorher acht Reiter, die teils nicht sichtbar waren. Keine Funktion wurde entfernt. | ausbau_test (5 Prüfungen) |
| Werkzeuge leichter zu finden | Im Profil-Menü: Depot & Watchlist, Alarme, Rechner, Duell. An jeder Aktie: „Alarm setzen“ (Ticker vorausgefüllt), „Risiko berechnen“, „Im Duell handeln“. | ausbau_test |
| Klartext | Score → Bewertung, ATR → Schwankung pro Tag, 200T → Trend (Erklärung unter der Liste), 1M/3M → 1 Mon./3 Monate, „Eindecken“ erklärt. | Sichtprüfung |
| Lesbarkeit hell | Feste helle Textfarben durch Variablen ersetzt. Aktive Filter: Schrift in Hintergrundfarbe. EIL, SEC-Meldung, Abwarten und Angst & Gier kräftiger. | Kontrastmessung aller 32 Ansichten, hell und dunkel |
| Designregeln | Farbige Kartenstreifen entfernt. Rot/Grün nur noch für Kurse: Insider-Chefkauf, Scanner und „verschärft sich“ in Tintenblau oder Orange. | Sichtprüfung |
| Vorjahr immer sichtbar | Nicht mehr eingeklappt (Themen). | ausbau_test |
| Sonstiges | Risiko-Rechner mit Feldbeschriftungen, Bilanz-Tabellen in Pp., Duell-Feldtext gekürzt, Push-Karte bei „an“ einzeilig (Schalter unverändert), Briefing-Schlagzeile ab dem nächsten Morgen-Update auf Deutsch (`gen_desk.py`). | – |

### Kalender wie im iPhone (23.12.2026)

| Änderung | Details | Test |
|---|---|---|
| Monatsansicht | Raster Mo–So wie im Apple Kalender, heute in Orange, Punkt unter Tagen mit Terminen (orange = eigener Wert), Monat blättern, Tag antippen → Liste beginnt an diesem Tag. Filter und Suche wie bisher. | ausbau_test (4 Prüfungen) |
| Abo-Kalender | `kalender.py` schreibt jeden Morgen `kalender.ics` (RFC 5545, mit Erinnerung am Vortag um 9 Uhr). Enthält Zinsentscheide, US-Daten, Quartalszahlen der Firmen aus der App, Börsenfeiertage und großen Verfall, aber keine Dividenden, Splits oder Depots (der Kalender ist öffentlich). Abonnieren per `webcal://…/kalender.ics`. Eine leere Datei überschreibt nie eine alte. `python kalender.py --nur-ics` baut die Datei aus der vorhandenen `kalender.json` neu. | icalendar-Parser: 78 Termine gültig, Zeilen ≤ 75 Bytes |
| „+ Kalender“ | Für Termine eigener Werte (Depot, Watchlist, Tipps), die nicht im Abo stehen: eine Kalenderdatei, die nur auf dem Handy erzeugt wird. Es wird nichts gesendet. | ausbau_test (2 Prüfungen) |
| Offen | Abo und „+ Kalender“ auf dem echten iPhone testen (Home-Bildschirm-App öffnet webcal-/Kalender-Links über iOS). | – |

### Umzug auf ein neues Home-Bildschirm-Symbol (23.12.2026)

| Änderung | Details | Test |
|---|---|---|
| Umzugs-Code | Profil-Menü → „Umzug auf neues Symbol“. Die alte App kopiert einen Code mit Chat-Code, Profilbildern, Depot, Watchlist, Alarmen, Bewertungen und Einstellungen, die neue App fügt ihn ein. Alles bleibt auf dem Handy, nichts wird gesendet. Push-Anmeldung, Geräte-Kennung und offene Spielgeld-Orders ziehen nicht mit (Push wird in der neuen App einmal eingeschaltet). Ein neues Symbol bietet den Umzug beim ersten Start an. Ein falscher Code überschreibt nichts. | ausbau_test (7 Prüfungen) |

## Briefkasten für Nachrichten vom Handy (23.12.2026)
- Anlass: ntfy.sh weist seit Dez. 2026 jede Nachricht ab, die direkt aus einer Webseite kommt (403 „blocked“, egal welche Seite). Betroffen waren Push-Anmeldung, Tipp-Bewertungen, Duell-Orders, private Alarme und Chat-Senden.
- Lösung: eigener Briefkasten als kostenloser Cloudflare Worker (`briefkasten/worker.js`, Adresse https://kursfalke-briefkasten.kursfalke-50e21d.workers.dev). Die App schickt ihre unverändert verschlüsselten Nachrichten dorthin, der Briefkasten reicht sie vom Server aus an dieselben ntfy-Eingänge weiter (`/` → Anmeldungen, `/chat` → Chat). Bei „zu viele Anfragen“ (429) versucht er es bis zu sechsmal.
- Unverändert: Verschlüsselung, Schlüssel, Live-Dienst, Lesen des Chats, Push-Versand über Apple.
- Schutz: nur Anfragen von der Kursfalke-Seite, nur verschlüsselte Felder (Klartext, Zusatzfelder, fremde Ziele werden abgewiesen), feste Ziele, Größengrenze. Der Briefkasten kann nichts entschlüsseln.
- Ändern/neu hochladen: `cd briefkasten && npx wrangler deploy` (Cloudflare-Login nötig). Test: `node briefkasten/test.mjs`.
- Die Adresse steht zusätzlich in der Sicherheitsregel der Seite (Content-Security-Policy, connect-src) – sonst verwirft Safari die Anfrage mit „Load failed“. Geprüft in echtem WebKit, nicht nur jsdom.
- Rückweg: in app_template.html `BRIEFKASTEN = ""` setzen → App schickt wieder direkt an ntfy.sh.
- Push-Fehlermeldung nennt jetzt Schritt und Grund (z. B. „Senden an den Live-Dienst – TypeError: Load failed“) und bleibt in der Push-Karte sichtbar.

## Spielgeld: Mein Depot wie in einer Broker-App + Duell + Sofort-Orders (23.12.2026)
- Tipps → Werkzeuge → **Spielgeld** (vorher „Duell“), oben umschaltbar **Mein Depot | Duell**; die Wahl bleibt gespeichert.
- **Mein Depot:** großer Depotwert, Gewinn/Verlust seit Start (€ und %), Veränderung heute, eigene Verlaufskurve mit Startgeld-Linie, Verfügbar / Investiert / Startgeld, Knöpfe Kaufen und Short, offene Orders, Positionen (Name, Stück, Wert, G/V in € und %), „Meine Orders“.
- **Position antippen:** Wert, G/V seit Kauf, Stück, Einstand, aktueller Kurs (mit Datum, wenn nicht von heute), Anteil am Depot, Nachkaufen/Verkaufen (bei Short: Short erhöhen/Eindecken), Zur Aktie.
- **Order-Fenster:** Kaufen/Verkaufen/Short/Eindecken, Betrag in € oder Stück, geschätzter Kurs in € inkl. Spread (bei $-Werten auch in $), Stück bzw. Volumen, Gebühr, Gesamt/Gutschrift, Verfügbar bzw. Bestand, „Ganze Position“. Aus Aktien-Fenster, Depot und Tipps direkt aufrufbar („Mit Spielgeld handeln“).
- **Duell:** beide Konten, wer führt und mit welchem Abstand, gemeinsame Kurve, beide Depots, wartende Orders, letzte Orders beider.
- **Sofort-Orders:** Der Live-Dienst schaut zwischen den 5-Minuten-Durchgängen alle 15 Sekunden in den Eingang (gleiche Verarbeitung wie bisher, `meldungen.eingang_schnell`), holt für bestellte Werte einen frischen Kurs (`spiel.sofort`, Yahoo wie bisher) und veröffentlicht sofort. Die App fragt nach dem Senden alle 10 Sekunden nach (höchstens 3 Minuten) und meldet „Kauf ausgeführt: … zu … €“ bzw. „wartet“/„abgelehnt“.
- Unverändert: Regeln (10.000 € Start, 1 € Gebühr, 0,1 % Spread, kein Kredit, Short bis Depotwert), Handelszeiten (Xetra 9–17:30, USA 15:30–22 Uhr, Krypto immer), Ausführung nur zum Kurs des Live-Dienstes.
- Tests: tests/test_spiel_alarme.py (+5 Sofort), tests/test_eingang_schnell.py (neu), ausbau_test (Depot, Position, Order-Fenster, Duell-Ansicht).

## Frühsignal ab +5 % und aufgeräumte Signale (23.12.2026)
- **Frühsignal** (Wunsch Simon nach Almonty): Steigt eine Aktie ab 1 Mrd. Börsenwert (USA/Deutschland, Markt-Scanner) oder einer unserer Werte um **5 %**, kommt sofort eine Meldung „Frühsignal: …“ mit Auslöser und bewusst spekulativem Tipp (Einstieg, Stopp, Kursziel-Idee, Risiko). Vorher kam eine Meldung erst bei 7–20 % je nach Größe. Nur aufwärts; fallende Werte wie bisher (unsere Werte ab −6 %).
- Dazu: wie viele Tage in Folge gestiegen, Veränderung in 5 Handelstagen (Yahoo-Tageskurse).
- **Auslöser finden:** Hat Yahoo in 40 Stunden keine Schlagzeile, sucht der Dienst per Google News (RSS, kostenlos) nach dem Firmennamen in den letzten 3 Tagen – der Auslöser ist oft 1–3 Tage alt (Almonty: Sangdong-Meldung vom Montag).
- **Grenzen gegen Zumüllen:** höchstens 6 Frühsignale am Tag, jeder Wert einmal; eigenes KI-Kontingent (8 Aufrufe) und eigenes Push-Kontingent (4) über die bisherigen Tageslimits hinaus. Größere Sprünge desselben Werts später wie bisher als Kurssprung.
- In der App: Etikett „Frühsignal“, Serie unter dem Kurs, Tipp gleich aufgeklappt, Filter „Kurssprünge“ enthält Frühsignale.
- **Signale aufgeräumt:** Die App zeigt nur die letzten 36 Stunden und je Aktie und Art nur die neueste Meldung; ein Hinweis nennt die Zahl der ausgeblendeten. Gilt für Signale, Radar und die Ideen-Übersicht. Gespeichert bleibt alles (Live-Dienst, Bilanz). Tipps: geschlossene Tipps waren schon aus der Liste raus („Raus heute“, nur der laufende Tag).
- Fehler behoben: aufgeklappter Meldungstext („Was passiert ist & mein Tipp“) war im hellen Modus fast unsichtbar (feste Dunkelmodus-Farbe).
- Tests: tests/test_fruehsignal.py (11), tests/app/frueh_test.js (6).

## Vorschläge beim Tippen (23.12.2026)
- In jedem Feld für Aktien (Spielgeld-Order, Depot, Watchlist, Alarme) erscheinen beim Tippen Vorschläge mit Name, Ticker, Börse/Branche und Tagesveränderung: zuerst bekannte Werte (Aktien der App, Indizes/Krypto, eigenes Depot/Watchlist, Tipps), dann die Yahoo-Symbolsuche für alle anderen Aktien, ETFs und Kryptos. Antippen setzt den richtigen Ticker.
- Die große Suche zeigt zusätzlich „Weitere Aktien (Yahoo)“; Antippen öffnet ein Fenster mit Auf die Watchlist / Ins Depot / Mit Spielgeld handeln / Alarm setzen.
- Yahoo erlaubt keine Abfragen aus Webseiten → Suche über den Briefkasten (`GET /suche?q=`, nur für die Kursfalke-Seite, 6 Stunden zwischengespeichert, nur lesen; Regionalbörsen werden zugunsten von Xetra ausgeblendet, kein OTC).
- Order-Fenster warnt, wenn ein frei getippter Name kein bekannter Ticker ist (Anlass: Order „AMAZON“ statt AMZN blieb mit „kein Kurs“ hängen).
- Tests: tests/app/vorschlag_test.js (10), briefkasten/test.mjs (+4).
- Wartende Spielgeld-Orders lassen sich unter Mein Depot → Offene Orders **zurückziehen** (Order `art: "storno"` mit `ziel` = Order-ID; nur die eigene, nur solange sie wartet; kostet nichts; im Protokoll „zurückgezogen“). Antwortet der Live-Dienst nicht (z. B. alte Version), wird der Knopf nach 15 Minuten wieder angeboten.

## Fehlerbehebungen 23.12.2026 (abends)
- Filterleisten (Signale, Kalender, Ideen-Zentrale) sprangen beim Antippen eines Filters an den Anfang zurück: `chipsHalten()` (in `fill` und `renderMeldungen`) behält die seitliche Scrollposition. In WebKit geprüft: vorher 325 → 0, jetzt 325 → 325.
- Etiketten „Reddit“ und „Investoren“ im hellen Modus kaum lesbar (Kontrast 2,0) → eigene dunklere Farben `--buzz`/`--fonds` im hellen Modus.
- Trade-Republic-Filter geprüft und verworfen: Name-Suche bei Lang & Schwarz erkennt IBM, JPMorgan, ExxonMobil u. a. nicht → würde echte Meldungen wegfiltern; Meldungen bleiben vollständig.
- Meldungsnamen: Wird ein Name durch das Kürzen zu einem einzigen kurzen Wort (≤ 6 Zeichen, z. B. „City“ aus City Therapeutics, „Hub“ aus Hub Group), bleibt der Name ohne Rechtsform stehen – sonst ist die Aktie in einer Broker-App nicht auffindbar.
- Trade-Republic-Hinweis (24.12.2026): Meldungen zu US-Werten unter 10 Mrd. Börsenwert, die bei Lang & Schwarz (Handelspartner von Trade Republic) unter ihrem Namen nicht zu finden sind, tragen „ⓘ Bei Trade Republic vermutlich nicht handelbar“ (Feld `tr: false`). Nur Hinweis, nichts wird weggelassen; deutsche/europäische Kürzel und große Werte nie; Netzfehler → kein Hinweis; Ergebnis je Aktie in `state.tr_cache`; höchstens 6 neue Abfragen pro Durchgang. Abgleich: die ersten beiden Namensteile (L&S-Kürzungen wie „MED.“ erlaubt, Akzente/Rechtsformen ignoriert). Test: tests/test_tr_hinweis.py; mit echter L&S-Suche an 46 Werten geprüft (z. B. TOP Financial, City Therapeutics → Hinweis; Almonty, Hub Group, Trump Media, Abivax → kein Hinweis).
- App-Tests verschieben die Meldungszeiten der Testdaten auf „jetzt“ (sonst fallen sie nach 36 h aus der Signale-Ansicht).

## Chart & Analyse (25.12.2026)
- Bei jeder Aktie ein Chart-Werkzeug im Stil von TradingView: Reiter „Chart“ im Aktienprofil, „Chart ›“ in Signalen, „Chart & Analyse ›“ bei Tipps, „Chart“ bei Spielgeld-Positionen, „Chart & Analyse“ für Aktien aus der Yahoo-Suche.
- Kerzen oder Linie, Zeiträume 1T (5-Min.), 5T (15-Min.), 1M (Stunden), 6M/1J (Tage), 5J (Wochen); wischen = verschieben, zwei Finger/± = zoomen, gedrückt halten = Fadenkreuz mit Eröffnung/Hoch/Tief/Volumen; Vollbild (oben rechts ✕ zum Schließen, bleibt beim Scrollen sichtbar; Esc am Rechner). Ø20/Ø50/Ø200, Volumen, RSI 14 zuschaltbar (Einstellungen gemerkt).
- Zeichnen: Trendlinie (mit gestrichelter Verlängerung), waagerechte Linie, Fibonacci; antippen = auswählen, ziehen = verschieben, „Löschen“/„Alle weg“. Gespeichert je Person nur im Handy (`ck.zeichnung.<Personenschlüssel>`), wird nirgends gesendet. Zeichnungen hängen an Zeit+Kurs und gelten so in allen Zeiträumen.
- Immer ein Vorschlag (Chart-Analyse im Handy, `chartAnalyse()`, aus 1 Jahr Tageskerzen, nur echte Daten): Trend (Ø50/Ø200 bzw. Ø20/Ø50), Unterstützungen/Widerstände (gebündelte Wendepunkte), Trendlinie (letzte steigende Tiefs/fallende Hochs, seither nicht gebrochen), Muster (Ausbruch/Bruch 20-Tage-Hoch/-Tief mit Volumen, Golden/Death Cross, Doppeltop/-boden, Engulfing, Hammer, Sternschnuppe, Doji, überkauft/überverkauft, weit über Ø200) und eine Idee Long/Short/Abwarten mit Einstieg, Stopp (unter Unterstützung/Trendlinie bzw. über Widerstand, mind. 1 ATR), Ziel (nächster Widerstand mit Chance/Risiko ≥ 1,5) – sonst „Abwarten“ mit Grund und Bedingung. Im Chart gestrichelt (Unterstützung tintenblau, Widerstand/Stopp orange), Beschriftungen überlappungsfrei. „Linien übernehmen“ macht sie zu eigenen Zeichnungen.
- Daten: Briefkasten `GET /chart?s=&r=` (nur Kursfalke-Seite, nur lesen, Yahoo-Chartdaten verkleinert, Lücken weggelassen, Zwischenspeicher 1–60 Min.). Kopf zeigt „Stand … · Kurse können verzögert sein“. Ohne Datendienst: Wochenkurse aus der App als Linie, klar beschriftet, Vorschlag aus Wochenkursen.
- Tests: tests/app/chart_analyse_test.js (14, echte Kerzen in tests/app/daten/chart), tests/app/chart_test.js (22), briefkasten/test.mjs (+5); WebKit: Zeichnen, Verschieben, Wischen, Zoomen, Fadenkreuz, Vollbild, hell/dunkel.
- Rückweg: Reiter/Knöpfe entfernen bzw. Briefkasten-Route `/chart` löschen – ohne Route zeigt die App nur Wochenkurse.
- Suche „Zuletzt gesucht“ (25.12.2026): Bei leerem Suchfeld stehen die zuletzt angetippten Aktien (aus Aktien & Themen, Tipps, Depot/Watchlist, Yahoo-Treffern), neueste zuerst, höchstens 10, mit Tagesveränderung und Zeitpunkt; antippen öffnet die Aktie, ✕ entfernt einen Eintrag, „Verlauf löschen“ alle. Je Person nur im Handy (`ck.suchverlauf.<Personenschlüssel>`), wird nicht gesendet.
