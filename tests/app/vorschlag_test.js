// Vorschläge beim Tippen (Order, Depot, Alarm, große Suche). Yahoo-Suche nachgebildet, nichts gesendet.
const fs = require("fs"), { JSDOM } = require("jsdom");
const html = fs.readFileSync(process.argv[2], "utf8");
const LV = JSON.parse(fs.readFileSync(__dirname + "/daten/live_ausbau.json", "utf8")); LV.stand = new Date().toISOString();
const WEB = { almon: [{ s: "ALM", n: "Almonty Industries Inc.", b: "NASDAQ", a: "Aktie" }, { s: "ALI1.F", n: "Almonty Industries Inc.", b: "Frankfurt", a: "Aktie" }],
  amazon: [{ s: "AMZN", n: "Amazon.com, Inc.", b: "NASDAQ", a: "Aktie" }, { s: "AMZ.DE", n: "Amazon.com, Inc.", b: "XETRA", a: "Aktie" }] };
let posts = 0, suchen = []; const res = [];
const w = new JSDOM(html, { runScripts: "dangerously", url: "https://kzr5wwhnyt-oss.github.io/markt-cockpit/?p=simon", pretendToBeVisual: true,
  beforeParse(w) {
    w.fetch = async (u, o) => { u = String(u); if (o && o.method === "POST") { posts++; return { ok: true, json: async () => ({}) }; }
      if (u.includes("/suche?q=")) { const q = decodeURIComponent(u.split("q=")[1]); suchen.push(q); return { ok: true, json: async () => WEB[q] || [] }; }
      if (u.includes("live.json")) return { ok: true, json: async () => JSON.parse(JSON.stringify(LV)) };
      return { ok: false, status: 404, json: async () => ({}), text: async () => "" }; };
    w.localStorage.setItem("ck.person", JSON.stringify("simon")); w.localStorage.setItem("ck.help", "1");
    w.scrollTo = () => {}; w.HTMLElement.prototype.scrollIntoView = function () {};
    w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder; Object.defineProperty(w, "crypto", { value: require("crypto").webcrypto });
    w.matchMedia = () => ({ matches: false, addEventListener() {} });
  } }).window;
const d = w.document, wait = (ms) => new Promise((r) => setTimeout(r, ms)), T = (el) => (el ? el.textContent : "").replace(/\s+/g, " ").trim();
const ok = (b, t) => res.push((b ? "OK    | " : "FEHLT | ") + t);
const tippe = async (inp, v) => { inp.focus(); inp.value = v; inp.dispatchEvent(new w.Event("input")); await wait(500); };
const liste = (inp) => inp.parentNode.querySelector(".vorschlag");
setTimeout(async () => {
  w.eval("openOrder(null, 'kauf')"); await wait(100);
  let f = d.querySelector("#sheet label .inp");
  await tippe(f, "amazon");
  let L = liste(f);
  ok(L && !L.hidden && /AMZN/.test(T(L)) && /Amazon/.test(T(L)), "Order: „amazon“ → Vorschlag Amazon (AMZN): " + T(L).slice(0, 80));
  [...L.querySelectorAll("button")].find((b) => /AMZN/.test(b.textContent)).click(); await wait(300);
  ok(f.value === "AMZN" && L.hidden && /Kauf · /.test(T(d.querySelector("#sheet .tk"))), "Vorschlag antippen → Feld AMZN, Liste zu");
  ok(!/kennt die App nicht/.test(T(d.querySelector("#sheet"))), "kein Warnhinweis bei gewähltem Vorschlag");
  await tippe(f, "AMAZON"); d.querySelector("#sheet .spd-betrag").value = "700"; d.querySelector("#sheet .spd-betrag").dispatchEvent(new w.Event("input")); await wait(50);
  ok(/„AMAZON“ kennt die App nicht/.test(T(d.querySelector("#sheet"))), "frei getipptes „AMAZON“ → Warnhinweis mit Beispiel AMZN");
  await tippe(f, "almon"); L = liste(f);
  ok(/ALM/.test(T(L)) && /NASDAQ/.test(T(L)) && suchen.includes("almon"), "unbekannte Aktie über die Yahoo-Suche: " + T(L).slice(0, 70));
  w.eval("closeSheet(); openDepot()"); await wait(150);
  f = d.querySelector("#sheet .inp"); await tippe(f, "nvid"); L = liste(f);
  ok(L && /NVDA/.test(T(L)), "Depot: „nvid“ → NVIDIA vorgeschlagen");
  w.eval("closeSheet(); openAlarme()"); await wait(150);
  f = d.querySelector("#sheet .inp"); await tippe(f, "bitc"); L = liste(f);
  ok(L && /Bitcoin/.test(T(L)) && /BTC/.test(T(L)), "Alarm: „bitc“ → Bitcoin vorgeschlagen");
  w.eval("closeSheet(); openSuche()"); await wait(150);
  f = d.querySelector("#sheet .ar-such"); f.value = "almon"; f.dispatchEvent(new w.Event("input")); await wait(600);
  ok(/Weitere Aktien \(Yahoo\)/.test(T(d.querySelector("#sheet"))) && /ALM Almonty/.test(T(d.querySelector("#sheet"))), "große Suche: weitere Aktien von Yahoo");
  [...d.querySelectorAll("#sheet .row")].find((b) => /ALM Almonty/.test(b.textContent)).click(); await wait(150);
  ok(/Auf die Watchlist/.test(T(d.querySelector("#sheet"))) && /Mit Spielgeld handeln/.test(T(d.querySelector("#sheet"))), "fremde Aktie: Watchlist, Depot, Spielgeld, Alarm");
  // Zuletzt gesucht
  w.eval("closeSheet(); openSuche()"); await wait(150);
  ok(/Zuletzt gesucht/.test(T(d.querySelector("#sheet"))) && /ALM Almonty/.test(T(d.querySelector("#sheet .such-verlauf"))), "leeres Suchfeld: „Zuletzt gesucht“ mit Almonty");
  f = d.querySelector("#sheet .ar-such"); f.value = "nvidia"; f.dispatchEvent(new w.Event("input")); await wait(600);
  [...d.querySelectorAll("#sheet .row")].find((b) => /NVDA/.test(b.textContent)).click(); await wait(150);
  w.eval("closeSheet(); openSuche()"); await wait(150);
  let V = [...d.querySelectorAll("#sheet .such-verlauf .t1")].map((x) => x.textContent);
  ok(V[0].startsWith("NVDA") && V[1].startsWith("ALM"), "neueste zuerst: " + V.join(" | "));
  f = d.querySelector("#sheet .ar-such"); f.value = "nv"; f.dispatchEvent(new w.Event("input")); await wait(300); f.value = ""; f.dispatchEvent(new w.Event("input")); await wait(300);
  ok(/Zuletzt gesucht/.test(T(d.querySelector("#sheet"))), "nach dem Löschen des Suchbegriffs wieder sichtbar");
  d.querySelector("#sheet .such-verlauf .such-v").click(); await wait(150);
  ok(/NVIDIA/.test(T(d.querySelector("#sheet .tk"))), "Antippen öffnet die Aktie");
  w.eval("closeSheet(); openSuche()"); await wait(150);
  d.querySelector('#sheet .such-weg[aria-label^="ALM"]').click(); await wait(50);
  V = [...d.querySelectorAll("#sheet .such-verlauf .t1")].map((x) => x.textContent);
  ok(V.length === 1 && V[0].startsWith("NVDA"), "einzelnen Eintrag entfernen");
  ok(w.eval("Object.keys(localStorage).some((k) => k.startsWith('ck.suchverlauf.') && !k.endsWith('gast'))"), "Verlauf je Person nur auf dem Handy");
  [...d.querySelectorAll("#sheet button")].find((b) => b.textContent === "Verlauf löschen").click(); await wait(50);
  ok(!d.querySelector("#sheet .such-verlauf") && /Mindestens 2 Zeichen/.test(T(d.querySelector("#sheet"))), "Verlauf löschen");
  ok(posts === 0, "nichts gesendet");
  console.log(res.join("\n")); console.log(res.filter((x) => x.startsWith("FEHLT")).length + " FEHLT"); process.exit(0);
}, 2500);
