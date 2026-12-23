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
  "Access-Control-Allow-Methods": "POST, OPTIONS",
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

export default {
  async fetch(req) {
    const origin = req.headers.get("Origin") || "";
    const h = cors(origin);
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: h });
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
