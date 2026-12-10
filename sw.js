const C = "cockpit-202612101424";
self.addEventListener("install", (e) => { self.skipWaiting(); });
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) =>
  Promise.all(ks.filter((k) => k !== C).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  const shell = e.request.mode === "navigate" || /\.(png|webmanifest|woff2)$/.test(u.pathname);
  e.respondWith(fetch(e.request, { cache: "no-store" }).then((r) => {
    if (shell && r.ok) { const copy = r.clone(); caches.open(C).then((c) => c.put(e.request.mode === "navigate" ? "./" : e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request.mode === "navigate" ? "./" : e.request).then((r) => r || caches.match("./"))));
});
// Push-Meldungen (Markt-Scanner, Übernahmen, Morning Briefing, Chat)
// Chat-Text kommt verschlüsselt; der Schlüssel (aus dem Chat-Code) liegt nur auf dem Handy in IndexedDB.
const KDB = () => new Promise((ok, err) => { const r = indexedDB.open("cockpit", 1); r.onupgradeneeded = () => r.result.createObjectStore("k"); r.onsuccess = () => ok(r.result); r.onerror = () => err(r.error); });
const kGet = (n) => KDB().then((db) => new Promise((ok) => { const q = db.transaction("k").objectStore("k").get(n); q.onsuccess = () => ok(q.result || null); q.onerror = () => ok(null); }));
const b64u = (x) => Uint8Array.from(atob(x.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((x.length + 3) % 4)), (c) => c.charCodeAt(0));
async function chatText(ch) {
  try {
    const key = await kGet("chatkey"); if (!key) return null;
    const b = JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64u(ch.iv) }, key, b64u(ch.c))));
    if (b.pf) return null;
    return ((b.ref ? "📎 " + (b.ref.l || "") + (b.t ? " – " : "") : "") + (b.t || "")) || null;
  } catch (err) { return null; }
}
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = { title: "Markt-Cockpit", body: e.data ? e.data.text() : "" }; }
  e.waitUntil((d.chat ? chatText(d.chat) : Promise.resolve(null)).then((txt) =>
    self.registration.showNotification(d.title || "Markt-Cockpit", { body: (txt || d.body || "").slice(0, 300), icon: "icon-192.png", badge: "icon-192.png", data: { url: d.url || "./" }, tag: d.tag })));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "./";
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((cs) => {
    for (const c of cs) { if ("focus" in c) { return c.focus().then((w) => (w || c).navigate ? (w || c).navigate(url) : null).catch(() => self.clients.openWindow(url)); } }
    return self.clients.openWindow(url);
  }));
});
