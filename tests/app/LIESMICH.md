# App-Tests

Laufen nur lokal, mit einer Kopie der Daten (`daten/`). Jeder Netzwerkzugriff ist nachgebildet: es wird nichts gesendet
(keine Pushs, keine Likes, kein Chat), Live-Daten werden nicht verändert.

    cd tests/app && npm install
    COCKPIT_SITE=/tmp/cockpit-test python3 ../../cockpit/render_site.py
    node app_test.js /tmp/cockpit-test/index.html        # 31 Prüfungen: alle Reiter, Fenster, Filter, alte Links
    node insider_test.js /tmp/cockpit-test/index.html    # Insider, Investoren, Widget-Fenster
    node archiv_test.js /tmp/cockpit-test/index.html     # Tipp-Archiv inkl. Manipulations-Erkennung
    python3 ../test_archiv.py                            # Archiv-Logik (Prüfsummen, Versionen, Schließen)

Am Ende jeder Ausgabe steht „gesendet: 0“ – sonst ist etwas falsch.
