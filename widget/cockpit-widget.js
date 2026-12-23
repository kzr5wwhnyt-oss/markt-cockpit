// Kursfalke (früher Markt-Cockpit) · Widget für Scriptable (iPhone)
// Wird vom kurzen Lade-Skript jedes Mal frisch geladen – Änderungen kommen automatisch.
// param: "simon" oder "max" (Widget-Parameter) – nur dafür, welche App-Ansicht sich beim Antippen öffnet.
const LIVE = "https://raw.githubusercontent.com/kzr5wwhnyt-oss/markt-cockpit/live/live.json";
const APP = "https://kzr5wwhnyt-oss.github.io/markt-cockpit/";
const C = { bg: new Color("#0b0b0e"), bg2: new Color("#16161b"), fg: new Color("#f3f1ec"), muted: new Color("#85858f"),
  up: new Color("#2be28a"), down: new Color("#ff4f5e"), accent: new Color("#ff6b1a") };
const IDX = [["^GSPC", "S&P 500"], ["^NDX", "Nasdaq"], ["^GDAXI", "DAX"], ["BTC-USD", "Bitcoin"]];
const person = String(param || "").trim().toLowerCase();
const appUrl = (hash) => APP + (person === "simon" || person === "max" ? "?p=" + person : "") + (hash || "");
const fam = config.widgetFamily || "medium";

const nf = (v, d) => { if (v === null || v === undefined || isNaN(v)) return "–"; const s = Math.abs(v).toFixed(d).replace(".", ","); return s.replace(/\B(?=(\d{3})+(?!\d))/g, "."); };
const pct = (v, d = 1) => (v === null || v === undefined || isNaN(v)) ? "–" : (v > 0.0499 ? "+" : v < -0.0499 ? "−" : "±") + nf(v, d) + " %";
const px = (v) => v >= 1000 ? nf(v, 0) : v >= 10 ? nf(v, 2) : nf(v, 3);
const col = (v) => v > 0.0499 ? C.up : v < -0.0499 ? C.down : C.muted;
const RICHT = { steigt: "▲", faellt: "▼", gemischt: "◆" };
const kurz = (s) => String(s || "").replace("=X", "").replace("-USD", "").replace("=F", "").replace("^", "");

let L = null, fehler = null;
const fm = FileManager.local(), cache = fm.joinPath(fm.cacheDirectory(), "cockpit-live.json");
try { L = await new Request(LIVE).loadJSON(); fm.writeString(cache, JSON.stringify(L)); }
catch (e) { fehler = e; if (fm.fileExists(cache)) L = JSON.parse(fm.readString(cache)); }

const Q = (L && L.q) || {};
const wichtig = (m) => ({ hoch: 3, mittel: 2, gering: 0 }[(m.impact || {}).staerke] ?? 1) + (m.schnell ? 1 : 0) + (m.typ === "deal" ? 1 : 0)
  + Math.min(2, Math.abs(m.p || 0) / 8) - (Date.now() - new Date(m.z)) / 864e5 * 1.5;
const signale = ((L && L.meldungen) || []).slice().sort((a, b) => wichtig(b) - wichtig(a));
const tipps = ((L && L.tipps && L.tipps.liste) || []);
const stand = L && L.stand ? new Date(L.stand) : null;
const zeit = stand ? stand.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }) : "–";

function text(st, t, size, color, bold, lines) {
  const x = st.addText(String(t)); x.font = bold ? Font.boldSystemFont(size) : Font.systemFont(size); x.textColor = color || C.fg;
  if (lines) x.lineLimit = lines; x.minimumScaleFactor = 0.75; return x;
}
function mono(st, t, size, color, bold) { const x = st.addText(String(t)); x.font = bold ? Font.boldMonospacedSystemFont(size) : Font.regularMonospacedSystemFont(size); x.textColor = color || C.fg; x.minimumScaleFactor = 0.7; x.lineLimit = 1; return x; }
function idxRow(st, id, name, size) {
  const q = Q[id]; const r = st.addStack(); r.centerAlignContent();
  text(r, name, size, C.muted, false, 1); r.addSpacer();
  mono(r, q ? pct(q[1], 1) : "–", size, q ? col(q[1]) : C.muted, true);
}
function kopf(w, titel) {
  const h = w.addStack(); h.centerAlignContent();
  const d = h.addText("●"); d.font = Font.boldSystemFont(9); d.textColor = C.accent; h.addSpacer(4);
  text(h, titel, 11, C.fg, true, 1); h.addSpacer(); mono(h, zeit, 9, C.muted);
}
function signalZeile(st, m, size, mitErwartung) {
  const s = st.addStack(); s.layoutHorizontally(); s.url = appUrl("#m=" + encodeURIComponent(m.id));
  const I = m.impact || {}; const pf = I.richtung ? RICHT[I.richtung] : (m.p > 0 ? "▲" : m.p < 0 ? "▼" : "•");
  const c = I.richtung === "steigt" ? C.up : I.richtung === "faellt" ? C.down : (m.p > 0 ? C.up : m.p < 0 ? C.down : C.muted);
  const a = s.addText(pf); a.font = Font.boldSystemFont(size - 1); a.textColor = c; s.addSpacer(5);
  const v = s.addStack(); v.layoutVertically();
  text(v, (m.schnell ? "⚡ " : "") + m.titel, size, C.fg, true, 2);
  if (mitErwartung && I.erwartet) text(v, I.erwartet, size - 2, C.muted, false, 1);
}
function hintergrund(w) {
  const g = new LinearGradient(); g.colors = [new Color("#1a100a"), C.bg]; g.locations = [0, 0.6]; w.backgroundGradient = g;
  w.url = appUrl("");
  w.refreshAfterDate = new Date(Date.now() + 15 * 60e3);
}

let w;
if (fam === "accessoryCircular") {
  w = new ListWidget(); const q = Q["^GSPC"]; w.addAccessoryWidgetBackground = true; w.url = appUrl("");
  const s = w.addStack(); s.layoutVertically(); s.centerAlignContent();
  const a = s.addText("S&P"); a.font = Font.boldSystemFont(10); a.centerAlignText();
  const b = s.addText(q ? pct(q[1], 1).replace(" %", "%") : "–"); b.font = Font.boldSystemFont(12); b.minimumScaleFactor = 0.6; b.centerAlignText();
} else if (fam === "accessoryInline") {
  w = new ListWidget(); const q = Q["^GSPC"], m = signale[0]; w.url = appUrl("");
  w.addText(`S&P ${q ? pct(q[1], 1) : "–"}${m ? " · " + m.titel : ""}`);
} else if (fam === "accessoryRectangular") {
  w = new ListWidget(); w.url = appUrl("");
  const r = w.addStack(); [["^GSPC", "S&P"], ["^GDAXI", "DAX"]].forEach(([id, n], i) => { const q = Q[id]; if (i) r.addSpacer(6);
    const t = r.addText(`${n} ${q ? pct(q[1], 1) : "–"}`); t.font = Font.boldSystemFont(11); t.minimumScaleFactor = 0.7; });
  const m = signale[0];
  if (m) { const t = w.addText((m.schnell ? "⚡ " : "") + m.titel); t.font = Font.systemFont(11); t.lineLimit = 2; t.minimumScaleFactor = 0.8; }
} else if (fam === "small") {
  w = new ListWidget(); hintergrund(w); w.setPadding(12, 13, 12, 13);
  const q = Q["^GSPC"];
  text(w, "S&P 500", 11, C.muted, true, 1);
  mono(w, q ? pct(q[1], 2) : "–", 22, q ? col(q[1]) : C.muted, true);
  mono(w, q ? px(q[0]) : "", 10, C.muted);
  w.addSpacer();
  IDX.slice(1).forEach(([id, n]) => { idxRow(w, id, n, 11); w.addSpacer(2); });
  w.addSpacer(3); mono(w, (fehler ? "offline · " : "") + zeit, 8, C.muted);
} else if (fam === "medium") {
  w = new ListWidget(); hintergrund(w); w.setPadding(12, 14, 12, 14);
  kopf(w, "Kursfalke"); w.addSpacer(8);
  const row = w.addStack(); row.topAlignContent();
  const li = row.addStack(); li.layoutVertically(); li.size = new Size(104, 0);
  IDX.forEach(([id, n]) => { idxRow(li, id, n, 11); li.addSpacer(4); });
  row.addSpacer(12);
  const re = row.addStack(); re.layoutVertically();
  signale.slice(0, 2).forEach((m, i) => { if (i) re.addSpacer(6); signalZeile(re, m, 11, false); });
  if (!signale.length) text(re, "Gerade ruhig – der Radar prüft jede Minute.", 11, C.muted, false, 3);
} else {
  w = new ListWidget(); hintergrund(w); w.setPadding(14, 15, 14, 15);
  kopf(w, "Kursfalke"); w.addSpacer(10);
  const g = w.addStack();
  IDX.forEach(([id, n], i) => { if (i) g.addSpacer(); const q = Q[id]; const c = g.addStack(); c.layoutVertically();
    text(c, n, 10, C.muted, false, 1); mono(c, q ? pct(q[1], 1) : "–", 13, q ? col(q[1]) : C.muted, true); });
  w.addSpacer(12); text(w, "JETZT WICHTIG", 9, C.accent, true, 1); w.addSpacer(5);
  signale.slice(0, 3).forEach((m, i) => { if (i) w.addSpacer(7); signalZeile(w, m, 12, true); });
  if (tipps.length) {
    w.addSpacer(12); text(w, "TIPPS", 9, C.accent, true, 1); w.addSpacer(5);
    const t = w.addStack();
    tipps.slice(0, 4).forEach((x, i) => { if (i) t.addSpacer(); const c = t.addStack(); c.layoutVertically(); c.url = appUrl("#ideen");
      const lg = x.richtung === "long"; const s = (x.call_kurs && x.kurs) ? (x.kurs / x.call_kurs - 1) * 100 * (lg ? 1 : -1) : null;
      mono(c, (lg ? "▲ " : "▼ ") + kurz(x.ticker), 11, lg ? C.up : C.down, true); mono(c, s === null ? pct(x.tag_pct, 1) : pct(s, 1), 10, s === null ? col(x.tag_pct) : col(s)); });
  }
  const ins = ((L && L.insider && L.insider.liste) || [])[0];
  if (ins) { w.addSpacer(10); const r = w.addStack(); text(r, "INSIDER ", 9, C.accent, true, 1);
    text(r, `${ins.s}: ${ins.wer} kauft für ${nf(ins.wert / 1e6, 1)} Mio. $`, 10, C.muted, false, 1); }
  w.addSpacer();
  mono(w, `Stand ${zeit}${fehler ? " · offline" : ""}`, 8, C.muted);
}

if (config.runsInWidget) Script.setWidget(w);
else if (fam === "small") await w.presentSmall(); else if (fam === "large" || fam === "extraLarge") await w.presentLarge(); else await w.presentMedium();
Script.complete();
