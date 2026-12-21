"""Runde 8 (21.12.2026): Ist eine Strategie statistisch belastbar besser als 100 % Welt-ETF?

Je Strategie die monatliche Mehrrendite gegenüber dem Welt-ETF: Ø p. a., Abweichung (Tracking Error), t-Wert
(Newey-West, 12 Lags), dazu Sharpe-Differenz mit Test nach Jobson-Korkie/Memmel. Zeiträume 1990–heute (Industrieländer)
und für den Small-Value-Effekt allein USA 1927–heute (100 Jahre). t ≥ 2 ≈ statistisch belastbar (5 %-Niveau).
Nur Analyse – keine Änderung an der App.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from r3_etf_mix import ff_monthly, mix  # noqa: E402
from r6_alle import data, gem, trend  # noqa: E402
from r7_rest import lev  # noqa: E402


def nw_t(d: pd.Series, L=12) -> float:
    d = d.dropna().values; n = len(d); m = d.mean(); e = d - m
    s = (e @ e) / n
    for l in range(1, L + 1):
        s += 2 * (1 - l / (L + 1)) * (e[l:] @ e[:-l]) / n
    return m / math.sqrt(s / n)


def memmel(a: pd.Series, b: pd.Series):
    df = pd.concat([a, b], axis=1).dropna(); x, y = df.iloc[:, 0], df.iloc[:, 1]; T = len(df)
    sa, sb = x.mean() / x.std(), y.mean() / y.std(); r = x.corr(y)
    v = (2 - 2 * r + .5 * (sa ** 2 + sb ** 2 - 2 * sa * sb * r ** 2)) / T
    return (sa - sb) * math.sqrt(12), (sa - sb) / math.sqrt(v)


def show(nm, s, base, rf):
    df = pd.concat([s, base, rf], axis=1).dropna(); s, b, f = df.iloc[:, 0], df.iloc[:, 1], df.iloc[:, 2]
    d = s - b
    te = d.std() * math.sqrt(12); t = nw_t(d)
    ds, ts = memmel(s - f, b - f)
    print(f"  {nm[:52]:52s} {str(df.index[0].date())[:4]}– Mehrrendite {d.mean()*1200:+5.2f} % p. a. · Abweichung {te*100:4.1f} % · t {t:5.2f}"
          f" · Sharpe-Diff {ds:+.2f} (t {ts:5.2f}) · nötige Jahre für t=2: {((2*te/abs(d.mean()*12))**2 if d.mean() else float('inf')):5.0f}", flush=True)


def main():
    df = data(); W, RF = df["W"], df["RF"]
    S = {"Zettel A 60/25/15": {"W": .6, "SCV": .25, "MOM": .15}, "Zettel B 70/30": {"W": .7, "SCV": .3},
         "60 Welt/30 SCV/10 EM-SCV": {"W": .6, "SCV": .3, "EMSCV": .1}, "Multi-Faktor 40 SCV/30 Mom/30 Qual": {"SCV": .4, "MOM": .3, "QUAL": .3},
         "100 % Small Cap Value": {"SCV": 1}, "100 % Momentum": {"MOM": 1}, "100 % Qualität": {"QUAL": 1},
         "60/40 Welt/Anleihen": {"W": .6, "BND": .4}, "Golden Butterfly": {"US": .2, "USSCV": .2, "LTT": .2, "RF": .2, "GOLD": .2}}
    print("\n===== gegen 100 % Welt-ETF, 1990–heute (USD, monatlich) =====", flush=True)
    sub = df.loc["1990-01":]
    for nm, w in S.items():
        if all(k in sub for k in w):
            show(nm, mix({k: sub[k] for k in w}, w) if len(w) > 1 else sub[list(w)[0]], sub["W"], sub["RF"])
    show("Dual Momentum (GEM)", gem(df).loc["1990-01":], sub["W"], sub["RF"])
    show("Trendfolge 10 Monate", trend(df).loc["1990-01":], sub["W"], sub["RF"])
    show("Hebel 1,5×", lev(df, 1.5).loc["1990-01":], sub["W"], sub["RF"])
    print("\n===== USA, 100 Jahre: Small Cap Value gegen Gesamtmarkt =====", flush=True)
    us = ff_monthly("F-F_Research_Data_Factors_CSV.zip"); p6 = ff_monthly("6_Portfolios_2x3_CSV.zip")
    m = us["Mkt-RF"] + us["RF"]; scv = p6[[c for c in p6.columns if "SMALL" in c.upper() and "HI" in c.upper()][0]]
    for a, b in (("1927-01", "2026-12"), ("1927-01", "1992-12"), ("1993-01", "2026-12"), ("2007-01", "2026-12")):
        show(f"US Small Value 100 % ({a[:4]}–{b[:4]})", scv.loc[a:b], m.loc[a:b], us["RF"].loc[a:b])
        show(f"US 70 Markt/30 Small Value ({a[:4]}–{b[:4]})", mix({"m": m.loc[a:b], "s": scv.loc[a:b]}, {"m": .7, "s": .3}), m.loc[a:b], us["RF"].loc[a:b])
    print("\nfertig", flush=True)


if __name__ == "__main__":
    main()
