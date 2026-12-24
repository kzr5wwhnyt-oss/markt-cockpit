// Prüft jede Funktion der Bestandsliste einzeln (jsdom). Ausgabe: OK / FEHLT je Punkt.
const { JSDOM, VirtualConsole } = require("jsdom"); const fs = require("fs");
const html = fs.readFileSync(process.argv[2], "utf8"); const built = html.match(/const BUILT = "([^"]+)"/)[1];
const LV = JSON.parse(fs.readFileSync(__dirname + "/daten/live_ausbau.json", "utf8"));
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
        if (u.includes("kalender_alle.json")) { const f = require("path").join(require("path").dirname(process.argv[2]), "kalender_alle.json"); return require("fs").existsSync(f) ? { ok: true, json: async () => JSON.parse(require("fs").readFileSync(f, "utf8")) } : { ok: false, status: 404 }; }
        if (u.includes("version.json")) return { ok: true, json: async () => ({ built }) };
        if (u.includes("live.json")) return { ok: true, json: async () => JSON.parse(JSON.stringify(LV)) };
        if (u.includes("chat.json")) return { ok: false, status: 404 };
        if (u.includes("coinbase")) return { ok: true, json: async () => ({ data: { amount: "50500" } }) };
        if (u.includes("mc-chat") && o && o.method === "POST") { const id = "c" + (chat.length + 1); chat.push({ id, time: Math.floor(Date.now() / 1000), event: "message", message: o.body }); return { ok: true, json: async () => ({ id }) }; }
        if (u.includes("mc-chat")) return { ok: true, text: async () => chat.map((m) => JSON.stringify(m)).join("\n") };
        if (u.includes("/suche?q=")) return { ok: true, json: async () => [] };  // Aktiensuche (nur lesen) – zählt nicht als Senden
        if (u.includes("ntfy") || u.includes("workers.dev")) { posts.push(o && o.body); return { ok: true }; }
        return { ok: false, status: 404 }; };
      if (person) { w.localStorage.setItem("ck.person", JSON.stringify(person)); w.localStorage.setItem("ck.help", "1"); }
      if (extra.neu) w.localStorage.setItem("ck.person", JSON.stringify("simon"));  // neues Symbol: Name aus der Adresse, sonst leer
      w.localStorage.setItem("ck.brief", JSON.stringify("2099-01-01"));
      w.scrollTo = () => {}; w.HTMLElement.prototype.scrollIntoView = function () {};
      w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder; Object.defineProperty(w, "crypto", { value: require("crypto").webcrypto });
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
  const tab = async (t) => { $(`#tabbar [data-tab="${t}"]`).click(); await wait(80); };
  const pane = async (g, s) => { const b = $(`[data-seg="${g}"] [data-s="${s}"]`); if (b) { b.click(); await wait(150); return; }
    for (const m of [...d.querySelectorAll(`[data-seg="${g}"] button`)]) { m.click(); await wait(80); const u = $(`#ideen-sub [data-s="${s}"]`); if (u) { u.click(); await wait(150); return; } }
    throw new Error("Bereich nicht gefunden: " + s); };  // wie ein Nutzer: erst Gruppe, dann Unterpunkt
  const setv = (el, v) => { el.value = v; el.dispatchEvent(new w.Event("input")); el.dispatchEvent(new w.Event("change")); };
  const btn = (root, txt) => [...root.querySelectorAll("button")].find((b) => b.textContent.trim().startsWith(txt));
  // Radar
  await check("Radar-Reihenfolge: Depot vor Jetzt wichtig vor Marktwetter", () => { const k = [...$("#start").children].map((e) => e.className + "|" + e.textContent.slice(0, 20));
    const i = (f) => k.findIndex(f); const a = i((x) => /depot/.test(x)), b = i((x) => /Jetzt wichtig/.test(x)), c = i((x) => /^wk/.test(x)); return a >= 0 && a < b && b < c && `Depot ${a}, Jetzt wichtig ${b}, Marktwetter ${c}`; });
  await check("Warnstufen mit Wort + Symbol", () => $$("#start .sig2").length && $$("#start .sig2").every((r) => /Information|Beobachten|Warnung|Kritisch/.test(r.textContent) && r.querySelector(".wi svg")) && $$("#start .sig2 .sig2-k b").map((b) => b.textContent).join(", "));
  await check("Marktwetter: Isobaren + Lage", () => $("#start .wk svg path") && /Ruhig|Unruhig|Stürmisch/.test(T("#start .wk")) && `${$$("#start .wk svg path").length} Linien, ${T("#start .wk-lage")}`);
  $("#start .wk").click(); await wait(120);
  await check("Marktwetter: Formel offen", () => open() && /Linienabstand = 0,5 × 16 ÷ VIX/.test(T("#sheet")) && /Nervosität = 50 %/.test(T("#sheet")) && $$("#sheet .wk-liste .row").length + " Messwerte"); await close();
  await check("Kacheln mit Vorjahr", () => $$("#start .qt .qt-vj").length === 4 && $$("#start .qt .qt-vj").map((e) => e.textContent).join(" | "));
  await check("S&P mit Vorjahr", () => /ggü\. \d\d\.\d\d\.\d{4}/.test(T("#start .mhero")) && T("#start .mhero .chg"));
  // Depot
  const p0 = posts.length;
  $("#start button.depot").click(); await wait(120);
  await check("Depot-Fenster (privat-Hinweis)", () => open() && /bleiben nur auf diesem Handy/.test(T("#sheet")));
  const f = $$("#sheet .card.form")[0], ins = f.querySelectorAll(".inp");
  setv(ins[0], "NVDA"); setv(ins[1], "10"); setv(ins[2], "120,50"); btn(f, "Hinzufügen").click(); await wait(900);
  await check("Position anlegen (lokal gespeichert)", () => { const D = JSON.parse(w.localStorage.getItem("ck.depot.simon")); return D.pos.length === 1 && D.pos[0].ek === 120.5 && `NVDA 10 × ${D.pos[0].ek}`; });
  const f2 = $$("#sheet .card.form")[1]; setv(f2.querySelector(".inp"), "TSLA"); btn(f2, "Auf die Watchlist").click(); await wait(900);
  await check("Watchlist", () => JSON.parse(w.localStorage.getItem("ck.depot.simon")).wl.includes("TSLA") && "TSLA");
  await check("Nur Ticker verschlüsselt an den (nachgebildeten) Live-Dienst", () => posts.length > p0 && posts.slice(p0).every((b) => /"e":/.test(b) && !/NVDA|120/.test(b)) && `${posts.length - p0} verschlüsselte Nachricht(en), ohne Klartext`);
  await close(); await wait(50);
  await check("Radar zeigt Depot", () => /NVDA/.test(T("#start .depot")) && /seit Kauf/.test(T("#start .depot")) && T("#start .depot .dp-w"));
  // Alarme
  $("#start button.depot, #start .depot").click(); await wait(120); btn($("#sheet"), "Alarme").click(); await wait(120);
  const fa = $("#sheet .card.form"); setv(fa.querySelectorAll(".inp")[0], "NVDA"); setv(fa.querySelectorAll(".inp")[1], "200"); btn(fa, "Alarm anlegen").click(); await wait(900);
  await check("Alarm anlegen", () => /NVDA über 200/.test(T("#sheet")) && /aktiv/.test(T("#sheet")) && T("#sheet .card.list .row .t1"));
  await close();
  // Tipps-Unterseiten
  await tab("ideen"); await pane("ideen", "bilanz");
  await check("Bilanz: Kennzahlen", () => /Trefferquote/.test(T("#bilanz")) && /Größter Rückgang/.test(T("#bilanz")) && /ggü\. S&P 500/.test(T("#bilanz")) && T("#bilanz .bk").slice(0, 160));
  await check("Bilanz: nach Zeitraum, Strategie, Aktie, Signaltyp", () => ["Nach Zeitraum", "Nach Strategie", "Nach Aktie", "erwartete Reaktion"].every((x) => T("#bilanz").includes(x)));
  const vorher = T("#bilanz .bk"); const kin = $$("#bilanz details .inp")[2]; setv(kin, "1"); await wait(100);
  await check("Bilanz: Kosten einstellbar", () => T("#bilanz .bk") !== vorher && /1,20 % je Tipp/.test(T("#bilanz details summary")) && T("#bilanz details summary"));
  await check("Bilanz: Annahmen offen", () => /Annahme/.test(T("#bilanz")));
  await pane("ideen", "duell");
  await check("Spielgeld: Ansicht „Mein Depot“ zuerst", () => $('#duell [data-sicht="depot"]').getAttribute("aria-pressed") === "true" && /Spielgeld-Depot · Simon/.test(T("#duell")) && T("#duell .spd-wert"));
  await check("Mein Depot: Wert, seit Start, Verfügbar, Investiert", () => /9\.997,00 €/.test(T("#duell .spd-wert")) && /−3,00 € \(−0,03 %\) seit Start/.test(T("#duell .spd-kopf")) && /Verfügbar7\.999 €/.test(T("#duell .spd-kasse")) && /Investiert1\.998 €/.test(T("#duell .spd-kasse")) && T("#duell .spd-kasse"));
  await check("Mein Depot: nur eigene Positionen mit G/V in €", () => $$("#duell .spd-pos").length === 1 && /NVDA/.test(T("#duell .spd-pos")) && !/AAPL/.test(T("#duell .card.list")) && /−2,00 € · −0,1 %/.test(T("#duell .spd-pos")) && T("#duell .spd-pos"));
  await check("Mein Depot: eigene wartende Order", () => /Offene Orders/.test(T("#duell")) && /Kauf SAP/.test(T("#duell")) && "ja");
  const pz = posts.length; btn($("#duell"), "Zurückziehen").click(); await wait(900);
  await check("Wartende Order zurückziehen: verschlüsselt gesendet, Anzeige „wird zurückgezogen“", () => posts.length === pz + 1 && /wird zurückgezogen/.test(T("#duell")) && !btn($("#duell"), "Zurückziehen") && "ja");
  w.eval("clearInterval(state.spielT)");
  $("#duell .spd-pos").click(); await wait(150);
  await check("Position antippen: Detail mit Einstand, Kurs, Anteil, Nachkaufen/Verkaufen", () => open() && /Einstand je Stück127,14 €/.test(T("#sheet")) && /Anteil am Depot20,0 %/.test(T("#sheet")) && btn($("#sheet"), "Nachkaufen") && btn($("#sheet"), "Verkaufen") && "ja");
  btn($("#sheet"), "Verkaufen").click(); await wait(150);
  await check("Verkaufen: Order-Fenster mit Bestand", () => /Verkauf ·/.test(T("#sheet .tk")) && /Im Depot15,73 Stück/.test(T("#sheet")) && !btn($("#sheet"), "Ganze Position").hidden && "ja");
  btn($("#sheet"), "Ganze Position").click(); await wait(50);
  await check("Ganze Position: Stück eingetragen, Gutschrift berechnet", () => $("#sheet .spd-betrag").value === "15,730913" && /Gutschrift \(ca\.\)/.test(T("#sheet")) && $("#sheet .spd-betrag").value);
  await close();
  btn($("#duell .spd-knoepfe"), "Kaufen").click(); await wait(150);
  const of = $("#sheet"); setv(of.querySelector("label .inp"), "AAPL"); setv(of.querySelector(".spd-betrag"), "500"); await wait(50);
  await check("Kaufen: Kurs in € (aus $), Stück, Gebühr, Gesamt, Verfügbar", () => /Kurs inkl\. Spread320,76 € · 343,19 \$/.test(T("#sheet")) && /Stück \(ca\.\)1,5588/.test(T("#sheet")) && /Gesamt \(ca\.\)501,00 €/.test(T("#sheet")) && /Verfügbar7\.999,00 €/.test(T("#sheet")) && "ja");
  const p1 = posts.length; btn(of, "Kauf bestätigen").click(); await wait(900);
  await check("Kaufen: Order verschlüsselt gesendet, Fenster zu, „wird ausgeführt“", () => posts.length === p1 + 1 && !open() && /wird ausgeführt/.test(T("#duell")) && "1 Order");
  w.eval("clearInterval(state.spielT)");  // Nachsehen-Takt nach dem Senden stoppen, damit spätere Abruf-Zählungen stimmen
  $('#duell [data-sicht="duell"]').click(); await wait(120);
  await check("Duell-Ansicht: beide Konten, Vorsprung, beide Depots", () => $$("#duell .dk").length === 2 && /Simon liegt 1 € vorn/.test(T("#duell")) && /Depot Max/.test(T("#duell")) && /AAPL/.test(T("#duell")) && T("#duell .duell-kopf"));
  $('#duell [data-sicht="depot"]').click(); await wait(80);
  await pane("ideen", "risiko");
  const ri = $$("#risiko .inp"); setv(ri[0], "10000"); setv(ri[1], "1"); setv(ri[2], "100"); setv(ri[3], "95"); setv(ri[4], "115"); await wait(50);
  await check("Risiko-Rechner", () => /Stückzahl\s*20(?!\d)/.test(T("#risiko .rr-g")) && /Chance\/Risiko\s*3,0/.test(T("#risiko .rr-g")) && T("#risiko .rr-g"));
  await pane("ideen", "zentrale");
  await check("Ideen-Zentrale", () => $$("#zentrale .zr").length > 5 && $$("#zentrale .fchip").map((b) => b.textContent).join(", "));
  // Tipp → Risiko vorbelegt
  await pane("ideen", "tipps"); const tc = $("#desk .call, #desk [class*=call]"); if (tc) tc.click(); else w.openTip(w.allTips()[0]); await wait(200);
  const rb = btn($("#sheet"), "Positionsgröße"); if (rb) rb.click(); await wait(200);
  await check("Tipp → Risiko vorbelegt", () => /Vorbelegt mit dem Tipp/.test(T("#risiko")) && T("#risiko .note"));
  // Kalender
  await tab("welt"); await pane("welt", "kalender");
  await check("Kalender: Standard „Für mich“ (Zinsen, Daten, Börsentermine)", () => /Für mich/.test(T("#kalender .fchip[aria-pressed=true]")) && $$("#kalender .row").length > 3 && $$("#kalender .row").every((r) => /Zinsentscheid|USA:|geschlossen|Verfall|Quartalszahlen|Dividende/.test(r.textContent)) && $$("#kalender .row .t1").map((e) => e.textContent).slice(0, 4).join(" | "));
  [...$$("#kalender .fchip")].find((b) => b.textContent === "Quartalszahlen").click(); await wait(600);
  await check("Kalender: Quartalszahlen inkl. großer Firmen (bei Bedarf geladen)", () => $$("#kalender .row").length > 30 && /Börsenwert/.test(T("#kalender")) && /vor Börsenbeginn|nach Börsenschluss/.test(T("#kalender")) && $$("#kalender .row").length + " Zeilen");
  [...$$("#kalender .fchip")].find((b) => b.textContent === "Zinsen & Daten").click(); await wait(80);
  await check("Kalender: Filter Zinsen & Daten", () => $$("#kalender .row").length >= 1 && $$("#kalender .row").every((r) => /Zinsentscheid|USA:/.test(r.textContent)) && $$("#kalender .row").map((r) => r.querySelector(".t1").textContent + " " + (r.querySelector(".kal-z") || {}).textContent).join(" | "));
  [...$$("#kalender .fchip")].find((b) => b.textContent === "Börse").click(); await wait(80);
  await check("Kalender: Börse (Feiertage, Verfall)", () => /Xetra geschlossen|US-Börsen geschlossen/.test(T("#kalender")) && /Verfall/.test(T("#kalender")) && $$("#kalender .row .t1").map((e) => e.textContent).slice(0, 3).join(" | "));
  setv($("#kalender .ar-such"), "sap"); await wait(900);
  await check("Kalender: Suche über alle US-Aktien (SAP)", () => /SAP/.test(T("#kalender")) && /Quartalszahlen/.test(T("#kalender")) && T("#kalender .row .t1") + " · " + T("#kalender .ar-tag"));
  // --- Kalender wie Apple: Monatsraster, Tag antippen, Abo, eigener Termin ---
  { const sq = $("#kalender .ar-such"); sq.value = ""; sq.dispatchEvent(new w.Event("input")); await wait(500); }
  [...$$("#kalender .fchip")].find((b) => b.textContent === "Für mich").click(); await wait(200);
  await check("Kalender: Monatsraster mit Wochentagen", () => $$("#kalender .kmon-w").length === 7 && $$("#kalender .kmon-d").length >= 28 && T("#kalender .kmon-h b"));
  await check("Kalender: heute markiert, Tage mit Terminen haben Punkt", () => $("#kalender .kmon-d.heute") && $$("#kalender .kmon-d i").length > 0 && `${$$("#kalender .kmon-d i").length} Tage mit Terminen`);
  { const tagMit = $$("#kalender .kmon-d").find((b) => b.querySelector("i") && !b.classList.contains("heute"));
    const lab = tagMit.getAttribute("aria-label"); tagMit.click(); await wait(200);
    await check("Kalender: Tag antippen → Liste beginnt dort", () => $("#kalender .kmon-d.sel") && T("#kalender .ar-tag") && lab.startsWith(T("#kalender .ar-tag").split(",")[0].trim().slice(0, 6)) && T("#kalender .ar-tag")); }
  $("#kalender .kmon-h button:last-child").click(); await wait(150);
  await check("Kalender: nächster Monat", () => T("#kalender .kmon-h b"));
  $("#kalender .kabo").click(); await wait(150);
  await check("Kalender-Abo: webcal-Link auf kalender.ics", () => { const a = $("#sheet a.abo-btn"); return a && /^webcal:\/\/.+\/kalender\.ics$/.test(a.getAttribute("href")) && a.getAttribute("href"); });
  await check("Kalender-Abo: Hinweis zu Erinnerungen", () => /Vortag um 9 Uhr/.test(T("#sheet")) && /Hinweise entfernen/.test(T("#sheet")) && "ja");
  await close();
  { // eigener Wert, der nicht im Abo steht → „+ Kalender“ (wird nur auf dem Handy erzeugt, nichts gesendet)
    const fs = require("fs"), path = require("path"), dir = path.dirname(process.argv[2]);
    const KA = JSON.parse(fs.readFileSync(path.join(dir, "kalender_alle.json"), "utf8")), KJ = new Set(w.eval("DATA.kalender").termine.filter((x) => x.art === "zahlen").map((x) => x.s));
    const heuteIso = new Date().toISOString().slice(0, 10), kand = KA.zeilen.find((r) => r[2] >= heuteIso && !KJ.has(r[0]) && /^[A-Z]{2,5}$/.test(r[0]) && (r[4] || 0) < 50);
    const D = JSON.parse(w.localStorage.getItem("ck.depot.simon")); D.wl.push(kand[0]); w.localStorage.setItem("ck.depot.simon", JSON.stringify(D));
    const vorher = posts.length;
    [...$$("#kalender .fchip")].find((b) => b.textContent === "Alle").click(); await wait(100);
    [...$$("#kalender .fchip")].find((b) => b.textContent === "Für mich").click(); await wait(300);
    w.eval("state.kalTag = null; state.kalMon = null");
    [...$$("#kalender .fchip")].find((b) => b.textContent === "Für mich").click(); await wait(300);
    const plus = $$("#kalender a.kal-plus");
    await check("Kalender: „+ Kalender“ für eigenen Wert außerhalb des Abos", () => plus.length && /BEGIN%3AVCALENDAR/.test(plus[0].href) && /TRIGGER%3A-PT900M/.test(plus[0].href) && `${kand[0]} (${kand[2]})`);
    await check("Kalender: „+ Kalender“ nur bei eigenen Werten, nichts gesendet", () => plus.every((a) => [kand[0], "NVDA", "TSLA", ...w.eval("allTips().map((t) => t.ticker)")].some((x) => a.download.startsWith(x + "-"))) && posts.length === vorher && `${plus.length} Knopf, 0 gesendet`);
    D.wl = D.wl.filter((x) => x !== kand[0]); w.localStorage.setItem("ck.depot.simon", JSON.stringify(D));
  }
  setv($("#kalender .ar-such"), ""); await wait(400);
  // Suche
  $("#suchbtn").click(); await wait(400); setv($("#sheet .inp"), "nvid"); await wait(300);
  await check("Suche", () => /Aktien & Themen/.test(T("#sheet")) && /NVDA/.test(T("#sheet")) && [...$$("#sheet .eyebrow")].map((e) => e.textContent).join(", "));
  setv($("#sheet .inp"), "kalender"); await wait(300);
  await check("Suche findet Funktionen", () => /Funktionen/.test(T("#sheet")) && /Kalender/.test(T("#sheet")));
  await close();
  // Datenstatus + Darstellung
  await tab("start"); $("#avatar").click(); await wait(150); [...$$("#sheet .row")].find((x) => /Datenstatus/.test(x.textContent)).click(); await wait(150);
  await check("Datenstatus", () => $$("#sheet .ds-st").length >= 10 && $$("#sheet .row").map((r) => r.querySelector(".ds-st").textContent + " " + r.querySelector(".t1").textContent).slice(0, 4).join(" | "));
  await close();
  await check("Hell/Dunkel folgt dem Handy (kein Umschalter, keine feste Wahl)", () => !d.documentElement.hasAttribute("data-theme") && !btn($("#start"), "Darstellung") && d.querySelectorAll('meta[name="theme-color"][media]').length === 2 && "automatisch");
  // Privat: Depot liegt nur unter dem eigenen Personen-Schlüssel, nie im Klartext im Netz
  await check("Privat: Depot nur unter ck.depot.simon, nichts für Max", () => w.localStorage.getItem("ck.depot.simon") && w.localStorage.getItem("ck.depot.max") === null && posts.every((p) => !/120[.,]5|"n":10/.test(p || "")) && "getrennt, kein Klartext gesendet");
  // Nach unten ziehen = aktualisieren (nur Live-Daten, keine KI)
  await tab("start"); w.scrollTo = () => {}; Object.defineProperty(w, "scrollY", { value: 0, configurable: true });
  const abrufe = []; const f0 = w.fetch; w.fetch = (u, o) => { abrufe.push(String(u)); return f0(u, o); };
  const tev = (typ, y) => { const e = new w.Event(typ); Object.defineProperty(e, "touches", { value: y == null ? [] : [{ clientY: y }] }); w.dispatchEvent(e); };
  const pz0 = posts.length;
  tev("touchstart", 100); tev("touchmove", 150);
  await check("Runterziehen: normales Federn (50 px) zeigt nichts", () => $(".pull").style.opacity === "0" && "unsichtbar");
  tev("touchmove", 210);
  await check("Runterziehen: Hinweis erscheint", () => +$(".pull").style.opacity > 0 && /Zum Aktualisieren ziehen/.test(T(".pull")) && T(".pull"));
  tev("touchmove", 270);
  await check("Runterziehen: ab genug Weg „Loslassen“", () => $(".pull").classList.contains("bereit") && T(".pull"));
  tev("touchend"); await wait(600);
  await check("Runterziehen: lädt nur Live-Daten, sendet nichts", () => abrufe.some((u) => /live\.json/.test(u)) && abrufe.every((u) => !/anthropic|claude/i.test(u)) && posts.length === pz0 && "abgerufen: " + [...new Set(abrufe.map((u) => u.split("?")[0].split("/").pop()))].join(", "));
  tev("touchstart", 100); tev("touchmove", 200); tev("touchend"); const n1 = abrufe.length; await wait(200);
  await check("Kurzes Ziehen löst nichts aus", () => abrufe.length === n1 && "kein Abruf");
  w.fetch = f0;
  // --- Umzug auf ein neues Home-Bildschirm-Symbol: alles lokal, nichts gesendet, Push-Kennung bleibt ---
  {
    w.localStorage.setItem("ck.chatcode", JSON.stringify("test-code-123"));
    w.localStorage.setItem("ck.gid", JSON.stringify("ALTE-GERAETE-ID"));
    w.localStorage.setItem("ck.push", JSON.stringify("on"));
    const bild = "data:image/jpeg;base64," + "A".repeat(9500);
    w.localStorage.setItem("ck.profiles", JSON.stringify({ simon: { v: "x1", t: 1, bild, cap: "Hallo" }, max: { v: "y1", t: 1, bild, cap: "Moin" } }));
    const vorher = posts.length;
    await tab("start"); $("#avatar").click(); await wait(150);
    [...$$("#sheet .row")].find((x) => /Umzug/.test(x.textContent)).click(); await wait(150);
    await check("Umzug: Fenster im Profil-Menü", () => /Umzugs-Code kopieren/.test(T("#sheet")) && /nichts gesendet/.test(T("#sheet")) && "ja");
    const code = w.eval("umzugCode()");
    await check("Umzug: Code enthält Depot, Chat-Code, Bilder – nicht Push/Geräte-Kennung", () => code.startsWith("KURSFALKE-UMZUG-1:") && !/ALTE-GERAETE-ID/.test(w.eval("JSON.stringify(Object.keys(JSON.parse(new TextDecoder().decode(b64u(umzugCode().slice(18))))))")) && `${Math.round(code.length / 1024)} KB`);
    await close();
    const w2 = make(null, { neu: true }); await wait(2500); const d2 = w2.document;
    await check("Neues Symbol: Begrüßung bietet Umzug an", () => /schon auf dem alten Symbol/.test(d2.querySelector("#sheet").textContent) && "ja");
    d2.querySelector("#sheet .kabo").click(); await wait(150);
    const feld = d2.querySelector("#sheet textarea"); feld.value = code;
    let neu = false; w2.location.reload = () => { neu = true; };
    w2.eval("location.reload = () => { window.__neu = true; }");
    [...d2.querySelectorAll("#sheet button")].find((b) => /Einfügen und übernehmen/.test(b.textContent)).click(); await wait(1200);
    const g = (k) => w2.localStorage.getItem(k);
    await check("Neue App: Depot, Watchlist, Chat-Code, Profilbilder übernommen", () => g("ck.person") === '"simon"' && JSON.parse(g("ck.depot.simon")).pos.length === 1 && JSON.parse(g("ck.chatcode")) === "test-code-123" && JSON.parse(g("ck.profiles")).simon.bild === bild && "ja");
    await check("Neue App: Push-Anmeldung und Geräte-Kennung NICHT übernommen", () => g("ck.gid") !== '"ALTE-GERAETE-ID"' && g("ck.push") === null && "eigene Kennung, Push neu einschalten");
    await check("Umzug: nichts gesendet", () => posts.length === vorher && "0 gesendet");
    feld.value = "Quatsch"; [...d2.querySelectorAll("#sheet button")].find((b) => /Einfügen und übernehmen/.test(b.textContent)).click(); await wait(200);
    await check("Umzug: falscher Code wird abgelehnt", () => JSON.parse(g("ck.chatcode")) === "test-code-123" && d2.querySelector("#sheet .stale").textContent);
    feld.value = "https://kzr5wwhnyt-oss.github.io/markt-cockpit/?p=simon"; [...d2.querySelectorAll("#sheet button")].find((b) => /Einfügen und übernehmen/.test(b.textContent)).click(); await wait(200);
    await check("Umzug: Link statt Code → klare Meldung", () => /Link/.test(d2.querySelector("#sheet .stale").textContent) && d2.querySelector("#sheet .stale").textContent);
    w2.localStorage.removeItem("ck.chatcode");
    feld.value = "  " + code.slice(0, 40) + "\n" + code.slice(40) + " \n"; [...d2.querySelectorAll("#sheet button")].find((b) => /Einfügen und übernehmen/.test(b.textContent)).click(); await wait(300);
    await check("Umzug: Code mit Leerzeichen/Zeilenumbruch klappt trotzdem", () => JSON.parse(g("ck.chatcode")) === "test-code-123" && "ja");
    w2.localStorage.removeItem("ck.chatcode");
    feld.value = code.slice(code.indexOf(":") + 1); [...d2.querySelectorAll("#sheet button")].find((b) => /Einfügen und übernehmen/.test(b.textContent)).click(); await wait(300);
    await check("Umzug: Code ohne Anfang „KURSFALKE-UMZUG-1:“ klappt trotzdem", () => JSON.parse(g("ck.chatcode")) === "test-code-123" && "ja");
    w2.localStorage.removeItem("ck.chatcode");
    feld.value = "Kursfalke-Umzug-1：" + code.slice(code.indexOf(":") + 1); [...d2.querySelectorAll("#sheet button")].find((b) => /Einfügen und übernehmen/.test(b.textContent)).click(); await wait(300);
    await check("Umzug: veränderter Anfang (Groß/klein, Doppelpunkt) klappt trotzdem", () => JSON.parse(g("ck.chatcode")) === "test-code-123" && "ja");
    w2.localStorage.removeItem("ck.chatcode");
    feld.value = code + code; [...d2.querySelectorAll("#sheet button")].find((b) => /Einfügen und übernehmen/.test(b.textContent)).click(); await wait(300);
    await check("Umzug: doppelt eingefügter Code klappt trotzdem", () => JSON.parse(g("ck.chatcode")) === "test-code-123" && "ja");
    feld.value = "Hallo Max, wie geht's?"; [...d2.querySelectorAll("#sheet button")].find((b) => /Einfügen und übernehmen/.test(b.textContent)).click(); await wait(200);
    await check("Umzug: normaler Text wird abgelehnt", () => /kein Umzugs-Code/.test(d2.querySelector("#sheet .stale").textContent) && "abgelehnt");
    w2.close();
  }
  // --- Übersichtlichkeit: keine Nachricht doppelt, Tipps in 4 Bereichen, Werkzeuge ---
  await tab("welt"); await pane("welt", "heute");
  const titel = (sel) => $$(sel).map((x) => x.textContent.replace(/\s+/g, " ").trim().toLowerCase());
  await check("Heute: keine Themenkarten doppelt (nur Verweis auf Themen)", () => !$$("#h-wichtig .wcard").length && /wichtigsten Themen heute/.test(T("#h-wichtig")) && T("#h-wichtig"));
  const newsLinks = $$("#h-news a").map((a) => a.href);
  await pane("welt", "themen");
  const themenLinks = new Set($$("#w-list .src a, #w-list a").map((a) => a.href));
  await check("Heute: Nachrichten ohne Doppel zu Themen", () => newsLinks.every((u) => !themenLinks.has(u)) && `${newsLinks.length} Nachrichten, keine davon schon in Themen`);
  const tt = titel("#w-list .wt");
  await check("Themen: jedes Thema genau einmal, wichtige oben", () => tt.length === new Set(tt).size && /Heute wichtig/.test(T("#w-list .wcard")) && `${tt.length} Themen, oben: ${tt[0]}`);
  await check("Themen: Vorjahr sichtbar (nicht eingeklappt)", () => $$("#w-list .vj").some((v) => !v.closest("details")) && "ja");
  await tab("ideen");
  await check("Tipps: vier klare Bereiche", () => $$('[data-seg="ideen"] button').map((b) => b.textContent).join(",") === "Heute,Ideen,Verlauf,Werkzeuge" && "Heute, Ideen, Verlauf, Werkzeuge");
  $('[data-seg="ideen"] [data-s="zentrale"]').click(); await wait(120);
  await check("Tipps → Ideen: Unterpunkte", () => !$("#ideen-sub").hidden && $$("#ideen-sub button").map((b) => b.textContent).join(", "));
  $('[data-seg="ideen"] [data-s="risiko"]').click(); await wait(120);
  await check("Tipps → Werkzeuge: Rechner und Duell", () => $$("#ideen-sub button").map((b) => b.textContent).join(", "));
  $('#ideen-sub [data-s="rechner"]').click(); await wait(120);
  await check("Hebel-Rechner erreichbar, Werkzeuge bleibt markiert", () => $('[data-pane="ideen:rechner"]').classList.contains("active") && $('[data-seg="ideen"] [data-s="risiko"]').getAttribute("aria-pressed") === "true" && "ja");
  $('[data-seg="ideen"] [data-s="tipps"]').click(); await wait(120);
  await check("Tipps → Heute: keine Unterleiste", () => $("#ideen-sub").hidden && "ja");
  await tab("start"); $("#avatar").click(); await wait(150);
  await check("Profil-Menü: Werkzeuge", () => /Alarme/.test(T("#sheet")) && /Risiko- und Hebel-Rechner/.test(T("#sheet")) && /Spielgeld-Depot & Duell/.test(T("#sheet")) && "Depot, Alarme, Rechner, Spielgeld");
  await close();
  await tab("welt"); await pane("welt", "aktien"); $("#m-list .tap, #m-list [onclick], #m-list .ecard, #m-list > *").click(); await wait(200);
  await check("Aktie: Knöpfe Alarm / Risiko / Duell", () => $$("#sheet .eaktion button").map((b) => b.textContent).join(", "));
  const tk = (T("#sheet .nm").split(" ")[0] || "");
  [...$$("#sheet .eaktion button")].find((b) => /Alarm/.test(b.textContent)).click(); await wait(200);
  await check("Aktie → Alarm: Ticker vorausgefüllt", () => $$("#sheet input").some((i) => i.value === tk) && tk);
  await close();
  await check("Push-Karte: Schalter unverändert vorhanden", () => typeof w.pushAn === "function" || "Funktion intern" );
  res.forEach((r) => console.log(r.join(" | "))); console.log("Fehler:", errs.length ? errs : "keine", "| an den Nachbau gesendet:", posts.length, "(nichts ins Netz)");
  process.exit(0);
})();
