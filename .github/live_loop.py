"""Dauerlauf für Live-Kurse (GitHub Actions).

GitHub startet zeitgesteuerte Läufe oft mit großer Verspätung. Deshalb läuft dieses Skript knapp 6 Stunden am Stück,
holt alle 5 Minuten (nachts/am Wochenende alle 30) die Kurse und schreibt live.json auf den Zweig „live“
(immer nur ein Commit – keine wachsende Historie, kein Neuaufbau der Seite). Am Ende startet es den nächsten Lauf.
Außerdem stößt es das Morgen-Update pünktlich ab 04:10 Uhr deutscher Zeit an.
"""
import json, os, subprocess, sys, time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import yfinance as yf

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cockpit"))
import meldungen  # noqa: E402  Markt-Scanner, Übernahme-Radar, Push
import tipps_live  # noqa: E402  Tipps über den Tag, Bewertungen
import chat_live  # noqa: E402  Chat zwischen Simon und Max (Ende-zu-Ende verschlüsselt, Archiv)
import radar  # noqa: E402  Schnell-Radar: SEC, Pressemitteilungen, Reddit – jede Minute
import archiv  # noqa: E402  Tipp-Archiv: unveränderlich, versioniert (Branch „archiv“)
import spiel  # noqa: E402  Spielgeld-Duell
import alarme  # noqa: E402  eigene Alarme

REPO = os.environ["GITHUB_REPOSITORY"]
TOKEN = os.environ["GITHUB_TOKEN"]
BERLIN = ZoneInfo("Europe/Berlin")
LAUFZEIT = 340 * 60  # Sekunden; das Job-Limit von GitHub liegt bei 6 Stunden
LIVE_DIR = "/tmp/live"
START = time.time()


def sh(*cmd, cwd=None, check=False):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"{cmd[0]} {cmd[1] if len(cmd) > 1 else ''}: {r.stderr.strip()[:200]}")
    return r


def kurse(extra=()):
    with open("tickers.json", encoding="utf-8") as f:
        T = json.load(f)
    T = T + [t for t in extra if t not in T][:80]  # zusätzlich: Werte aus Depots/Watchlists/Alarmen und Spielgeld
    q = kurse_fuer(T)
    return {"stand": datetime.now(timezone.utc).isoformat(timespec="seconds"), "anzahl": len(q), "q": q}, len(T)


def kurse_fuer(T):
    """Tageskurse wie bisher: [letzter Kurs, % zum Vortag, Datum, Vortag]."""
    df = yf.download(T, period="5d", interval="1d", group_by="ticker", threads=True, progress=False, auto_adjust=False)
    q = {}
    for t in T:
        try:
            c = df[t]["Close"].dropna()
        except KeyError:
            continue
        if len(c) < 2:
            continue
        last, prev = float(c.iloc[-1]), float(c.iloc[-2])
        q[t] = [round(last, 6), round((last / prev - 1) * 100, 4), c.index[-1].strftime("%Y-%m-%d"), round(prev, 6)]
    return q


def zustand_laden():
    """Letzte live.json und den internen Zustand vom Zweig „live“ holen (überlebt so den Neustart alle 5,7 Stunden)."""
    url = f"https://x-access-token:{TOKEN}@github.com/{REPO}.git"
    if sh("git", "clone", "-q", "--depth", "1", "-b", "live", url, LIVE_DIR).returncode == 0:
        sh("git", "config", "user.name", "markt-cockpit", cwd=LIVE_DIR)
        sh("git", "config", "user.email", "markt-cockpit@users.noreply.github.com", cwd=LIVE_DIR)
    out = []
    for n in ("live.json", "state.json", "chat.json"):
        try:
            with open(os.path.join(LIVE_DIR, n), encoding="utf-8") as f:
                out.append(json.load(f))
        except Exception:
            out.append({})
    return out


def veroeffentlichen(data, state, chat):
    """live.json (öffentlich, liest die App) und state.json (intern) als einzigen Commit auf den Zweig „live“ schieben."""
    if not os.path.isdir(os.path.join(LIVE_DIR, ".git")):
        os.makedirs(LIVE_DIR, exist_ok=True)
        sh("git", "init", "-q", cwd=LIVE_DIR, check=True)
        sh("git", "config", "user.name", "markt-cockpit", cwd=LIVE_DIR)
        sh("git", "config", "user.email", "markt-cockpit@users.noreply.github.com", cwd=LIVE_DIR)
        sh("git", "remote", "add", "origin", f"https://x-access-token:{TOKEN}@github.com/{REPO}.git", cwd=LIVE_DIR)
        sh("git", "checkout", "-q", "--orphan", "live", cwd=LIVE_DIR)
    with open(os.path.join(LIVE_DIR, "live.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    with open(os.path.join(LIVE_DIR, "state.json"), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in state.items() if not k.startswith("_")}, f)
    with open(os.path.join(LIVE_DIR, "chat.json"), "w", encoding="utf-8") as f:
        json.dump(chat, f, ensure_ascii=False)
    sh("git", "add", "live.json", "state.json", "chat.json", cwd=LIVE_DIR, check=True)
    hat_commit = sh("git", "rev-parse", "--verify", "-q", "HEAD", cwd=LIVE_DIR).returncode == 0
    sh("git", "commit", "-q", *(["--amend"] if hat_commit else []), "-m", "Live-Kurse", cwd=LIVE_DIR, check=True)
    sh("git", "push", "-q", "-f", "origin", "HEAD:live", cwd=LIVE_DIR, check=True)


def morgen_update(jetzt):
    """Ab 04:10 Uhr das Morgen-Update starten, wenn es heute noch nicht lief und gerade keines läuft."""
    if not (4 * 60 + 10 <= jetzt.hour * 60 + jetzt.minute < 12 * 60):
        return
    tag = jetzt.strftime("%Y-%m-%d")
    sh("git", "pull", "-q", "--rebase", "origin", "main")
    if os.path.exists(f"cockpit/out/done-{tag}"):
        return
    for status in ("in_progress", "queued", "pending", "waiting", "requested"):
        r = sh("gh", "run", "list", "--workflow", "daily.yml", "--status", status, "--json", "databaseId", "--limit", "1")
        if r.returncode == 0 and r.stdout.strip() not in ("", "[]"):
            return
    r = sh("gh", "workflow", "run", "daily.yml", "-f", "auto=1")
    print(f"{jetzt:%H:%M} Morgen-Update angestoßen: {'ok' if r.returncode == 0 else r.stderr.strip()[:200]}", flush=True)
    time.sleep(90)  # dem neuen Lauf Zeit geben, in der Liste zu erscheinen


def pause(jetzt):
    werktag = jetzt.weekday() < 5
    t = jetzt.hour * 60 + jetzt.minute
    return 300 if werktag and 7 * 60 + 30 <= t <= 22 * 60 + 30 else 1800


alt_live, state, chat = zustand_laden()
ablage = archiv.Ablage(REPO, TOKEN)
fehler = 0
radar_zeit = buzz_zeit = fonds_zeit = 0.0
while time.time() - START < LAUFZEIT:
    jetzt = datetime.now(BERLIN)
    try:
        morgen_update(jetzt)
    except Exception as e:
        print(f"::warning::Morgen-Update-Prüfung: {str(e)[:200]}", flush=True)
    try:
        sh("git", "pull", "-q", "--rebase", "origin", "main")  # neue Ticker-Liste nach dem Morgen-Update
        data, n = kurse(sorted(set(spiel.ticker(state)) | set(alarme.privat_ticker(state))))
        for k in ("scan", "meldungen", "meldungen_an", "tipps", "buzz", "insider", "fonds"):
            if k in alt_live:
                data[k] = alt_live[k]
        try:
            meldungen.zyklus(datetime.now(BERLIN), data, state, data["q"])
        except Exception as e:
            print(f"::warning::Meldungen: {str(e)[:200]}", flush=True)
        try:
            tipps_live.zyklus(datetime.now(BERLIN), data, state, alt_live, lambda p, an=None: meldungen.push_alle(state, p, an))
        except Exception as e:
            print(f"::warning::Tipps: {str(e)[:200]}", flush=True)
        try:
            spiel.zyklus(datetime.now(BERLIN), data, state)
        except Exception as e:
            print(f"::warning::Spielgeld: {str(e)[:200]}", flush=True)
        try:
            alarme.pruefen(datetime.now(BERLIN), data, state, lambda p, an: meldungen.push_alle(state, p, {an}))
        except Exception as e:
            print(f"::warning::Alarme: {str(e)[:200]}", flush=True)
        try:
            n_arch = ablage.sichern(data.get("tipps"), datetime.now(BERLIN).isoformat(timespec="minutes"), data.get("meldungen"))
            if n_arch:
                print(f"Tipp-Archiv: {n_arch} neue Einträge", flush=True)
        except Exception as e:
            print(f"::warning::Tipp-Archiv: {str(e).replace(TOKEN, '***')[:200]}", flush=True)
        try:
            chat = chat_live.zyklus(chat, state, lambda p, an=None, nachts=False: meldungen.push_alle(state, p, an, nachts))
        except Exception as e:
            print(f"::warning::Chat: {str(e)[:200]}", flush=True)
        if data["anzahl"]:
            veroeffentlichen(data, state, chat)
            alt_live = data
            fehler = 0
        print(f"{jetzt:%a %H:%M} {data['anzahl']} von {n} Kursen", flush=True)
    except Exception as e:
        fehler += 1
        print(f"::warning::Kurse {jetzt:%H:%M}: {str(e)[:200]}", flush=True)
        if fehler >= 6:
            sys.exit(1)
    rest = LAUFZEIT - (time.time() - START)
    if rest <= 0:
        break
    # Bis zum nächsten Durchgang: alle 15 Sekunden in den Chat schauen, damit Nachrichten sofort als Mitteilung ankommen
    ende = time.time() + min(pause(datetime.now(BERLIN)), max(1, rest))
    while time.time() < ende:
        time.sleep(min(15, max(0, ende - time.time())))
        if time.time() - radar_zeit >= 60:  # Schnell-Radar: jede Minute, Reddit alle 10 Minuten
            radar_zeit = time.time()
            try:
                mit_buzz = time.time() - buzz_zeit >= 600
                if mit_buzz:
                    buzz_zeit = time.time()
                mit_fonds = time.time() - fonds_zeit >= 1800  # Quartalsdepots großer Investoren: alle 30 Minuten
                if mit_fonds:
                    fonds_zeit = time.time()
                ins_vorher = str((alt_live.get("insider") or {}).get("liste", []))
                neu = radar.zyklus(datetime.now(BERLIN), alt_live, state, lambda p: meldungen.push_alle(state, p), alt_live.get("q"), mit_buzz, mit_fonds)
                ins_neu = str((alt_live.get("insider") or {}).get("liste", [])) != ins_vorher
                if (neu or mit_buzz or mit_fonds or ins_neu) and alt_live.get("q"):
                    veroeffentlichen(alt_live, state, chat)
            except Exception as e:
                print(f"::warning::Radar: {str(e)[:160]}", flush=True)
        try:
            vorher = state.get("chat_seit")
            chat = chat_live.zyklus(chat, state, lambda p, an=None, nachts=False: meldungen.push_alle(state, p, an, nachts))
            if state.get("chat_seit") != vorher and alt_live.get("q"):
                veroeffentlichen(alt_live, state, chat)  # sofort sichern – sonst doppelte Mitteilungen nach Neustart
        except Exception as e:
            print(f"::warning::Chat (zwischendurch): {str(e)[:160]}", flush=True)
        try:  # Spielgeld-Orders sofort: alle 15 s in den Eingang schauen, Order mit frischem Kurs ausführen, gleich veröffentlichen
            seit = state.get("ntfy_seit")
            if meldungen.eingang_schnell(state) and alt_live.get("q"):
                if spiel.sofort(datetime.now(BERLIN), alt_live, state, kurse_fuer):
                    print(f"{datetime.now(BERLIN):%H:%M:%S} Spielgeld-Order sofort ausgeführt", flush=True)
            if state.get("ntfy_seit") != seit and alt_live.get("q"):
                veroeffentlichen(alt_live, state, chat)
        except Exception as e:
            print(f"::warning::Eingang (zwischendurch): {str(e)[:160]}", flush=True)
