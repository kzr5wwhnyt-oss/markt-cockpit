// Signale aufgeräumt (36 h, je Aktie nur die neueste) + Frühsignal-Karte. Alle Anfragen nachgebildet, nichts gesendet.
const fs = require("fs"), { JSDOM } = require("jsdom");
const html = fs.readFileSync(process.argv[2], "utf8");
const LV = JSON.parse(fs.readFileSync(__dirname + "/daten/live_ausbau.json", "utf8"));
const vor = (h) => new Date(Date.now() - h * 3600e3).toISOString().slice(0, 16) + "+00:00";
LV.stand = new Date().toISOString();
LV.meldungen = [
  { id: "f1", z: vor(1), typ: "frueh", s: "ALM", n: "Almonty Industries", p: 5.4, k: 18.9, w: "USD", titel: "Frühsignal: Almonty – Sangdong läuft stabil", was: "Werk läuft rund um die Uhr.", tipp: "Spekulatives Long: halbe Position, Stopp 8 % darunter.", richtung: "long", quellen: [], serie: { anstieg_tage_in_folge: 2, veraenderung_5_tage_prozent: 12.3 } },
  { id: "b1", z: vor(3), typ: "bewegung", s: "ALM", n: "Almonty Industries", p: 3.0, titel: "Almonty älter", was: "", tipp: "", quellen: [] },
  { id: "d1", z: vor(5), typ: "deal", s: "MOD", n: "Modexus", tr: false, titel: "Samsung übernimmt Modexus", was: "x", tipp: "", quellen: [] },
  { id: "alt", z: vor(50), typ: "deal", s: "OLD", n: "Alt AG", titel: "Uralte Übernahme", was: "x", tipp: "", quellen: [] }];
let posts = 0; const res = [];
const w = new JSDOM(html, { runScripts: "dangerously", url: "https://kzr5wwhnyt-oss.github.io/markt-cockpit/?p=simon", pretendToBeVisual: true,
  beforeParse(w) {
    w.fetch = async (u, o) => { u = String(u); if (o && o.method === "POST") { posts++; return { ok: true, json: async () => ({}) }; }
      if (u.includes("live.json")) return { ok: true, json: async () => JSON.parse(JSON.stringify(LV)) };
      return { ok: false, status: 404, json: async () => ({}), text: async () => "" }; };
    w.localStorage.setItem("ck.person", JSON.stringify("simon")); w.localStorage.setItem("ck.help", "1");
    w.scrollTo = () => {}; w.HTMLElement.prototype.scrollIntoView = function () {};
    w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder; Object.defineProperty(w, "crypto", { value: require("crypto").webcrypto });
    w.matchMedia = () => ({ matches: false, addEventListener() {} });
  } }).window;
const d = w.document, T = (s) => (d.querySelector(s) || { textContent: "" }).textContent.replace(/\s+/g, " ").trim();
const ok = (b, t) => res.push((b ? "OK    | " : "FEHLT | ") + t);
setTimeout(() => {
  w.eval("showTab('meldungen')");
  const karten = [...d.querySelectorAll("#meld .mcard")].map((k) => k.id);
  ok(karten.join() === "m-f1,m-d1", "nur Aktuelles, je Aktie die neueste: " + karten.join());
  ok(/2 ältere oder überholte Meldungen ausgeblendet/.test(T("#meld")), "Hinweis auf Ausgeblendetes");
  ok(/Bei Trade Republic vermutlich nicht handelbar/.test(T("#m-d1")) && !/Trade Republic/.test(T("#m-f1")), "Trade-Republic-Hinweis nur bei markierter Meldung");
  ok(/Frühsignal/.test(T("#m-f1 .mtyp")) && /2\. Tag in Folge im Plus · \+12,3 % in 5 Handelstagen/.test(T("#m-f1")), "Frühsignal-Karte mit Serie");
  ok(d.querySelector("#m-f1 details.mdet").open && /Spekulatives Long/.test(T("#m-f1")) && /LONG/.test(T("#m-f1 .dir")), "Tipp beim Frühsignal gleich offen");
  w.eval("state.mf = 'sprung'; renderMeldungen()");
  ok([...d.querySelectorAll("#meld .mcard")].length === 1, "Filter Kurssprünge enthält Frühsignale");
  ok(posts === 0, "nichts gesendet");
  console.log(res.join("\n")); console.log(res.filter((x) => x.startsWith("FEHLT")).length + " FEHLT"); process.exit(0);
}, 2500);
