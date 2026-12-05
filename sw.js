const C = "cockpit-202612050525";
self.addEventListener("install", (e) => { self.skipWaiting(); });
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) =>
  Promise.all(ks.filter((k) => k !== C).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  const shell = e.request.mode === "navigate" || /\.(png|webmanifest)$/.test(u.pathname);
  e.respondWith(fetch(e.request, { cache: "no-store" }).then((r) => {
    if (shell && r.ok) { const copy = r.clone(); caches.open(C).then((c) => c.put(e.request.mode === "navigate" ? "./" : e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request.mode === "navigate" ? "./" : e.request).then((r) => r || caches.match("./"))));
});
