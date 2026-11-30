"""Runde 5 (30.11.2026): Anlagehorizont 15–20 Jahre und Gegenprobe mit echten ETFs.

Teil A – rollierende Zeiträume (Ersatzreihen wie Runde 4, 1990–heute, USD): für jede Mischung alle 15- und 20-Jahres-
Zeiträume (monatlich verschoben): schlechtester, 10-%-Fall, Median, und wie oft vor dem Welt-ETF bzw. vor 70/30.
Teil B – echte, handelbare ETFs in Euro (Kurse von Yahoo, dividendenbereinigt):
  Welt: Vanguard FTSE All-World (VGWL.DE, ab 2012) · Momentum: iShares MSCI World Momentum (IS3R.DE, ab 2014)
  Qualität: iShares MSCI World Quality (IS3Q.DE, ab 2014) · Small Cap Value: Avantis (60 % AVUV + 40 % AVDV, in Euro umgerechnet, ab 10/2019)
  und je Faktor der Abstand „echter ETF gegen Ersatzreihe“ im selben Zeitraum (wie viel vom Papiervorteil übrig bleibt).
Nur Analyse – keine Änderung an der App.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from r3_etf_mix import ff_monthly, stats, mix  # noqa: E402

MIXES = {
    "100 % Welt-ETF": {"W": 1},
    "70/30 Welt + Small Value (Zettel B)": {"W": .7, "SCV": .3},
    "50/50 Welt + Small Value": {"W": .5, "SCV": .5},
    "Mein Vorschlag: 60 Welt · 30 SV · 10 Schwellenl. SV": {"W": .6, "SCV": .3, "EMSCV": .1},
    "Zettel A: 60 Welt · 25 SV · 15 Momentum": {"W": .6, "SCV": .25, "MOM": .15},
    "60 Welt · 25 SV · 15 Momentum · Variante 10 Schwellenl.": {"W": .55, "SCV": .25, "MOM": .1, "EMSCV": .1},
    "50 Welt · 20 SV · 15 Momentum · 15 Qualität": {"W": .5, "SCV": .2, "MOM": .15, "QUAL": .15},
    "40 SV · 30 Momentum · 30 Qualität": {"SCV": .4, "MOM": .3, "QUAL": .3},
    "35 Welt · 25 SV · 20 Mom · 20 Qual": {"W": .35, "SCV": .25, "MOM": .2, "QUAL": .2},
}


def col(df, *must):
    return df[[x for x in df.columns if all(m in x.upper() for m in must)][0]]


def proxies() -> pd.DataFrame:
    dev = ff_monthly("Developed_3_Factors_CSV.zip"); rf = dev["RF"]
    em = ff_monthly("Emerging_5_Factors_CSV.zip")
    dm, em_m = dev["Mkt-RF"] + rf, em["Mkt-RF"] + em["RF"]
    D = {"W": (0.9 * dm + 0.1 * em_m.reindex(dm.index)).fillna(dm) - 0.0019 / 12,
         "SCV": col(ff_monthly("Developed_6_Portfolios_ME_BE-ME_CSV.zip"), "SMALL", "HI") - 0.0039 / 12,
         "MOM": col(ff_monthly("Developed_6_Portfolios_ME_Prior_12_2_CSV.zip"), "BIG", "HI") - 0.0030 / 12,
         "QUAL": col(ff_monthly("Developed_6_Portfolios_ME_OP_CSV.zip"), "BIG", "HI") - 0.0025 / 12,
         "EMSCV": col(ff_monthly("Emerging_Markets_6_Portfolios_ME_BE-ME_CSV.zip"), "SMALL", "HI") - 0.0036 / 12,
         "RF": rf}
    return pd.DataFrame(D).dropna()


def rolling(r: pd.Series, n: int) -> pd.Series:
    return (1 + r).rolling(n).apply(np.prod, raw=True) ** (12 / n) - 1


def main(out: Path) -> None:
    import yfinance as yf
    P = proxies()
    print("Ersatzreihen", P.index[0].date(), "–", P.index[-1].date(), flush=True)
    R = {"rolling": {}, "real": {}}
    series = {nm: mix({k: P[k] for k in w}, w) if len(w) > 1 else P[list(w)[0]] for nm, w in MIXES.items()}
    for yrs in (15, 20):
        n = yrs * 12
        rw = {nm: rolling(s, n).dropna() for nm, s in series.items()}
        base, b70 = rw["100 % Welt-ETF"], rw["70/30 Welt + Small Value (Zettel B)"]
        print(f"\n===== A) alle {yrs}-Jahres-Zeiträume seit 1990 ({len(base)} Stück, Rendite p. a.) =====", flush=True)
        print(f"  {'Mischung':44s} {'schlechtester':>13s} {'10-%-Fall':>10s} {'Median':>8s} {'bester':>8s} {'vor Welt':>9s} {'vor 70/30':>10s}", flush=True)
        R["rolling"][yrs] = {}
        for nm, x in rw.items():
            idx = x.index.intersection(base.index)
            row = {"min": round(float(x.min()), 4), "p10": round(float(x.quantile(.1)), 4), "med": round(float(x.median()), 4), "max": round(float(x.max()), 4),
                   "beat_world": round(float((x.loc[idx] > base.loc[idx]).mean()), 3), "beat_7030": round(float((x.loc[idx] > b70.loc[idx]).mean()), 3), "n": int(len(x))}
            R["rolling"][yrs][nm] = row
            print(f"  {nm:44s} {row['min']*100:12.1f} % {row['p10']*100:9.1f} % {row['med']*100:7.1f} % {row['max']*100:7.1f} % {row['beat_world']*100:8.0f} % {row['beat_7030']*100:9.0f} %", flush=True)
    # B) echte ETFs in Euro
    print("\n===== B) Echte ETFs in Euro =====", flush=True)
    px = {}
    for t in ("VGWL.DE", "IS3R.DE", "IS3Q.DE", "AVUV", "AVDV", "EURUSD=X"):
        try:
            c = yf.download(t, start="2012-01-01", interval="1d", auto_adjust=True, progress=False)["Close"].squeeze().dropna()
            px[t] = c.resample("ME").last()
            print(f"  {t}: ab {c.index[0].date()}", flush=True)
        except Exception as e:
            print("  fehlt", t, repr(e)[:80], flush=True)
    m = pd.DataFrame(px)
    usd2eur = lambda s: s / m["EURUSD=X"]
    real = pd.DataFrame({"W": m.get("VGWL.DE"), "MOM": m.get("IS3R.DE"), "QUAL": m.get("IS3Q.DE"),
                         "SCV": 0.6 * usd2eur(m["AVUV"]).pct_change() + 0.4 * usd2eur(m["AVDV"]).pct_change() if "AVUV" in m and "AVDV" in m else None})
    for k in ("W", "MOM", "QUAL"):
        real[k] = real[k].pct_change()
    real = real.iloc[1:]
    for nm, a in (("ab 2015 (ohne Small Value)", "2015-01-01"), ("ab 11/2019 (alle Bausteine)", "2019-11-01")):
        sub = real.loc[a:].dropna(subset=["W", "MOM", "QUAL"] + (["SCV"] if "11/2019" in nm else []))
        if len(sub) < 24:
            continue
        print(f"\n  {nm}, {str(sub.index[0].date())[:7]}–{str(sub.index[-1].date())[:7]}:", flush=True)
        R["real"][nm] = {}
        for mn, w in MIXES.items():
            if any(k not in sub or (k == "SCV" and "11/2019" not in nm) for k in w) or "EMSCV" in w:
                continue
            r = mix({k: sub[k] for k in w}, w) if len(w) > 1 else sub[list(w)[0]]
            st = stats(r)
            R["real"][nm][mn] = st
            print(f"   {mn:44s} CAGR {st['cagr']*100:5.1f} % · Sharpe {st['sharpe']:.2f} · MaxDD {st['mdd']*100:5.1f} %", flush=True)
        for k, lbl in (("MOM", "Momentum"), ("QUAL", "Qualität"), ("SCV", "Small Value")):
            if k in sub and sub[k].notna().all():
                pr = P[k].reindex(sub.index).dropna()
                if len(pr) >= 24:
                    i = pr.index
                    gap = stats(sub[k].loc[i])["cagr"] - stats(P[k].loc[i])["cagr"]
                    wgap = stats(sub["W"].loc[i])["cagr"] - stats(P["W"].loc[i])["cagr"]
                    R["real"][nm][f"gap_{k}"] = round(gap - wgap, 4)
                    print(f"   {lbl}: echter ETF gegen Ersatzreihe (bereinigt um Währung/Welt-Abstand) {(gap - wgap)*100:+.1f} % p. a.", flush=True)
    out.write_text(json.dumps(R, ensure_ascii=False, indent=1, default=str))
    print("\nfertig →", out, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="r5.json")
    main(Path(ap.parse_args().out))
