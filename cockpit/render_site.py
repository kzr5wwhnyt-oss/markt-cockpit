"""Baut die Handy-App (PWA) nach site/: index.html mit eingebetteten Daten, Manifest, Service Worker, Icons."""
import json, os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.getenv("COCKPIT_SITE") or os.path.join(HERE, "site")
os.makedirs(SITE, exist_ok=True)
NAMES = ["markt", "regime", "spx", "signale", "picks", "empfehlung", "news", "termine"]

data = {}
for n in NAMES:
    with open(os.path.join(HERE, "out", f"{n}.json"), encoding="utf-8") as f:
        data[n] = json.load(f)["rows"]
for n in ("info", "texte", "desk", "angstgier", "bilanz", "kalender"):  # Info-Teil (build_info.py) und KI-Texte (gen_texts.py), falls vorhanden
    p = os.path.join(HERE, "out", f"{n}.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            data[n] = json.load(f)
with open(os.path.join(HERE, "desk_profil.json"), encoding="utf-8") as f:
    data["profil"] = {k: v for k, v in json.load(f).items() if k in ("namen", "vollnamen")}
for e in data.get("info", {}).get("entities", []):
    e.pop("beschreibung_en", None)  # nur für die Texterzeugung nötig

now = datetime.now()
built = now.strftime("%d.%m.%Y, %H:%M")
tpl = open(os.path.join(HERE, "app_template.html"), encoding="utf-8").read()
payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
html = tpl.replace("/*__DATA__*/{}", payload).replace("/*__BUILT__*/", built)
with open(os.path.join(SITE, "index.html"), "w", encoding="utf-8") as f:
    f.write(html)

# Kürzel-Liste für die Live-Kurse (GitHub Action) und Versionsnummer für den Aktualisieren-Knopf
tick = set()
info = data.get("info", {})
tick.update(e["ticker"] for e in info.get("entities", []))
tick.update(m["id"] for m in info.get("makro", []) if "Yahoo" in str(m.get("quelle")))
desk = data.get("desk") or {}
tick.update(b["ticker"] for b in desk.get("board", []))
tick.update(x["ticker"] for x in desk.get("tipps", []) + desk.get("geheimtipps", []) + list((desk.get("persoenlich") or {}).values()))
tick.update(x["ticker"] for x in data["signale"] + data["picks"])
if os.path.exists(os.path.join(HERE, "out", "kalender_alle.json")):  # Quartalszahlen aller US-Aktien – lädt die App erst bei Bedarf
    import shutil
    shutil.copyfile(os.path.join(HERE, "out", "kalender_alle.json"), os.path.join(SITE, "kalender_alle.json"))
if os.path.exists(os.path.join(HERE, "out", "kalender.ics")):  # Abo-Kalender fürs iPhone (nur allgemeine Termine)
    import shutil
    shutil.copyfile(os.path.join(HERE, "out", "kalender.ics"), os.path.join(SITE, "kalender.ics"))
with open(os.path.join(SITE, "tickers.json"), "w", encoding="utf-8") as f:
    json.dump(sorted(tick), f)
with open(os.path.join(SITE, "version.json"), "w", encoding="utf-8") as f:
    json.dump({"built": built}, f)

manifest = {
    "name": "Kursfalke", "short_name": "Kursfalke", "lang": "de",
    "start_url": "./", "scope": "./", "display": "standalone", "orientation": "portrait",
    "background_color": "#f6f3ee", "theme_color": "#f6f3ee",
    "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
              {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"},
              {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}],
}
with open(os.path.join(SITE, "manifest.webmanifest"), "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=1)
for v in data["profil"].get("namen", []):  # eigener App-Start je Person (Link ...?p=simon / ?p=max)
    k = v.lower()
    with open(os.path.join(SITE, f"manifest-{k}.webmanifest"), "w", encoding="utf-8") as f:
        json.dump(dict(manifest, name=f"Kursfalke · {v}", short_name="Kursfalke", start_url=f"./?p={k}", id=f"./?p={k}"), f, ensure_ascii=False, indent=1)

# Service Worker: immer zuerst Netz (frische Daten), offline die letzte Version
sw = f"""const C = "cockpit-{now:%Y%m%d%H%M}";
self.addEventListener("install", (e) => {{ self.skipWaiting(); }});
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) =>
  Promise.all(ks.filter((k) => k !== C).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {{
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  const shell = e.request.mode === "navigate" || /\\.(png|webmanifest|woff2)$/.test(u.pathname);
  e.respondWith(fetch(e.request, {{ cache: "no-store" }}).then((r) => {{
    if (shell && r.ok) {{ const copy = r.clone(); caches.open(C).then((c) => c.put(e.request.mode === "navigate" ? "./" : e.request, copy)); }}
    return r;
  }}).catch(() => caches.match(e.request.mode === "navigate" ? "./" : e.request).then((r) => r || caches.match("./"))));
}});
// Push-Meldungen (Markt-Scanner, Übernahmen, Morning Briefing, Chat)
// Chat-Text kommt verschlüsselt; der Schlüssel (aus dem Chat-Code) liegt nur auf dem Handy in IndexedDB.
const KDB = () => new Promise((ok, err) => {{ const r = indexedDB.open("cockpit", 1); r.onupgradeneeded = () => r.result.createObjectStore("k"); r.onsuccess = () => ok(r.result); r.onerror = () => err(r.error); }});
const kGet = (n) => KDB().then((db) => new Promise((ok) => {{ const q = db.transaction("k").objectStore("k").get(n); q.onsuccess = () => ok(q.result || null); q.onerror = () => ok(null); }}));
const b64u = (x) => Uint8Array.from(atob(x.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((x.length + 3) % 4)), (c) => c.charCodeAt(0));
async function chatText(ch) {{
  try {{
    const key = await kGet("chatkey"); if (!key) return null;
    const b = JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({{ name: "AES-GCM", iv: b64u(ch.iv) }}, key, b64u(ch.c))));
    if (b.pf) return null;
    return ((b.ref ? "📎 " + (b.ref.l || "") + (b.t ? " – " : "") : "") + (b.t || "")) || null;
  }} catch (err) {{ return null; }}
}}
self.addEventListener("push", (e) => {{
  let d = {{}};
  try {{ d = e.data ? e.data.json() : {{}}; }} catch (err) {{ d = {{ title: "Kursfalke", body: e.data ? e.data.text() : "" }}; }}
  e.waitUntil((d.chat ? chatText(d.chat) : Promise.resolve(null)).then((txt) =>
    self.registration.showNotification(d.title || "Kursfalke", {{ body: (txt || d.body || "").slice(0, 300), icon: "icon-192.png", badge: "icon-192.png", data: {{ url: d.url || "./" }}, tag: d.tag }})));
}});
self.addEventListener("notificationclick", (e) => {{
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "./";
  e.waitUntil(self.clients.matchAll({{ type: "window", includeUncontrolled: true }}).then((cs) => {{
    for (const c of cs) {{ if ("focus" in c) {{ return c.focus().then((w) => (w || c).navigate ? (w || c).navigate(url) : null).catch(() => self.clients.openWindow(url)); }} }}
    return self.clients.openWindow(url);
  }}));
}});
"""
with open(os.path.join(SITE, "sw.js"), "w", encoding="utf-8") as f:
    f.write(sw)

# Icons (nur einmal erzeugen)
if not os.path.exists(os.path.join(SITE, "icon-512.png")):
    from PIL import Image, ImageDraw
    S = 1024
    img = Image.new("RGB", (S, S), "#1c1b19")
    d = ImageDraw.Draw(img)
    for y in range(S):  # sanfter Verlauf
        t = y / S
        d.line([(0, y), (S, y)], fill=(int(30 + 8 * t), int(29 + 4 * t), int(27 + 2 * t)))
    green, red = (76, 196, 137), (240, 103, 90)
    w = 120
    candles = [(250, 560, 760, 470, 800, red), (450, 380, 620, 300, 680, green), (650, 250, 470, 190, 520, green)]
    for x, top, bot, wt, wb, col in candles:
        d.line([(x, wt), (x, wb)], fill=col, width=18)
        d.rounded_rectangle([x - w // 2, top, x + w // 2, bot], radius=22, fill=col)
    d.line([(180, 820), (420, 640), (580, 700), (850, 330)], fill=(124, 156, 245), width=34, joint="curve")
    for size in (512, 192, 180):
        img.resize((size, size), Image.LANCZOS).save(os.path.join(SITE, f"icon-{size}.png"))

open(os.path.join(SITE, ".nojekyll"), "w").close()
print("site/ gebaut:", built, f"{len(html) // 1024} KB")
