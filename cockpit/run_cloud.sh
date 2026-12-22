#!/bin/bash
# Morgen-Update in der Cloud (GitHub Actions): Daten, Analysen, KI-Texte (Regeln: ki.py), Morning Briefing, App bauen, veröffentlichen.
set -uo pipefail
cd "$(dirname "$0")"
DAY="$(date +%F)"
if { [ "${GITHUB_EVENT_NAME:-}" = "schedule" ] || [ -n "${COCKPIT_AUTO:-}" ]; } && [ -f "out/done-$DAY" ]; then echo "Heute schon erledigt"; exit 0; fi

python build_data.py || { echo "::error::build_data fehlgeschlagen"; exit 1; }
python build_info.py || echo "::warning::build_info fehlgeschlagen – alte info.json bleibt"
python angst_gier.py || echo "::warning::Angst & Gier fehlgeschlagen – alter Wert bleibt"
python bilanz.py || echo "::warning::Bilanz fehlgeschlagen – alte bilanz.json bleibt"
python kalender.py || echo "::warning::Kalender fehlgeschlagen – alter Kalender bleibt"
# Zeilenumbrüche/Leerzeichen aus dem Schlüssel entfernen (entstehen beim Kopieren aus dem Terminal)
export CLAUDE_CODE_OAUTH_TOKEN="$(printf %s "${CLAUDE_CODE_OAUTH_TOKEN:-}" | tr -d '[:space:]')"
if [ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]; then
  python gen_texts.py || echo "::warning::KI-Texte fehlgeschlagen"
  python gen_desk.py  || echo "::warning::Desk fehlgeschlagen"
else
  echo "::warning::Kein CLAUDE_CODE_OAUTH_TOKEN – KI-Texte und Tipps bleiben vom letzten Mal"
fi
python render_site.py || exit 1

rm -f out/done-*; touch "out/done-$DAY"
cd ..
git config user.name "markt-cockpit"
git config user.email "markt-cockpit@users.noreply.github.com"
git add -A
git commit -qm "Morgen-Update $DAY" || echo "nichts Neues"
for i in 1 2 3 4; do git pull -q --rebase -X theirs origin main && git push -q origin main && exit 0; git rebase --abort 2>/dev/null; sleep 10; done
echo "::error::Hochladen fehlgeschlagen (git pull/push)"; exit 1
