// Kursfalke-Briefkasten (Cloudflare Worker, Gratis-Stufe).
// Nimmt die bereits auf dem Handy verschlüsselten Nachrichten der App an ({e, iv, c}) und reicht sie
// unverändert vom Server aus an den bisherigen ntfy-Eingang weiter. Er kann nichts entschlüsseln
// (der Schlüssel liegt nur im Live-Dienst) und leitet nur an diesen einen festen Eingang weiter.
const ZIEL = "https://ntfy.sh/mc-599f7a47786a111ad2341d48";       // Anmeldungen, Bewertungen, Orders, Alarme
const ZIEL_CHAT = "https://ntfy.sh/mc-chat-7ff0d61e72ef2498f7b599ed"; // Chat (Text, Bilder – verschlüsselt)
const ERLAUBT = "https://kzr5wwhnyt-oss.github.io";
const MAX = 12000, MAX_CHAT = 400000; // Zeichen; Chat-Bilder sind größer
const B64U = /^[A-Za-z0-9_-]+$/;

const cors = (origin) => ({
  "Access-Control-Allow-Origin": origin === ERLAUBT ? ERLAUBT : "null",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Access-Control-Max-Age": "86400",
  "Vary": "Origin",
});

export function pruefen(text) {
  if (typeof text !== "string" || text.length < 20 || text.length > MAX) return false;
  let d; try { d = JSON.parse(text); } catch { return false; }
  if (!d || typeof d !== "object" || Array.isArray(d)) return false;
  const k = Object.keys(d).sort().join(",");
  return k === "c,e,iv" && ["e", "iv", "c"].every((x) => typeof d[x] === "string" && d[x].length > 0 && B64U.test(d[x]));
}

export function pruefenChat(text) {
  if (typeof text !== "string" || text.length < 10 || text.length > MAX_CHAT) return false;
  let d; try { d = JSON.parse(text); } catch { return false; }
  if (!d || typeof d !== "object" || Array.isArray(d)) return false;
  if (!Object.keys(d).every((k) => ["p", "c", "iv", "k"].includes(k))) return false;
  return ["c", "iv"].every((x) => typeof d[x] === "string" && d[x].length > 0 && B64U.test(d[x]))
    && typeof d.p === "string" && d.p.length <= 12 && (d.k === undefined || (typeof d.k === "string" && d.k.length <= 8));
}

// Aktiensuche für die Vorschläge beim Tippen (nur lesen): Yahoo-Symbolsuche, aufbereitet und 6 Stunden zwischengespeichert.
const REGIONAL = /\.(F|DU|MU|HM|HA|SG|BE|BM|VI)$/;   // deutsche Regionalbörsen – nur, wenn es kein Xetra-Listing gibt
const ARTEN = { EQUITY: "Aktie", ETF: "ETF", CRYPTOCURRENCY: "Krypto", INDEX: "Index", MUTUALFUND: "Fonds" };
export function aufbereiten(quotes) {
  const name = (q) => String(q.longname || q.shortname || q.symbol || "").replace(/\s{2,}.*$/, "").trim();
  const L = (quotes || []).filter((q) => q && q.symbol && ARTEN[q.quoteType] && !/^OTC/i.test(q.exchDisp || "") && q.exchange !== "PNK")
    .map((q) => ({ s: q.symbol, n: name(q), b: q.exchDisp || "", a: ARTEN[q.quoteType] }));
  const mitXetra = new Set(L.filter((x) => x.s.endsWith(".DE")).map((x) => x.s.split(".")[0]));
  const gesehen = new Set();
  return L.filter((x) => !(REGIONAL.test(x.s) && mitXetra.has(x.s.split(".")[0])))
    .filter((x) => { const k = x.s.split(".")[0] + "|" + (REGIONAL.test(x.s) ? "regional" : x.s); if (gesehen.has(k)) return false; gesehen.add(k); return true; })
    .slice(0, 8);
}
async function suche(req, h) {
  const q = (new URL(req.url).searchParams.get("q") || "").trim().slice(0, 40);
  if (q.length < 2) return new Response("[]", { headers: { ...h, "Content-Type": "application/json" } });
  const cache = caches.default, key = new Request("https://suche.kursfalke/" + encodeURIComponent(q.toLowerCase()));
  const alt = await cache.match(key);
  if (alt) return new Response(alt.body, { headers: { ...h, "Content-Type": "application/json" } });
  const u = "https://query2.finance.yahoo.com/v1/finance/search?" + new URLSearchParams({ q, quotesCount: "15", newsCount: "0", lang: "de-DE", region: "DE" });
  const r = await fetch(u, { headers: { "User-Agent": "Mozilla/5.0" } });
  if (!r.ok) return new Response("[]", { status: 502, headers: { ...h, "Content-Type": "application/json" } });
  const body = JSON.stringify(aufbereiten((await r.json()).quotes));
  await cache.put(key, new Response(body, { headers: { "Cache-Control": "max-age=21600" } }));
  return new Response(body, { headers: { ...h, "Content-Type": "application/json" } });
}

// Kerzen für das Chart-Werkzeug (nur lesen): Yahoo-Chartdaten, verkleinert und kurz zwischengespeichert.
const ZEITRAUM = { "1d": ["1d", "5m", 60], "5d": ["5d", "15m", 120], "1mo": ["1mo", "60m", 300], "6mo": ["6mo", "1d", 900], "1y": ["1y", "1d", 900], "5y": ["5y", "1wk", 3600] };
const SYMBOL = /^[A-Z0-9.\-=^]{1,16}$/;
const r4 = (x) => (typeof x === "number" && isFinite(x) ? +x.toPrecision(7) : null);
export function kerzen(j) {
  const R = j && j.chart && j.chart.result && j.chart.result[0];
  if (!R || !R.timestamp) return null;
  const q = (R.indicators && R.indicators.quote && R.indicators.quote[0]) || {}, m = R.meta || {};
  const o = { s: m.symbol, n: String(m.longName || m.shortName || m.symbol || "").replace(/\s{2,}.*$/, ""), w: m.currency || "", b: m.fullExchangeName || m.exchangeName || "",
    tz: m.exchangeTimezoneName || "", z: m.regularMarketTime || null, k: r4(m.regularMarketPrice), vs: r4(m.chartPreviousClose), t: [], o: [], h: [], l: [], c: [], v: [] };
  R.timestamp.forEach((t, i) => {
    const c = r4((q.close || [])[i]);
    if (c === null) return;  // Lücken (Handelspausen) weglassen – nichts erfinden
    const op = r4((q.open || [])[i]) ?? c, hi = r4((q.high || [])[i]) ?? Math.max(op, c), lo = r4((q.low || [])[i]) ?? Math.min(op, c);
    o.t.push(t); o.o.push(op); o.h.push(hi); o.l.push(lo); o.c.push(c); o.v.push((q.volume || [])[i] || 0);
  });
  return o.t.length ? o : null;
}
async function chart(req, h) {
  const u = new URL(req.url), s = (u.searchParams.get("s") || "").toUpperCase(), Z = ZEITRAUM[u.searchParams.get("r") || "1y"];
  const json = (body, status = 200) => new Response(body, { status, headers: { ...h, "Content-Type": "application/json" } });
  if (!SYMBOL.test(s) || !Z) return json('{"fehler":"ungültig"}', 400);
  const cache = caches.default, key = new Request(`https://chart.kursfalke/${encodeURIComponent(s)}/${Z[0]}`);
  const alt = await cache.match(key);
  if (alt) return json(alt.body);
  const r = await fetch(`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(s)}?` + new URLSearchParams({ range: Z[0], interval: Z[1], includePrePost: "false" }),
    { headers: { "User-Agent": "Mozilla/5.0" } });
  if (!r.ok) return json('{"fehler":"keine Daten"}', r.status === 404 ? 404 : 502);
  const d = kerzen(await r.json());
  if (!d) return json('{"fehler":"keine Daten"}', 404);
  const body = JSON.stringify(d);
  await cache.put(key, new Response(body, { headers: { "Cache-Control": "max-age=" + Z[2] } }));
  return json(body);
}

export default {
  async fetch(req) {
    const origin = req.headers.get("Origin") || "";
    const h = cors(origin);
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: h });
    if (req.method === "GET" && new URL(req.url).pathname === "/suche") {
      if (origin !== ERLAUBT) return new Response("nicht erlaubt", { status: 403, headers: h });
      return suche(req, h);
    }
    if (req.method === "GET" && new URL(req.url).pathname === "/chart") {
      if (origin !== ERLAUBT) return new Response("nicht erlaubt", { status: 403, headers: h });
      return chart(req, h);
    }
    if (req.method !== "POST") return new Response("Kursfalke-Briefkasten", { status: 200, headers: h });
    if (origin !== ERLAUBT) return new Response("nicht erlaubt", { status: 403, headers: h });
    const chat = new URL(req.url).pathname === "/chat";
    const text = await req.text();
    if (!(chat ? pruefenChat(text) : pruefen(text))) return new Response("ungültig", { status: 400, headers: h });
    // ntfy.sh begrenzt Anfragen je Absender-Adresse; Cloudflare-Adressen teilen sich viele → bei 429/5xx kurz warten, nochmal
    let r;
    for (let i = 0; i < 6; i++) {
      r = await fetch(chat ? ZIEL_CHAT : ZIEL, { method: "POST", body: text, headers: { "User-Agent": "kursfalke-briefkasten" } });
      if (r.status !== 429 && r.status < 500) break;
      await new Promise((ok) => setTimeout(ok, 500 * (i + 1) + Math.random() * 400));
    }
    // Antwort von ntfy (enthält die Nachrichten-ID, die der Chat zum Abgleich nutzt) unverändert zurück
    return new Response(r.ok ? await r.text() : "ntfy " + r.status, { status: r.ok ? 200 : 502, headers: { ...h, "Content-Type": "application/json" } });
  },
};
