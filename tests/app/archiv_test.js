// Prüft jede Funktion der Bestandsliste einzeln (jsdom). Ausgabe: OK / FEHLT je Punkt.
const { JSDOM, VirtualConsole } = require("jsdom"); const fs = require("fs");
const html = fs.readFileSync(process.argv[2], "utf8"); const built = html.match(/const BUILT = "([^"]+)"/)[1];
const LV = JSON.parse(fs.readFileSync(__dirname + "/daten/live.json", "utf8"));
const errs = [], chat = [], posts = [];
function make(person, extra = {}) {
  const vc = new VirtualConsole();
  vc.on("jsdomError", (e) => { if (!/scrollTo|Not impl/.test(e.message)) errs.push(e.message.slice(0, 200)); });
  vc.on("error", (e) => errs.push("console.error " + String(e && e.stack || e).slice(0, 300)));
  return new JSDOM(html, { runScripts: "dangerously", virtualConsole: vc, pretendToBeVisual: true, url: "https://x.org/?p=simon" + (extra.hash || ""),
    beforeParse(w) {
      w.fetch = async (u, o) => { u = String(u);
        if (u.includes("version.json")) return { ok: true, json: async () => ({ built }) };
        if (u.includes("live.json")) return { ok: true, json: async () => JSON.parse(JSON.stringify(LV)) };
        if (u.includes("tipps.jsonl")) { if (globalThis.FEHLT) return { ok: false, status: 404 }; let t = fs.readFileSync(__dirname + "/daten/tipps.jsonl", "utf8"); if (globalThis.MANIP) t = t.replace(/"stop":([0-9.]+)/, '"stop":1.0'); return { ok: true, text: async () => t }; }
        if (u.includes("chat.json")) return { ok: false, status: 404 };
        if (u.includes("coinbase")) return { ok: true, json: async () => ({ data: { amount: "50500" } }) };
        if (u.includes("mc-chat") && o && o.method === "POST") { const id = "c" + (chat.length + 1); chat.push({ id, time: Math.floor(Date.now() / 1000), event: "message", message: o.body }); return { ok: true, json: async () => ({ id }) }; }
        if (u.includes("mc-chat")) return { ok: true, text: async () => chat.map((m) => JSON.stringify(m)).join("\n") };
        if (u.includes("ntfy")) { posts.push(o && o.body); return { ok: true }; }
        return { ok: false, status: 404 }; };
      if (person) { w.localStorage.setItem("ck.person", JSON.stringify(person)); w.localStorage.setItem("ck.help", "1"); }
      w.localStorage.setItem("ck.brief", JSON.stringify("2099-01-01"));
      w.scrollTo = () => {}; w.HTMLElement.prototype.scrollIntoView = function () {};
      w.TextEncoder = TextEncoder; Object.defineProperty(w, "crypto", { value: require("crypto").webcrypto });
      w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {} }));
    } }).window;
}
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const res = [];
async function check(name, fn) { try { const r = await fn(); res.push([r ? "OK  " : "FEHLT", name, typeof r === "string" ? r : ""]); } catch (e) { res.push(["FEHLT", name, "Ausnahme: " + e.message]); } }
(async () => {
  const w = make("simon"), d = w.document; await wait(2500);
  const $ = (s) => d.querySelector(s), $$ = (s) => [...d.querySelectorAll(s)], T = (s) => ($(s) || { textContent: "" }).textContent.replace(/\s+/g, " ").trim();
  const open = () => $("#sheet").classList.contains("open"), close = async () => { $("#sheet-close").click(); await wait(80); };
  $(`#tabbar [data-tab="ideen"]`).click(); await wait(80);
  await check("Archiv-Knopf im Tipps-Reiter", () => !!$('[data-seg="ideen"] [data-s="archiv"]'));
  $('[data-seg="ideen"] [data-s="archiv"]').click(); await wait(900);
  await check("Archiv lädt + Kopfzeile", () => /\d+ Tipps seit/.test(T("#archiv .ar-kopf")) && T("#archiv .ar-kopf .t1"));
  await check("Prüfsummen auf dem Handy geprüft", () => /unverändert/.test(T("#archiv .ar-kopf")) && T("#archiv .ar-kopf .t2"));
  const n0 = $$("#archiv button.row").length;
  await check("Liste nach Tagen", () => n0 > 100 && `${n0} Zeilen, ${$$("#archiv .ar-tag").length} Tage`);
  if (!$$("#archiv .seg button").length) { console.log(res.map((r) => r.join(" | ")).join("\n")); console.log(T("#archiv").slice(0, 300), errs); process.exit(1); }
  [...$$("#archiv .seg button")].find((b) => b.textContent === "Offen").click(); await wait(80);
  const n1 = $$("#archiv button.row").length;
  await check("Filter Offen", () => n1 > 0 && n1 < n0 && `${n1} offen`);
  [...$$("#archiv .seg button")].find((b) => b.textContent === "Alle").click(); await wait(80);
  const s = $("#archiv .ar-such"); s.value = "nvda"; s.dispatchEvent(new w.Event("input")); await wait(350);
  await check("Suche", () => $$("#archiv button.row").length >= 1 && $$("#archiv button.row").every((r) => /NVDA/i.test(r.textContent)) && `${$$("#archiv button.row").length} Treffer NVDA`);
  const s2 = $("#archiv .ar-such"); s2.value = ""; s2.dispatchEvent(new w.Event("input")); await wait(350);
  const upd = $$("#archiv button.row").find((r) => /Update/.test(r.textContent)) || $$("#archiv button.row")[0];
  upd.click(); await wait(150);
  await check("Detail: Original + Verlauf", () => open() && /Version 1/.test(T("#sheet")) && /Original-Empfehlung/.test(T("#sheet")) && T("#sheet .ar-verlauf").slice(0, 160));
  await close();
  globalThis.MANIP = true; const w2 = make("simon"), d2 = w2.document; await wait(2500);
  d2.querySelector(`#tabbar [data-tab="ideen"]`).click(); await wait(80); d2.querySelector('[data-seg="ideen"] [data-s="archiv"]').click(); await wait(900);
  await check("Manipulation wird angezeigt", () => /nachträglich verändert/.test(d2.querySelector("#archiv .ar-kopf").textContent) && d2.querySelector(".ar-warn").textContent);
  globalThis.MANIP = false; globalThis.FEHLT = true; const w3 = make("simon"), d3 = w3.document; await wait(2500);
  d3.querySelector(`#tabbar [data-tab="ideen"]`).click(); await wait(80); d3.querySelector('[data-seg="ideen"] [data-s="archiv"]').click(); await wait(600);
  await check("Archiv fehlt → Hinweis statt Fehler", () => /nicht verfügbar/.test(d3.querySelector("#archiv").textContent) && d3.querySelector("#archiv").textContent.slice(0, 60));
  res.forEach((r) => console.log(r.join(" | "))); console.log("Fehler:", errs.length ? errs : "keine", "| gesendet:", posts.length);
  process.exit(0);
})();
