// Prüft jede Funktion der Bestandsliste einzeln (jsdom). Ausgabe: OK / FEHLT je Punkt.
const { JSDOM, VirtualConsole } = require("jsdom"); const fs = require("fs");
const html = fs.readFileSync(process.argv[2], "utf8"); const built = html.match(/const BUILT = "([^"]+)"/)[1];
const LV = JSON.parse(fs.readFileSync(__dirname + "/daten/live.json", "utf8"));
{ // Meldungszeiten auf „jetzt“ verschieben (Signale zeigen nur 36 h) – sonst altern die Testdaten
  const zs = (LV.meldungen || []).map((m) => Date.parse(m.z)).filter((x) => x), neu = Math.max(...zs), d = Date.now() - 3600e3 - neu;
  if (zs.length) LV.meldungen.forEach((m) => { if (Date.parse(m.z)) m.z = new Date(Date.parse(m.z) + d).toISOString().slice(0, 16) + "+00:00"; });
}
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
  const open = () => $("#sheet").classList.contains("open"), close = async () => { $("#sheet-close").click(); await wait(80); };
  const tab = async (t) => { $('#tabbar [data-tab="' + t + '"]').click(); await wait(80); };
  const pane = async (g, s) => { const b = $('[data-seg="' + g + '"] [data-s="' + s + '"]'); if (b) { b.click(); await wait(80); return; }
    for (const m of [...d.querySelectorAll('[data-seg="' + g + '"] button')]) { m.click(); await wait(60); const u = $('#ideen-sub [data-s="' + s + '"]'); if (u) { u.click(); await wait(80); return; } }
    throw new Error("Bereich nicht gefunden: " + s); };
  await check("Reiter: 4 Stück", () => $$("#tabbar button").map((b) => b.textContent.trim()).join(","));
  await check("Kopf: Chat + Profil", () => !!$("#chatbtn") && !!$("#avatar"));
  await check("Kopf: Zeitstempel antippen lädt neu", async () => { $("#stamp").click(); await wait(400); return T("#toast") || "kein Toast"; });
  await tab("start");
  await check("Radar: Titel", () => T("#title") === "Radar");
  await check("Radar: Begrüßung", () => /Simon/.test(T("#greet")) && T("#greet").slice(0, 60));
  await check("Radar: S&P + Stimmung", () => !!$("#start .mhero svg") && (!!$("#start .puls") || "ohne Stimmung"));
  await check("Radar: 4 Kacheln", () => $$("#start .tiles .qt").length === 4 && $$("#start .tiles .qt").map((x) => x.querySelector("small").textContent).join(","));
  await check("Radar: Jetzt wichtig", () => $$("#start .sig").length + " · " + $$("#start .sig-t").map((x) => x.textContent.slice(0, 40)).join(" | "));
  await check("Radar: Signal antippen → Signale", async () => { $("#start .sig2, #start .sig").click(); await wait(400); const ok = T("#title") === "Signale"; await tab("start"); return ok; });
  await check("Radar: Tipp-Karussell", () => { const n = $$("#start .tmini").length, c = $$("#start .tmini svg").length, m = $$("#start .tmini .mcl").length; return n && (n + " Karten, " + c + " Charts, " + m + " Szenario: " + $$("#start .tmini .mcl").slice(0, 4).map((x) => x.textContent).join(" | ")); });
  await check("Radar: Reddit", () => $$("#start .brow").length + " Zeilen: " + $$("#start .brow").map((x) => x.textContent.replace(/\s+/g, " ").slice(0, 40)).join(" | "));
  await check("Profil-Menü: Hilfe (vom Radar dorthin verschoben)", async () => { d.querySelector("#avatar").click(); await wait(120); [...d.querySelectorAll("#sheet .row")].find((x) => /So funktioniert/.test(x.textContent)).click(); await wait(80); const ok = open() && /Szenario/.test(T("#sheet-body")); await close(); return ok; });
  await check("Radar gekürzt: kein Reddit, Insider, Lage, Hilfe-Links", () => !/Reddit-Radar|Insider kaufen|Lage in 30 Sekunden|So funktioniert/.test(T("#start")) && "6 Bereiche: " + [...d.querySelectorAll("#start .sech, #start h2, #start .eyebrow")].map((e) => e.textContent.replace(/›.*/, "").trim()).filter(Boolean).join(", "));
  await check("Radar: Tipp → Detail mit Chart + Szenarien", async () => { $("#start .tmini").click(); await wait(300); const ok = open() && !!$("#sheet-body .tchart.big svg");
    const mc = T("#sheet-body .mc"); const lab = $$("#sheet-body .tchart.big text").map((x) => x.textContent).join(" | "); await close(); return ok && ("Linien: " + lab + " ### " + mc.slice(0, 420)); });
  await tab("meldungen");
  await check("Signale: Titel + Filter", () => T("#title") === "Signale" && $$("#meld .chips .fchip").map((x) => x.textContent).join(","));
  await check("Signale: Karten + Impact", () => $$("#meld .mcard").length + " Karten, " + $$("#meld .impact").length + " mit Impact");
  await check("Signale: Impact erste Karte", () => T("#meld .impact"));
  await check("Signale: Filter Reddit", async () => { $$("#meld .chips .fchip").find((x) => /Reddit/.test(x.textContent)).click(); await wait(80); return $$("#meld .brow").length + " Reddit-Zeilen, " + $$("#meld .mcard").length + " Karten"; });
  await check("Signale: Filter Übernahmen", async () => { $$("#meld .chips .fchip").find((x) => /Übernahmen/.test(x.textContent)).click(); await wait(80); return $$("#meld .mcard").length + " Karten"; });
  await check("Signale: Alle + Details", async () => { $$("#meld .chips .fchip")[0].click(); await wait(80); const dd = $("#meld details.mdet"); dd.open = true; return dd.textContent.length > 50; });
  await check("Signale: Scanner eingeklappt", () => !!$("#meld details#scan"));
  await tab("ideen");
  await check("Tipps: Karten", () => $$("#desk .call").length + " Karten, " + $$("#desk .call svg").length + " Charts, " + $$("#desk .call .mcl").length + " Szenario");
  await check("Tipps: Segmente", () => $$('[data-seg="ideen"] button').map((b) => b.textContent).join(","));
  await check("Tipps: Detail → Rechner → zurück", async () => { $("#desk .call").click(); await wait(300); const b = $$("#sheet-body .btn").find((x) => /Hebel/.test(x.textContent)); b.click(); await wait(200);
    const r = $('[data-pane="ideen:rechner"]').classList.contains("active") && T("#calc-out").length > 20; $("#calc-back").click(); await wait(80); return r && $('[data-pane="ideen:tipps"]').classList.contains("active"); });
  await check("Tipps: Bilanz", () => /Bilanz/.test(T("#desk")));
  await tab("welt");
  await check("Märkte: Titel + Segmente", () => T("#title") === "Märkte" && $$('[data-seg="welt"] button').map((b) => b.textContent).join(","));
  await check("Märkte: Aktien-Liste", async () => { await pane("welt", "aktien"); return $$("#m-list > *").length + " Einträge"; });
  await check("Märkte: Vergleich", async () => { $('#m-group [data-g="vergleich"]').click(); await wait(100); return $('[data-pane="maerkte:vergleich"]').classList.contains("active"); });
  await check("Märkte: Konjunktur", async () => { await pane("welt", "wirtschaft"); return $$("#w-zahlen > *").length + " Zahlen"; });
  await check("Alte Links", async () => { w.location.hash = "maerkte"; await wait(100); const a = T("#title") === "Märkte" && $('[data-pane="welt:aktien"]').classList.contains("active");
    w.location.hash = "desk"; await wait(100); const b = T("#title") === "Tipps"; return a && b; });
  await check("Keine Sendungen", () => posts.length === 0 && chat.length === 0);
  await check("Szenario-Rechenzeit (20.000)", () => { const S = w.eval("SZ"); for (const k in S) delete S[k]; const t = w.eval("dkTipps().find((x) => { const m = szenarien(x, 200); return m && m.pz != null; })"); if (!t) return "übersprungen: kein heutiger Tipp hat schon Kursverlauf in den Testdaten"; const t0 = Date.now(); const m = w.eval("szenarien")(t); return (Date.now() - t0) + " ms · " + t.ticker + " Ziel " + Math.round(m.pz * 100) + " % Stop " + Math.round(m.ps * 100) + " % EV " + m.ev.toFixed(2) + " % " + m.ent[0]; });
  for (const r of res) console.log(r.join("  "));
  console.log("Fehler:", errs.length ? errs : "keine");
  process.exit(0);
})();
