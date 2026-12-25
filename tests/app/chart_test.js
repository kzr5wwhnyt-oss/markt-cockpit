// Chart-Werkzeug in der App: Daten über den (nachgebildeten) Briefkasten, Vorschlag, Zeichnungen, Ersatz ohne Daten. Nichts gesendet.
const fs = require("fs"), { JSDOM } = require("jsdom");
const html = fs.readFileSync(process.argv[2], "utf8");
const LV = JSON.parse(fs.readFileSync(__dirname + "/daten/live_ausbau.json", "utf8")); LV.stand = new Date().toISOString();
LV.meldungen.forEach((m, i) => { m.z = new Date(Date.now() - (i + 1) * 1800e3).toISOString().slice(0, 16) + "+00:00"; });
const CH = (s, r) => { try { return JSON.parse(fs.readFileSync(__dirname + `/daten/chart/${s}_${r}.json`)); } catch (e) { return null; } };
let posts = 0, abrufe = [], chartAus = false; const res = [];
const w = new JSDOM(html, { runScripts: "dangerously", url: "https://kzr5wwhnyt-oss.github.io/markt-cockpit/?p=simon", pretendToBeVisual: true,
  beforeParse(w) {
    w.fetch = async (u, o) => { u = String(u); if (o && o.method === "POST") { posts++; return { ok: true, json: async () => ({}) }; }
      if (u.includes("/chart?")) { const q = new URL(u).searchParams; abrufe.push(q.get("s") + "_" + q.get("r")); const d = chartAus ? null : CH(q.get("s"), q.get("r"));
        return d ? { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(d)) } : { ok: false, status: chartAus ? 502 : 404, json: async () => ({}) }; }
      if (u.includes("/suche?q=")) return { ok: true, json: async () => [] };
      if (u.includes("live.json")) return { ok: true, json: async () => JSON.parse(JSON.stringify(LV)) };
      return { ok: false, status: 404, json: async () => ({}), text: async () => "" }; };
    w.localStorage.setItem("ck.person", JSON.stringify("simon")); w.localStorage.setItem("ck.help", "1");
    w.scrollTo = () => {}; w.HTMLElement.prototype.scrollIntoView = function () {};
    w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder; Object.defineProperty(w, "crypto", { value: require("crypto").webcrypto });
    w.matchMedia = () => ({ matches: false, addEventListener() {} });
  } }).window;
const d = w.document, wait = (ms) => new Promise((r) => setTimeout(r, ms)), T = (el) => (el ? el.textContent : "").replace(/\s+/g, " ").trim();
const ok = (b, t) => res.push((b ? "OK    | " : "FEHLT | ") + t);
const knopf = (t) => [...d.querySelectorAll("#sheet .cw-k, .cw.voll .cw-k")].find((b) => b.textContent === t);
setTimeout(async () => {
  w.eval("closeSheet(); store.set('chart.r', '6mo'); openEntity(ENT['AMZN'], 'chart')"); await wait(400);
  ok(d.querySelector("#sheet .cw") && d.querySelector('#sheet .stabs [data-k="chart"][aria-pressed="true"]'), "Aktienprofil: Reiter „Chart“ offen");
  ok(abrufe.includes("AMZN_6mo") && abrufe.includes("AMZN_1y"), "Kerzen 6 Monate + 1 Jahr für den Vorschlag geladen: " + abrufe.join());
  ok(/274,21 USD/.test(T(d.querySelector("#sheet .cw-kopf"))) && /Stand 24\.12\./.test(T(d.querySelector("#sheet .cw-fuss"))) && /verzögert/.test(T(d.querySelector("#sheet .cw-fuss"))), "Kopf mit Kurs, Fuß mit Stand und Hinweis auf Verzögerung");
  const V = T(d.querySelector("#sheet .cw-vor"));
  ok(/Mein Vorschlag/.test(V) && /Abwarten/.test(V) && /Widerstand bei 278,60/.test(V) && /Ausbruch über das 20-Tage-Hoch/.test(V), "Vorschlag unter dem Chart: " + V.slice(0, 90));
  const S = w.eval("document.querySelector('#sheet .cw')._S");
  ok(S.K.length === 128 && S.ana && S.ana.sup.length && S.ana.res.length, "Kerzen im Werkzeug, Analyse mit Unterstützungen/Widerständen");
  [...d.querySelectorAll("#sheet .cw-zeit button")].find((b) => b.textContent === "1T").click(); await wait(200);
  ok(abrufe.includes("AMZN_1d") && S.K.length === 43 && w.eval("store.get('chart.r')") === "1d", "Zeitraum 1 Tag geladen und gemerkt");
  knopf("Trendlinie").click(); ok(S.tool === "trend" && knopf("Trendlinie").classList.contains("an") && /Ziehe von Punkt A nach B/.test(T(d.querySelector("#sheet .cw-fuss"))), "Werkzeug Trendlinie aktiv mit Anleitung");
  knopf("Trendlinie").click(); ok(S.tool === null, "Werkzeug wieder aus");
  [...d.querySelectorAll("#sheet .cw-vor button")].find((b) => b.textContent === "Linien übernehmen").click(); await wait(50);
  const Z = w.eval("store.get('zeichnung.' + pKey(), {})")["AMZN"] || [];
  ok(Z.length === S.ana.sup.length + S.ana.res.length + (S.ana.linie ? 1 : 0) && Z.every((z) => z.a && isFinite(z.a.p)), "Vorschlag als eigene Linien übernommen: " + Z.length);
  ok(w.eval("Object.keys(localStorage).some((k) => k.startsWith('ck.zeichnung.') && !k.endsWith('gast'))"), "Zeichnungen je Person nur auf dem Handy gespeichert");
  ok(knopf("Alle weg"), "Knopf „Alle weg“ bei eigenen Zeichnungen"); knopf("Alle weg").click(); await wait(20);
  ok(!(w.eval("store.get('zeichnung.' + pKey(), {})")["AMZN"]), "alle Zeichnungen gelöscht");
  knopf("Vollbild").click(); await wait(50);
  const zu = d.querySelector("body > .cw.voll .cw-zu");
  ok(d.querySelector("body > .cw.voll") && zu && zu.getAttribute("aria-label") === "Vollbild schließen" && !knopf("Vollbild"), "Vollbild öffnet über allem, oben ein Schließen-Knopf"); zu.click(); await wait(50);
  ok(!d.querySelector(".cw.voll") && d.querySelector("#sheet .cw"), "Vollbild zurück ins Fenster");
  // Ersatz ohne Datendienst
  chartAus = true; w.eval("closeSheet(); store.set('chart.r', '1y'); openEntity(ENT['NVDA'], 'chart')"); await wait(400);
  ok(/Nur Wochenkurse aus der App/.test(T(d.querySelector("#sheet .cw-fuss"))), "ohne Datendienst: Wochenkurse aus der App, klar beschriftet");
  ok(/Mein Vorschlag/.test(T(d.querySelector("#sheet .cw-vor"))) && /aus \d+ Wochenkursen/.test(T(d.querySelector("#sheet .cw-vor"))), "auch dann ein Vorschlag (aus Wochenkursen)");
  chartAus = false; w.eval("closeSheet(); openChart('XYZQ', 'Unbekannt')"); await wait(300);
  ok(/keine Chartdaten/.test(T(d.querySelector("#sheet .cw-fuss"))) && /Ohne Kursdaten/.test(T(d.querySelector("#sheet .cw-vor"))), "Wert ohne Daten: ehrlicher Hinweis, nichts erfunden");
  // Einstiege
  w.eval("closeSheet(); showTab('meldungen')"); await wait(200);
  const mk = [...d.querySelectorAll("#meld .mcard")].find((c) => /Chart ›/.test(c.textContent));
  ok(mk, "Signale: „Chart ›“ in der Meldung");
  w.eval("closeSheet(); openFremd({ s: 'ALM', n: 'Almonty Industries', b: 'NASDAQ', a: 'Aktie' })"); await wait(50);
  const fr = [...d.querySelectorAll("#sheet .row")].find((b) => /Chart & Analyse/.test(b.textContent)); ok(fr, "Suche: fremde Aktie mit „Chart & Analyse“");
  fr.click(); await wait(300); ok(/Almonty/.test(T(d.querySelector("#sheet .tk"))) && abrufe.includes("ALM_1y"), "Chart für Aktie außerhalb der App-Liste");
  w.eval("closeSheet(); openTip(allTips()[0])"); await wait(50);
  ok([...d.querySelectorAll("#sheet button")].some((b) => /Chart & Analyse/.test(b.textContent)), "Tipp: „Chart & Analyse ›“");
  ok(posts === 0, "nichts gesendet");
  console.log(res.join("\n")); console.log(res.filter((x) => x.startsWith("FEHLT")).length + " FEHLT"); process.exit(0);
}, 2500);
