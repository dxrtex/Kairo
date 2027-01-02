// Rückblick (2.1.2027): vergibt den Kairo-Score mit derselben Rechnung wie die App (Kriterien und Deckel aus site/index.html)
// für jeden historischen Stichtag und wertet die Rendite der folgenden 12 Monate aus.
//   node tools/rueckblick.js site/index.html rb_all.json > rueckblick.md
// Ohne historische Analysten-Schätzungen fehlt der Bereich „Forecast“: Score = Mittel aus Qualität und Bewertung.
const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf8");
const pick = (a, b) => { const i = src.indexOf(a), j = src.indexOf(b, i); if (i < 0 || j < 0) throw new Error("Stelle fehlt: " + a); return src.slice(i, j); };
let code = pick("const VC_CRIT = [", "const VC_AREA") + pick("const A_B =", "// REITs") + pick("const vcReit =", "\n") + "\n" + src.match(/const VC_CYC = [^\n]*/)[0] + "\n";
let CUR = null; const getJson = () => CUR;
eval(code.replace(/^const (VC_CRIT|vcPs|vcMedK|A_B|VC_SCW|vcReit|VC_CYC) =/gm, "var $1 =").replace(/^let VC_PSM/m, "var VC_PSM").replace(/^function (vcPsMed|vcScore)/gm, "var $1 = function"));

const rows = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const med = a => { const s = a.slice().sort((x, y) => x - y), n = s.length; return n ? (n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2) : null; };
const mean = a => a.length ? a.reduce((s, x) => s + x, 0) / a.length : null;
const win = r => Math.max(-1, Math.min(3, r));                    // Ausreißer (Verzehnfachung) gekappt bei +300 %

// Stichtag → {med, by} wie vc.json (Branchen-Mediane wie backend/valuecheck.combine)
const byD = {};
for (const x of rows) (byD[x.d] = byD[x.d] || []).push(x);
const res = [];                                                     // [d, t, score, roh, A, R-Liste, r12, capK, mc]
for (const [d, L] of Object.entries(byD).sort()) {
  const by = {}; L.forEach(x => by[x.t] = x.o);
  const M = {};
  for (const key of ["ind", "sec"]) {
    const g = {}; L.forEach(x => { const k = x.o[key]; if (k) (g[k] = g[k] || []).push(x.o); });
    for (const [k, xs] of Object.entries(g)) { if (xs.length < 8) continue; const m = {};
      for (const f of ["fpe", "p_fcf", "ev_ebitda", "om", "roic", "pb", "roe"]) { const v = xs.map(o => o[f]).filter(v => v != null); if (v.length >= 8) m[f] = med(v); }
      M[key + ":" + k] = m; }
  }
  CUR = { med: M, by }; VC_PSM = null;
  for (const x of L) {
    const o = x.o; if (o.r12 == null || !(o.mc >= 5e8)) continue;    // Größe zum damaligen Zeitpunkt: ab 0,5 Mrd. USD
    const S = vcScore(o, {}); if (!S || S.reit) continue;
    const A = S.A, need = o.fin ? { q: 2, b: 2 } : { q: 4, b: 3 }, min = o.fin ? { q: 1, b: 1 } : { q: 2, b: 2 };
    if (!["q", "b"].every(a => A[a] && A[a].n >= min[a])) continue;
    const prov = ["q", "b"].some(a => A[a].n < need[a]);
    const raw = Math.round((A.q.y / A.q.n + A.b.y / A.b.n) / 2 * 100);
    const slide = top => Math.round(top - (100 - raw) / 5);
    // Deckel wie in der App; Zykliker-Hoch ohne Schätzungen immer die strenge Variante (Wachstum nicht bekannt)
    const kinds = [prov ? ["prov", 74] : null, A.b.y / A.b.n < .5 ? ["cheap", slide(54)] : null, S.peak ? ["cyc54", slide(54)] : null].filter(Boolean);
    const capK = kinds.length ? kinds.reduce((a, b) => b[1] < a[1] ? b : a) : null;
    const t = capK && raw > capK[1] ? capK[1] : raw;
    res.push({ d, tk: x.t, s: t, raw, q: A.q.y / A.q.n, b: A.b.y / A.b.n, R: S.R.filter(r => r.ok != null && r.a !== "f").map(r => [r.l, r.ok]), r: win(o.r12), cap: capK && raw > capK[1] ? capK[0] : "", sec: o.sec, mc: o.mc, r36: o.r36 == null ? null : Math.max(-1, Math.min(6, o.r36)) });
  }
}

// Auswertung: Rendite über dem Durchschnitt aller bewerteten Aktien desselben Stichtags („Mehrrendite“)
function report(res, title, neutral) {
const dates = [...new Set(res.map(x => x.d))].sort();
const avgD = {}; dates.forEach(d => avgD[d] = mean(res.filter(x => x.d === d).map(x => x.r)));
const avgS = {}; if (neutral) { const g = {}; res.forEach(x => { const k = x.d + '|' + x.sec; (g[k] = g[k] || []).push(x.r); }); for (const k in g) avgS[k] = mean(g[k]); }
res.forEach(x => x.ex = x.r - (neutral && x.sec ? avgS[x.d + '|' + x.sec] : avgD[x.d]));
const big = res.filter(x => x.r >= 2.5).map(x => x.tk + " " + x.d + " " + (x.r * 100).toFixed(0) + " %");
const out = [];
const pct = v => v == null ? "–" : (v >= 0 ? "+" : "−") + Math.abs(v * 100).toFixed(1).replace(".", ",") + " %";

out.push(`# ${title}`, ``, `${res.length} Aktien-Stichtage · ${dates.length} Stichtage (${dates[0]} bis ${dates[dates.length - 1]}) · Ø ${Math.round(res.length / dates.length)} Aktien je Stichtag`, ``);
const bands = [["Überzeugt · ab 75", x => x.s >= 75], ["65–74", x => x.s >= 65 && x.s < 75], ["55–64", x => x.s >= 55 && x.s < 65], ["40–54", x => x.s >= 40 && x.s < 55], ["unter 40", x => x.s < 40]];
const table = (title, B, L) => {
  out.push(`## ${title}`, ``, `| Gruppe | Anteil | Ø Rendite 12 M. | Ø Mehrrendite | Median Mehrrendite | Trefferquote (schlägt Ø) | Stichtage mit Mehrrendite |`, `|---|---|---|---|---|---|---|`);
  for (const [n, f] of B) { const xs = L.filter(f); if (!xs.length) continue;
    const perD = dates.map(d => mean(xs.filter(x => x.d === d).map(x => x.ex))).filter(v => v != null);
    out.push(`| ${n} | ${(xs.length / L.length * 100).toFixed(0)} % | ${pct(mean(xs.map(x => x.r)))} | ${pct(mean(xs.map(x => x.ex)))} | ${pct(med(xs.map(x => x.ex)))} | ${(xs.filter(x => x.ex > 0).length / xs.length * 100).toFixed(0)} % | ${perD.filter(v => v > 0).length} von ${perD.length} |`); }
  out.push(``);
};
table("Nach Score (wie in der App eingestuft)", bands, res);
table("Nach Score – erste Hälfte (bis 2018)", bands, res.filter(x => x.d < "2019"));
table("Nach Score – zweite Hälfte (ab 2019)", bands, res.filter(x => x.d >= "2019"));
const q5 = [["Qualität sehr hoch (≥ 80 %)", x => x.q >= .8], ["Qualität mittel", x => x.q >= .5 && x.q < .8], ["Qualität niedrig (< 50 %)", x => x.q < .5]];
table("Nur Bereich Qualität", q5, res);
const b5 = [["Bewertung günstig (≥ 67 %)", x => x.b >= .67], ["Bewertung mittel", x => x.b >= .34 && x.b < .67], ["Bewertung teuer (< 34 %)", x => x.b < .34]];
table("Nur Bereich Bewertung", b5, res);
// Rangkorrelation je Stichtag (Spearman): > 0 = höherer Score, höhere Rendite
const rank = a => { const o = a.map((v, i) => [v, i]).sort((x, y) => x[0] - y[0]), r = Array(a.length); let i = 0;
  while (i < o.length) { let j = i; while (j + 1 < o.length && o[j + 1][0] === o[i][0]) j++; for (let k = i; k <= j; k++) r[o[k][1]] = (i + j) / 2; i = j + 1; } return r; };
const ic = dates.map(d => { const xs = res.filter(x => x.d === d); const a = rank(xs.map(x => x.s)), b = rank(xs.map(x => x.r)), ma = mean(a), mb = mean(b);
  const cov = mean(a.map((v, i) => (v - ma) * (b[i] - mb))), sa = Math.sqrt(mean(a.map(v => (v - ma) ** 2))), sb = Math.sqrt(mean(b.map(v => (v - mb) ** 2))); return [d, cov / sa / sb]; });
out.push(`## Rangkorrelation Score ↔ Rendite je Stichtag`, ``, `Ø ${ic.length ? mean(ic.map(x => x[1])).toFixed(3).replace(".", ",") : "–"} · positiv an ${ic.filter(x => x[1] > 0).length} von ${ic.length} Stichtagen (Profi-Faktoren liegen typischerweise bei 0,02–0,06)`, ``,
  ic.map(([d, v]) => `${d}: ${v.toFixed(3).replace(".", ",")}`).join(" · "), ``);
// Einzelkriterien: erfüllt vs. nicht erfüllt
out.push(`## Einzelkriterien`, ``, `| Kriterium | geprüft | erfüllt | Ø Mehrrendite erfüllt | Ø Mehrrendite nicht erfüllt | Unterschied | Stichtage besser |`, `|---|---|---|---|---|---|---|`);
const crit = {}; res.forEach(x => x.R.forEach(([l, ok]) => { (crit[l] = crit[l] || []).push([ok, x.ex, x.d]); }));
for (const [l, xs] of Object.entries(crit).sort((a, b) => b[1].length - a[1].length)) { if (xs.length < 300) continue;
  const y = xs.filter(v => v[0]).map(v => v[1]), n = xs.filter(v => !v[0]).map(v => v[1]);
  const better = dates.filter(d => { const a = xs.filter(v => v[2] === d && v[0]).map(v => v[1]), b = xs.filter(v => v[2] === d && !v[0]).map(v => v[1]); return a.length >= 5 && b.length >= 5 && mean(a) > mean(b); }).length;
  const cnt = dates.filter(d => xs.filter(v => v[2] === d && v[0]).length >= 5 && xs.filter(v => v[2] === d && !v[0]).length >= 5).length;
  out.push(`| ${l} | ${xs.length} | ${(y.length / xs.length * 100).toFixed(0)} % | ${pct(mean(y))} | ${pct(mean(n))} | ${pct(mean(y) - mean(n))} | ${better} von ${cnt} |`); }
out.push(``);
// Deckel: bringen sie etwas?
const capT = [["gedeckelt: teuer (Bewertung < 50 %)", x => x.cap === "cheap"], ["gedeckelt: Zykliker-Hoch", x => x.cap === "cyc54"], ["gedeckelt: vorläufig", x => x.cap === "prov"], ["nicht gedeckelt", x => !x.cap]];
table("Deckel", capT, res);
// Beispiel: die Spitzengruppe zu den letzten Stichtagen
for (const d of dates.slice(-2)) { const top = res.filter(x => x.d === d).sort((a, b) => b.s - a.s).slice(0, 15);
  out.push(`Beste 15 am ${d}: ` + top.map(x => `${x.tk} ${x.s} (${pct(x.r)})`).join(", "), ``); }
out.push(`Ø Rendite aller bewerteten Aktien je Stichtag: ` + dates.map(d => d.slice(0, 7) + " " + pct(avgD[d])).join(" · "), ``, `Sehr große Gewinne (ab +250 %, Stichprobe zur Kontrolle): ${big.length} – ` + big.slice(0, 40).join(", "), ``);
return out.join("\n");
}
const all = res.map(x => ({ ...x }));
console.log([report(all.map(x => ({ ...x })), 'Rückblick Kairo-Score (Qualität + Bewertung) – alle ab 0,5 Mrd.', false),
  report(all.filter(x => x.mc >= 1e10).map(x => ({ ...x })), 'Nur damals schon große Firmen (ab 10 Mrd. USD Börsenwert am Stichtag)', false),
  report(all.map(x => ({ ...x })), 'Branchenneutral (Mehrrendite gegenüber dem eigenen Sektor)', true),
  report(all.filter(x => x.mc >= 1e10).map(x => ({ ...x })), 'Große Firmen, branchenneutral', true),
  report(all.filter(x => x.mc >= 1e10 && x.r36 != null).map(x => ({ ...x, r: x.r36 })), 'Große Firmen, Rendite über 3 Jahre (statt 12 Monate)', false)].join('\n\n---\n\n'));
