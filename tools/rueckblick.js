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
      for (const f of ["fpe", "p_fcf", "ev_ebitda", "om", "roic", "pb", "roe", "pe"]) { const v = xs.map(o => o[f]).filter(v => v != null); if (v.length >= 8) m[f] = med(v); }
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
    // Bewertung gegenüber der eigenen Branche (statt gegenüber der eigenen Vergangenheit) und „extrem teuer“ – für die Varianten
    const mpf = vcMedK(o, "p_fcf"), mev = vcMedK(o, "ev_ebitda"), mpe = vcMedK(o, "pe");
    const bb = [mpf ? (o.p_fcf > 0 ? o.p_fcf < mpf : o.fcf != null ? false : null) : null, mev && o.ev_ebitda > 0 ? o.ev_ebitda < mev : null,
      mpe ? (o.pe > 0 ? o.pe < mpe : false) : null].filter(v => v != null);
    const ext = !o.fin && ((o.pe > 0 && mpe > 0 && o.pe > 2.5 * mpe) || (o.p_fcf > 0 && mpf > 0 && o.p_fcf > 2.5 * mpf));
    res.push({ prov, peak: S.peak, b2: bb.length >= 2 ? bb.filter(Boolean).length / bb.length : null, ext, d, tk: x.t, s: t, raw, q: A.q.y / A.q.n, b: A.b.y / A.b.n, R: S.R.filter(r => r.ok != null && r.a !== "f").map(r => [r.l, r.ok]), r: win(o.r12), cap: capK && raw > capK[1] ? capK[0] : "", sec: o.sec, qn: A.q.n, pev: o.pe_vs5, pfv: o.pfcf_vs5, cyc: VC_CYC.test(String(o.ind || "")), mc: o.mc, r36: o.r36 == null ? null : Math.max(-1, Math.min(6, o.r36)) });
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
const VAR = varianten(res) + "\n\n---\n\n" + qarp(res);
console.log([VAR, report(all.map(x => ({ ...x })), 'Rückblick Kairo-Score (Qualität + Bewertung) – alle ab 0,5 Mrd.', false),
  report(all.filter(x => x.mc >= 1e10).map(x => ({ ...x })), 'Nur damals schon große Firmen (ab 10 Mrd. USD Börsenwert am Stichtag)', false),
  report(all.map(x => ({ ...x })), 'Branchenneutral (Mehrrendite gegenüber dem eigenen Sektor)', true),
  report(all.filter(x => x.mc >= 1e10).map(x => ({ ...x })), 'Große Firmen, branchenneutral', true),
  report(all.filter(x => x.mc >= 1e10 && x.r36 != null).map(x => ({ ...x, r: x.r36 })), 'Große Firmen, Rendite über 3 Jahre (statt 12 Monate)', false)].join('\n\n---\n\n'));

function varianten(res) {
  const sl = (raw, top) => Math.round(top - (100 - raw) / 5);
  const capd = (raw, caps) => caps.filter(Boolean).reduce((t, c) => Math.min(t, c), raw);
  const V = [
    ["A · heute (Qualität 50 : Bewertung 50, alle Deckel)", x => x.s],
    ["B · Qualität 71 : Bewertung 29 (entspricht 50/30/20 mit Forecast)", x => { const r = Math.round((.71 * x.q + .29 * x.b) * 100); return capd(r, [x.prov && 74, x.b < .5 && sl(r, 54), x.peak && sl(r, 54)]); }],
    ["C · wie B, ohne Deckel „teuer“", x => { const r = Math.round((.71 * x.q + .29 * x.b) * 100); return capd(r, [x.prov && 74, x.peak && sl(r, 54)]); }],
    ["D · nur Qualität", x => { const r = Math.round(x.q * 100); return capd(r, [x.prov && 74, x.peak && sl(r, 54)]); }],
    ["E · nur Qualität + Deckel 64 bei extremer Überbewertung", x => { const r = Math.round(x.q * 100); return capd(r, [x.prov && 74, x.peak && sl(r, 54), x.ext && sl(r, 64)]); }],
    ["F · Qualität 71 : Bewertung gegenüber Branche 29 + Extrem-Deckel", x => { const bb = x.b2 ?? x.b, r = Math.round((.71 * x.q + .29 * bb) * 100); return capd(r, [x.prov && 74, x.peak && sl(r, 54), x.ext && sl(r, 64)]); }],
  ];
  const mean = a => a.length ? a.reduce((s, v) => s + v, 0) / a.length : null;
  const P = v => v == null ? "–" : (v >= 0 ? "+" : "−") + Math.abs(v * 100).toFixed(1).replace(".", ",") + " %";
  const rk = a => { const o = a.map((v, i) => [v, i]).sort((x, y) => x[0] - y[0]), r = Array(a.length); let i = 0;
    while (i < o.length) { let j = i; while (j + 1 < o.length && o[j + 1][0] === o[i][0]) j++; for (let k = i; k <= j; k++) r[o[k][1]] = (i + j) / 2; i = j + 1; } return r; };
  const corr = (a, b) => { const A = rk(a), B = rk(b), ma = mean(A), mb = mean(B); const c = mean(A.map((v, i) => (v - ma) * (B[i] - mb))); return c / Math.sqrt(mean(A.map(v => (v - ma) ** 2)) * mean(B.map(v => (v - mb) ** 2))); };
  const out = ["# Varianten im Vergleich", "", "Gleiche Aktien und Stichtage für alle Varianten. Mehrrendite = Rendite minus Ø aller Aktien desselben Stichtags. 3 Jahre: Stichtage 2012–2023.", ""];
  for (const [title, L0] of [["Große Firmen (ab 10 Mrd. USD am Stichtag)", res.filter(x => x.mc >= 1e10)], ["Alle (ab 0,5 Mrd. USD)", res]]) {
    out.push("## " + title, "", "| Variante | Anteil Überzeugt | 12 M.: Überzeugt | 12 M.: unter 55 | 3 J.: Überzeugt | 3 J.: unter 55 | 3 J.: Abstand | 3 J.: Überzeugt schlägt Ø | 3 J.: Abstand 2012–17 / 2018–23 | Top 20 je Stichtag 3 J. | Rangkorrelation 12 M. / 3 J. |", "|---|---|---|---|---|---|---|---|---|---|---|");
    const D = [...new Set(L0.map(x => x.d))].sort();
    const a12 = {}, a36 = {}; D.forEach(d => { const xs = L0.filter(x => x.d === d); a12[d] = mean(xs.map(x => x.r)); const y = xs.filter(x => x.r36 != null); a36[d] = y.length ? mean(y.map(x => x.r36)) : null; });
    for (const [name, f] of V) {
      const L = L0.map(x => ({ ...x, v: f(x), e12: x.r - a12[x.d], e36: x.r36 == null ? null : x.r36 - a36[x.d] }));
      const hi = L.filter(x => x.v >= 75), lo = L.filter(x => x.v < 55);
      const m = (xs, k) => mean(xs.map(x => x[k]).filter(v => v != null));
      const D3 = D.filter(d => a36[d] != null);
      const beat = D3.filter(d => { const v = m(hi.filter(x => x.d === d), "e36"); return v != null && v > 0; }).length;
      const gap = (a, b) => { const H = hi.filter(x => x.d >= a && x.d < b), Lo = lo.filter(x => x.d >= a && x.d < b); const u = m(H, "e36"), w = m(Lo, "e36"); return u == null || w == null ? null : u - w; };
      const top = mean(D3.map(d => { const xs = L.filter(x => x.d === d && x.e36 != null).sort((a, b) => b.v - a.v || b.q - a.q).slice(0, 20); return m(xs, "e36"); }).filter(v => v != null));
      const ic12 = mean(D.map(d => { const xs = L.filter(x => x.d === d); return corr(xs.map(x => x.v), xs.map(x => x.r)); }));
      const ic36 = mean(D3.map(d => { const xs = L.filter(x => x.d === d && x.r36 != null); return corr(xs.map(x => x.v), xs.map(x => x.r36)); }));
      out.push(`| ${name} | ${(hi.length / L.length * 100).toFixed(0)} % | ${P(m(hi, "e12"))} | ${P(m(lo, "e12"))} | ${P(m(hi, "e36"))} | ${P(m(lo, "e36"))} | ${P(m(hi, "e36") - m(lo, "e36"))} | ${beat} von ${D3.length} | ${P(gap("2012", "2018"))} / ${P(gap("2018", "2024"))} | ${P(top)} | ${ic12.toFixed(3).replace(".", ",")} / ${ic36.toFixed(3).replace(".", ",")} |`);
    }
    out.push("");
  }
  return out.join("\n");
}

// QARP (2.1.2027): Qualität als Türsteher, Rabatt zur eigenen Historie als Sortierung – hilft der Rabatt innerhalb der Top-Qualität?
function qarp(res) {
  const mean = a => a.length ? a.reduce((s, v) => s + v, 0) / a.length : null;
  const P = v => v == null ? "–" : (v >= 0 ? "+" : "−") + Math.abs(v * 100).toFixed(1).replace(".", ",") + " %";
  const disc = x => { const v = [x.pev, x.pfv].filter(y => y != null); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };
  const out = ["# QARP: Top-Qualität allein gegen Top-Qualität mit größtem Rabatt", "", "Top-Qualität = mindestens 80 % der prüfbaren Qualitätskriterien, mindestens 4 prüfbar. Rabatt = Mittel aus KGV und Kurs/FCF gegenüber dem eigenen 5-Jahres-Median (historisch ohne Forward-KGV). Mehrrendite gegenüber dem Ø aller Aktien desselben Stichtags.", ""];
  for (const [title, L0] of [["Große Firmen (ab 10 Mrd. USD am Stichtag)", res.filter(x => x.mc >= 1e10)], ["Alle (ab 0,5 Mrd. USD)", res]]) {
    const D = [...new Set(L0.map(x => x.d))].sort(), a12 = {}, a36 = {};
    D.forEach(d => { const xs = L0.filter(x => x.d === d); a12[d] = mean(xs.map(x => x.r)); const y = xs.filter(x => x.r36 != null); a36[d] = y.length ? mean(y.map(x => x.r36)) : null; });
    const L = L0.map(x => ({ ...x, e12: x.r - a12[x.d], e36: x.r36 == null || a36[x.d] == null ? null : x.r36 - a36[x.d], ds: disc(x) }));
    const top = L.filter(x => x.qn >= 4 && x.q >= .8);
    const groups = [["Top-Qualität (Liste A)", top],
      ["Liste A, günstigstes Drittel je Stichtag (Liste B)", D.flatMap(d => { const xs = top.filter(x => x.d === d && x.ds != null).sort((a, b) => a.ds - b.ds); return xs.slice(0, Math.ceil(xs.length / 3)); })],
      ["Liste A, teuerstes Drittel je Stichtag", D.flatMap(d => { const xs = top.filter(x => x.d === d && x.ds != null).sort((a, b) => b.ds - a.ds); return xs.slice(0, Math.ceil(xs.length / 3)); })],
      ["Liste A mit Rabatt (unter dem eigenen Median)", top.filter(x => x.ds != null && x.ds < 0)],
      ["Liste A mit Rabatt, ohne Zykliker", top.filter(x => x.ds != null && x.ds < 0 && !x.cyc)],
      ["Liste A mit Rabatt, nur Zykliker", top.filter(x => x.ds != null && x.ds < 0 && x.cyc)],
      ["Alle übrigen Aktien", L.filter(x => !(x.qn >= 4 && x.q >= .8))]];
    out.push("## " + title, "", "| Gruppe | Aktien-Stichtage | Ø je Stichtag | 12 M. Mehrrendite | 3 J. Mehrrendite | 3 J. schlägt Ø (Stichtage) | 3 J. 2012–17 / 2018–23 |", "|---|---|---|---|---|---|---|");
    for (const [n, G] of groups) {
      const D3 = D.filter(d => a36[d] != null), m = (xs, k) => mean(xs.map(x => x[k]).filter(v => v != null));
      const beat = D3.filter(d => { const v = m(G.filter(x => x.d === d), "e36"); return v != null && v > 0; }).length, cnt = D3.filter(d => G.some(x => x.d === d && x.e36 != null)).length;
      const h = (a, b) => m(G.filter(x => x.d >= a && x.d < b), "e36");
      out.push(`| ${n} | ${G.length} | ${Math.round(G.length / D.length)} | ${P(m(G, "e12"))} | ${P(m(G, "e36"))} | ${beat} von ${cnt} | ${P(h("2012", "2018"))} / ${P(h("2018", "2024"))} |`);
    }
    out.push("");
  }
  return out.join("\n");
}
