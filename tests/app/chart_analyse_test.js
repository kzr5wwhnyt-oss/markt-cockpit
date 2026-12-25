// Chart-Analyse an echten Tageskerzen (Yahoo, Stand 24.12.2026) und an konstruierten Mustern. Kein Netz.
const fs = require("fs");
const tpl = fs.readFileSync(__dirname + "/../../cockpit/app_template.html", "utf8");
const block = tpl.slice(tpl.indexOf("/* CHART-ANALYSE START"), tpl.indexOf("/* CHART-ANALYSE ENDE */"));
const isNum = (v) => v !== null && v !== undefined && v !== "" && !isNaN(+v);
const f = (v, d = 2) => (+v).toLocaleString("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d });
const pxd = (v) => isNum(v) ? f(v, Math.abs(v) >= 1000 ? 0 : Math.abs(v) < 10 ? 4 : 2) : "—";
const pc = (v, d = 1) => (v > 0 ? "+" : v < 0 ? "−" : "") + f(Math.abs(v), d) + " %";
const { chartAnalyse, TA } = new Function("isNum", "pxd", "pc", "f", block + "; return { chartAnalyse, TA };")(isNum, pxd, pc, f);
let fehler = 0; const ok = (b, t) => { console.log((b ? "OK    | " : "FEHLT | ") + t); if (!b) fehler++; };
const lade = (s) => { const d = JSON.parse(fs.readFileSync(__dirname + `/daten/chart/${s}_1y.json`)); return d.t.map((t, i) => ({ t: t * 1000, o: d.o[i], h: d.h[i], l: d.l[i], c: d.c[i], v: d.v[i] })); };
// Grundrechnungen
ok(TA.sma([1, 2, 3, 4, 5], 3).join() === ",,2,3,4", "gleitender Durchschnitt");
const r = TA.rsi(Array.from({ length: 30 }, (_, i) => 100 + i), 14); ok(r[29] === 100, "RSI 100 bei nur steigenden Kursen");
// echte Werte
const alle = ["AMZN", "ALM", "NVDA", "RHM.DE", "INTC", "BTC-USD", "SAP.DE", "TOP"].map((s) => [s, chartAnalyse(lade(s))]);
ok(alle.every(([, A]) => A && A.text && A.muster.length && ["long", "short", "abwarten"].includes(A.richtung)), "jede Aktie bekommt einen Vorschlag mit Begründung");
ok(alle.every(([, A]) => A.sup.every((z) => z.p < A.px) && A.res.every((z) => z.p > A.px)), "Unterstützungen unter, Widerstände über dem Kurs");
ok(alle.every(([, A]) => !A.idee || (A.idee.richtung === "long" ? A.idee.stop < A.idee.einstieg && A.idee.ziel > A.idee.einstieg : A.idee.stop > A.idee.einstieg && A.idee.ziel < A.idee.einstieg)), "Stopp und Ziel auf der richtigen Seite");
ok(alle.every(([, A]) => !A.idee || A.idee.crv >= 1.2), "Ideen nur mit Chance/Risiko ≥ 1,2");
const R = Object.fromEntries(alle);
ok(R["RHM.DE"].trend === "ab" && R["RHM.DE"].richtung === "short" && /Ziel an der übernächsten Unterstützung bei 692,30/.test(R["RHM.DE"].text), "Rheinmetall: Abwärtstrend, Short-Idee mit Ziel 692,30");
ok(R.AMZN.trend === "auf" && R.AMZN.richtung === "abwarten" && /Widerstand bei 278,60/.test(R.AMZN.text) && /Schlusskurs über 287,20/.test(R.AMZN.text), "Amazon: Aufwärtstrend, Widerstand zu nah → abwarten mit Kaufbedingung");
ok(/Ausbruch über das 20-Tage-Hoch/.test(R.AMZN.muster.map((m) => m.t).join()), "Amazon: Ausbruch erkannt");
ok(/Überverkauft: RSI 19/.test(R.TOP.muster.map((m) => m.t).join()), "TOP Financial: überverkauft erkannt");
// konstruierte Muster
const kerze = (i, o, h, l, c, v = 1000) => ({ t: Date.UTC(2026, 0, 1) + i * 864e5, o, h, l, c, v });
const auf = Array.from({ length: 220 }, (_, i) => { const b = 50 + i * 0.25 + Math.sin(i / 6) * 2.5; return kerze(i, b - 0.3, b + 1, b - 1, b + 0.3); });
const A1 = chartAnalyse(auf); ok(A1.trend === "auf" && A1.linie && A1.linie.art === "auf", "konstruierter Aufwärtstrend mit Trendlinie unter den Tiefs");
const gc = Array.from({ length: 230 }, (_, i) => { const b = i < 200 ? 100 - i * 0.1 : 80 + (i - 200) * 2.2; return kerze(i, b, b + 0.5, b - 0.5, b + 0.2); });
ok(chartAnalyse(gc).muster.some((m) => /Golden Cross/.test(m.t)), "Golden Cross erkannt");
const ham = auf.slice(0, 120).map((k, i) => i > 110 ? kerze(i, 90 - (i - 110) * 2, 91 - (i - 110) * 2, 88 - (i - 110) * 2, 89 - (i - 110) * 2) : k);
ham.push(kerze(120, 70, 70.4, 64, 70.2));
ok(chartAnalyse(ham).muster.some((m) => /Hammer/.test(m.t)), "Hammer nach Kursrückgang erkannt");
ok(chartAnalyse(auf.slice(0, 20)) === null, "zu wenig Kerzen → keine Analyse (nichts erfunden)");
console.log(fehler + " FEHLT");
