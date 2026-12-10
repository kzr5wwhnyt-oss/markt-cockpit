const C = "cockpit-202612101345";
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
// Push-Meldungen (Markt-Scanner, Übernahmen, Morning Briefing)
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = { title: "Markt-Cockpit", body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "Markt-Cockpit", { body: d.body || "", icon: "icon-192.png", badge: "icon-192.png", data: { url: d.url || "./" }, tag: d.tag }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "./";
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((cs) => {
    for (const c of cs) { if ("focus" in c) { return c.focus().then((w) => (w || c).navigate ? (w || c).navigate(url) : null).catch(() => self.clients.openWindow(url)); } }
    return self.clients.openWindow(url);
  }));
});
