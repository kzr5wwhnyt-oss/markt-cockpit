// Lokaler Test: echtes ntfy wird NICHT angesprochen (fetch abgefangen).
import w, { pruefen } from "./worker.js";
let weiter = [], fehler = 0;
globalThis.fetch = async (u, o) => { weiter.push({ u, o }); return new Response("{}", { status: 200 }); };
const ok = (b, t) => { console.log((b ? "OK   " : "FEHL ") + t); if (!b) fehler++; };
const O = "https://kzr5wwhnyt-oss.github.io", gut = JSON.stringify({ e: "BAbc_-12", iv: "aXZpdml2aXY", c: "Y2lwaGVydGV4dA" });
const req = (m, body, origin = O) => new Request("https://x.workers.dev/", { method: m, body, headers: origin ? { Origin: origin } : {} });
let r = await w.fetch(req("POST", gut)); ok(r.status === 200 && weiter.length === 1 && weiter[0].o.body === gut && weiter[0].u.endsWith("mc-599f7a47786a111ad2341d48"), "gültige Nachricht wird unverändert an den festen Eingang weitergereicht");
ok(r.headers.get("Access-Control-Allow-Origin") === O, "CORS nur für die Kursfalke-Seite");
r = await w.fetch(req("OPTIONS", null)); ok(r.status === 204 && /POST/.test(r.headers.get("Access-Control-Allow-Methods")), "Vorabfrage des Browsers");
weiter = [];
r = await w.fetch(req("POST", gut, "https://boese.example")); ok(r.status === 403 && !weiter.length, "fremde Webseite abgewiesen");
r = await w.fetch(req("POST", "Hallo Welt, kauf Bitcoin")); ok(r.status === 400 && !weiter.length, "Klartext abgewiesen");
r = await w.fetch(req("POST", JSON.stringify({ e: "a", iv: "b", c: "c", topic: "x" }))); ok(r.status === 400 && !weiter.length, "Zusatzfelder (z. B. anderes Ziel) abgewiesen");
r = await w.fetch(req("POST", JSON.stringify({ e: "a b", iv: "b", c: "c" }))); ok(r.status === 400, "Sonderzeichen abgewiesen");
r = await w.fetch(req("POST", JSON.stringify({ e: "a", iv: "b", c: "c".repeat(13000) }))); ok(r.status === 400 && !weiter.length, "zu groß abgewiesen");
weiter = [];
const req2 = (body, origin = O) => new Request("https://x.workers.dev/chat", { method: "POST", body, headers: { Origin: origin } });
const chat = JSON.stringify({ p: "simon", c: "Y2lwaGVy", iv: "aXZpdml2" }), bild = JSON.stringify({ p: "max", c: "A".repeat(60000), iv: "aXZp", k: "pf" });
r = await w.fetch(req2(chat)); ok(r.status === 200 && weiter[0].u.endsWith("mc-chat-7ff0d61e72ef2498f7b599ed") && weiter[0].o.body === chat, "Chat-Nachricht an den Chat-Eingang, unverändert");
r = await w.fetch(req2(bild)); ok(r.status === 200 && weiter.length === 2, "Profilbild (groß) im Chat geht durch");
r = await w.fetch(req2(JSON.stringify({ p: "simon", t: "Klartext" }))); ok(r.status === 400 && weiter.length === 2, "Chat-Klartext abgewiesen");
r = await w.fetch(req2(chat, "https://boese.example")); ok(r.status === 403, "Chat von fremder Seite abgewiesen");
import { aufbereiten } from "./worker.js";
const roh = [{ symbol: "RHM.DE", longname: "Rheinmetall AG", exchDisp: "XETRA", quoteType: "EQUITY" }, { symbol: "RHM.F", shortname: "RHEINMETALL AG                I", exchDisp: "Frankfurt", quoteType: "EQUITY" },
  { symbol: "RNMBY", shortname: "Rheinmetall AG", exchDisp: "OTC-Märkte", quoteType: "EQUITY" }, { symbol: "ALI1.F", shortname: "Almonty Industries Inc.       R", exchDisp: "Frankfurt", quoteType: "EQUITY" },
  { symbol: "ALI1.MU", shortname: "Almonty Industries Inc.       R", exchDisp: "München", quoteType: "EQUITY" }, { symbol: "BTC-USD", shortname: "Bitcoin USD", exchDisp: "CCC", quoteType: "CRYPTOCURRENCY" },
  { symbol: "XYZ", shortname: "Option", quoteType: "OPTION" }];
const A = aufbereiten(roh);
ok(A.map((x) => x.s).join() === "RHM.DE,ALI1.F,BTC-USD", "Suche: Xetra statt Regionalbörsen, kein OTC, keine Optionen, je Regionalwert einer (" + A.map((x) => x.s).join() + ")");
ok(A[0].n === "Rheinmetall AG" && A[1].n === "Almonty Industries Inc." && A[2].a === "Krypto", "Suche: Namen bereinigt, Art auf Deutsch");
r = await w.fetch(new Request("https://x.workers.dev/suche?q=rh", { headers: { Origin: "https://boese.example" } })); ok(r.status === 403, "Suche nur für die Kursfalke-Seite");
r = await w.fetch(new Request("https://x.workers.dev/suche?q=r", { headers: { Origin: O } })); ok(r.status === 200 && (await r.text()) === "[]", "Suche ab 2 Zeichen");
import { kerzen } from "./worker.js";
const roh2 = { chart: { result: [{ meta: { symbol: "AMZN", longName: "Amazon.com, Inc.", currency: "USD", fullExchangeName: "NasdaqGS", regularMarketTime: 1798135201, regularMarketPrice: 274.21, exchangeTimezoneName: "America/New_York" },
  timestamp: [1, 2, 3], indicators: { quote: [{ open: [10, null, 12.123456789], high: [11, null, 13], low: [9, null, 11.5], close: [10.5, null, 12.5], volume: [100, null, 300] }] } }] } };
const K = kerzen(roh2);
ok(K && K.t.join() === "1,3" && K.c.join() === "10.5,12.5" && K.o[1] === 12.12346 && K.n === "Amazon.com, Inc." && K.w === "USD", "Chart: Kerzen verkleinert, Lücken weggelassen, nichts erfunden");
ok(kerzen({ chart: { result: null } }) === null, "Chart: keine Daten → null");
r = await w.fetch(new Request("https://x.workers.dev/chart?s=AMZN", { headers: { Origin: "https://boese.example" } })); ok(r.status === 403, "Chart nur für die Kursfalke-Seite");
r = await w.fetch(new Request("https://x.workers.dev/chart?s=AM%20ZN", { headers: { Origin: O } })); ok(r.status === 400, "Chart: ungültiges Kürzel abgewiesen");
r = await w.fetch(new Request("https://x.workers.dev/chart?s=AMZN&r=10y", { headers: { Origin: O } })); ok(r.status === 400, "Chart: unbekannter Zeitraum abgewiesen");
console.log(fehler + " Fehler");
