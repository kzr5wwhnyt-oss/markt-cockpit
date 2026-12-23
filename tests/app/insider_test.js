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
        if (u.includes("chat.json")) return { ok: false, status: 404 };
        if (u.includes("coinbase")) return { ok: true, json: async () => ({ data: { amount: "50500" } }) };
        if (u.includes("mc-chat") && o && o.method === "POST") { const id = "c" + (chat.length + 1); chat.push({ id, time: Math.floor(Date.now() / 1000), event: "message", message: o.body }); return { ok: true, json: async () => ({ id }) }; }
        if (u.includes("mc-chat")) return { ok: true, text: async () => chat.map((m) => JSON.stringify(m)).join("\n") };
        if (u.includes("ntfy")) { posts.push(o && o.body); return { ok: true }; }
        return { ok: false, status: 404 }; };
      if (person) { w.localStorage.setItem("ck.person", JSON.stringify(person)); w.localStorage.setItem("ck.help", "1"); }
      w.localStorage.setItem("ck.brief", JSON.stringify("2099-01-01"));
      w.scrollTo = () => {}; w.HTMLElement.prototype.scrollIntoView = function () {};
      Object.defineProperty(w, "crypto", { value: require("crypto").webcrypto });
      w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {} }));
    } }).window;
}
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const res = [];
async function check(name, fn) { try { const r = await fn(); res.push([r ? "OK  " : "FEHLT", name, typeof r === "string" ? r : ""]); } catch (e) { res.push(["FEHLT", name, "Ausnahme: " + e.message]); } }

(async () => {
  const w = make("simon"), d = w.document; await wait(2500);
  const $ = (s) => d.querySelector(s), $$ = (s) => [...d.querySelectorAll(s)], T = (s) => ($(s) || { textContent: "" }).textContent.replace(/\s+/g, " ").trim();
  console.log("Radar Insider (absichtlich nicht mehr auf dem Radar, jetzt unter Signale):", $$("#start .ins .brow").length);
  $('#tabbar [data-tab="meldungen"]').click(); await wait(80);
  console.log("Chips:", $$("#meld .chips .fchip").map((x) => x.textContent).join(","));
  $$("#meld .chips .fchip").find((x) => /Insider/.test(x.textContent)).click(); await wait(80);
  console.log("Insider-Ansicht:", $$("#meld .ins .brow").length, "Zeilen");
  $$("#meld .chips .fchip").find((x) => /Investoren/.test(x.textContent)).click(); await wait(80);
  console.log("Investoren:", $$("#meld .fonds").length, "Karten ·", T("#meld .fonds").slice(0, 260));
  const fc = $("#meld .fonds button.fc"); if (fc) { fc.click(); await wait(100); console.log("Chip → Profil:", $("#sheet").classList.contains("open")); w.eval("closeSheet()"); }
  w.eval("openWidget()"); await wait(100); console.log("Widget-Fenster:", T("#sheet-body").slice(0, 160), "| Parameter:", $$("#sheet-body .wstep b.mono").map((x) => x.textContent).join(","));
  console.log("Fehler:", errs.length ? errs : "keine", "| Sendungen:", posts.length, chat.length); process.exit(0);
})();
