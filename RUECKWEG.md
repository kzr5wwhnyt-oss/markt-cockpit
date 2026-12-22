# Tipp-Archiv – Übernahme vom 2026-12-22T23:59+01:00

Sicherung (vor der Übernahme kopiert, unverändert):
- sicherung/desk_history.json – bisherige 7-Tage-Bilanz-Grundlage (wird weiter vom Morgen-Build benutzt, nicht verändert)
- sicherung/desk_staende.json – letzter Stand von desk.json je Tag aus dem Git-Verlauf
- sicherung/live.json – live.json zum Zeitpunkt der Übernahme

Rückweg: Die Übernahme ändert keine bestehende Datei. Zum Zurücknehmen genügt es, den Branch „archiv“ zu löschen
(git push origin --delete archiv) und im Live-Dienst ARCHIV_AKTIV auf 0 zu setzen. Die App zeigt dann „Archiv nicht verfügbar“.

Ergebnis: 264 Einträge, Prüfsummen-Kette in Ordnung.
