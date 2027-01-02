// Score-Aufzeichnung (2.1.2027): vergibt nach jeder Neuberechnung den Score mit derselben Rechnung wie die App und schreibt
// ihn mit App-Version und Datum weg – Grundlage für den echten Nachweis nach 12 und 24 Monaten (keine nachträgliche Anpassung).
//   node tools/score_log.js site/index.html site/data/vc.json > scores.json
const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf8");
const pick = (a, b) => { const i = src.indexOf(a), j = src.indexOf(b, i); if (i < 0 || j < 0) throw new Error("Stelle fehlt: " + a); return src.slice(i, j); };
const code = pick("const VC_CRIT = [", "const VC_AREA") + pick("const A_B =", "// REITs") + pick("const vcReit =", "\n") + "\n" + src.match(/const VC_CYC = [^\n]*/)[0] + "\n";
const vc = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const ver = (src.match(/const APP_VER = "([^"]+)"/) || [])[1];
var getJson = () => vc;
eval(code + `
const s = {};
for (const [t, o] of Object.entries(vc.by)) { const S = vcScore(o, {}); if (!S || S.t == null) continue;
  s[t] = [S.t, S.prov ? 1 : 0, S.capK || "", o.mc ? Math.round(o.mc / 1e6) : null, o.fpe_ntm ?? o.fpe ?? null]; }
process.stdout.write(JSON.stringify({ d: vc.generated, ver, n: Object.keys(s).length, cols: ["score", "vorlaeufig", "deckel", "mc_mio", "fpe"], s }));
`);
