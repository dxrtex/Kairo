"""Runde 7 (05.12.2026): die noch nicht getesteten Strategien aus Jonnys Liste (14 Aktienmarkt-Strategien) + Ergänzungen.

1) Hebel / Lifecycle (1,25×, 1,5×, 2× Welt-ETF, Kredit zu T-Bill + 1 %, monatlich angepasst), 2001– und alle 15-Jahres-Zeiträume
2) Growth (große Wachstumsaktien, French), 3) Contrarian (jährlich die 3 schwächsten von 12 Branchen, 12 Monate bzw. 3 Jahre)
4) Sell in May, 5) Dividende nach deutscher Steuer auf Ausschüttungen
6) echte Fonds/Indizes gegen S&P 500 (gleicher Zeitraum): Equal Weight (RSP), Dividendenwachstum (VIG), Low Volatility (SPLV),
   Covered Calls (^BXM), Cash-Secured Puts (^PUT), Merger-Arbitrage (MNA), Spin-offs (CSD), Hedgefonds nachbilden (GURU).
Nur Analyse – keine Änderung an der App.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from r3_etf_mix import ff_monthly, stats, mix, roll_beat, after_tax_bh, TAX_ETF  # noqa: E402
from r6_alle import data, yahoo, col, tax_yearly  # noqa: E402


def lev(df, L, spread=.01):
    return (L * df["W"] - (L - 1) * (df["RF"] + spread / 12)).dropna()


def contrarian(start="1990-01", look=12):
    ind = ff_monthly("12_Industry_Portfolios_CSV.zip")
    out = []
    for y in range(int(start[:4]), ind.index[-1].year + 1):
        hist = ind.loc[:f"{y-1}-12"].iloc[-look:]
        if len(hist) < look:
            continue
        worst = ((1 + hist).prod() - 1).nsmallest(3).index
        yr = ind.loc[f"{y}-01":f"{y}-12", worst].mean(axis=1) - .001 / 12
        out.append(yr)
    return pd.concat(out)


def sell_in_may(df):
    r = df["W"].where(df.index.month.isin([11, 12, 1, 2, 3, 4]), df["RF"])
    sw = df.index.month.isin([5, 11])
    return (r - np.where(sw, .001, 0)).dropna()


def line(nm, r, base):
    st = stats(r)
    b = stats(base.loc[r.index]) if base is not None else None
    return st, b


def main():
    df = data()
    W, RF = df["W"], df["RF"]
    S = {
        "100 % Welt-ETF": W.dropna(),
        "Hebel 1,25× Welt (Lifecycle)": lev(df, 1.25),
        "Hebel 1,5× Welt (Lifecycle)": lev(df, 1.5),
        "Hebel 2× Welt (Lifecycle)": lev(df, 2.0),
        "Growth: große Wachstumsaktien (Industrieländer)": col(ff_monthly("Developed_6_Portfolios_ME_BE-ME_CSV.zip"), "BIG", "LO") - .002 / 12,
        "Contrarian: 3 schwächste Branchen des Vorjahres": contrarian(look=12),
        "Contrarian: 3 schwächste Branchen der letzten 3 Jahre": contrarian(look=36),
        "Sell in May (Mai–Okt. Cash)": sell_in_may(df),
    }
    if "DIV" in df:
        S["Dividende vor Steuer auf Ausschüttungen"] = df["DIV"].dropna()
        S["Dividende nach Steuer auf Ausschüttungen (~3,5 % Rendite)"] = (df["DIV"] - .035 * TAX_ETF / 12).dropna()
    R = {}
    for half, a, b in (("2001–heute", "2001-01", None), ("1990–heute", "1990-01", None)):
        print(f"\n===== {half} (USD, monatlich) =====", flush=True)
        print(f"  {'Strategie':58s} {'Rendite':>8s} {'Sharpe':>6s} {'MaxDD':>7s} {'schl.J.':>8s} {'n. Steuer':>9s} {'10J vor Welt':>12s}", flush=True)
        R[half] = {}
        base = W.loc[a:].dropna()
        for nm, r in S.items():
            r = r.loc[a:].dropna()
            r = r.loc[r.index.intersection(base.index)]
            if len(r) < 36:
                continue
            st = stats(r)
            tx = tax_yearly(r, TAX_ETF) if nm.startswith(("Contrarian", "Sell")) else after_tax_bh(r, TAX_ETF)
            st["tax"], st["beat10"] = round(tx, 4), roll_beat(r, base)
            R[half][nm] = st
            print(f"  {nm[:58]:58s} {st['cagr']*100:7.1f} % {st['sharpe']:6.2f} {st['mdd']*100:6.0f} % {st['worst_y']*100:7.0f} % {tx*100:8.1f} % {(st['beat10'] or 0)*100:10.0f} %", flush=True)
    # 15-Jahres-Zeiträume
    print("\n===== alle 15-Jahres-Zeiträume seit 1990 =====", flush=True)
    bw = ((1 + W.loc["1990-01":]).rolling(180).apply(np.prod, raw=True) ** (12 / 180) - 1).dropna()
    for nm, r in S.items():
        x = ((1 + r.loc["1990-01":].dropna()).rolling(180).apply(np.prod, raw=True) ** (12 / 180) - 1).dropna()
        i = x.index.intersection(bw.index)
        if len(i) < 24:
            continue
        print(f"  {nm[:58]:58s} schlechtester {x.min()*100:5.1f} % · Median {x.median()*100:5.1f} % · vor Welt {(x[i] > bw[i]).mean()*100:3.0f} %", flush=True)
    # echte Fonds/Indizes gegen S&P 500
    print("\n===== echte Fonds/Indizes gegen S&P 500 im selben Zeitraum (USD) =====", flush=True)
    y = yahoo(["^SP500TR", "RSP", "VIG", "SPLV", "^BXM", "^PUT", "MNA", "CSD", "GURU", "QYLD"], start="1986-01-01")
    names = {"RSP": "Equal Weight S&P 500 (RSP)", "VIG": "Dividendenwachstum (VIG)", "SPLV": "Low Volatility (SPLV)",
             "^BXM": "Covered Calls auf S&P 500 (BXM-Index)", "^PUT": "Cash-Secured Puts auf S&P 500 (PUT-Index)", "QYLD": "Covered Calls Nasdaq (QYLD)",
             "MNA": "Merger-Arbitrage (MNA)", "CSD": "Spin-offs (CSD)", "GURU": "Hedgefonds nachbilden (GURU)"}
    sp = y.get("^SP500TR")
    if sp is None:
        sp = df["US"]
    R["real"] = {}
    for t, nm in names.items():
        if t not in y:
            continue
        r = y[t].dropna()
        i = r.index.intersection(sp.dropna().index)
        if len(i) < 36:
            continue
        a, b = stats(r.loc[i]), stats(sp.loc[i])
        R["real"][nm] = {"s": a, "sp": b}
        print(f"  {nm:44s} ab {str(i[0].date())[:7]}: {a['cagr']*100:5.1f} % p. a. (MaxDD {a['mdd']*100:4.0f} %, Sharpe {a['sharpe']:.2f}) · S&P 500 {b['cagr']*100:5.1f} % (MaxDD {b['mdd']*100:4.0f} %) · Abstand {(a['cagr']-b['cagr'])*100:+.1f} %", flush=True)
    Path("r7.json").write_text(json.dumps(R, ensure_ascii=False, indent=1, default=str))
    print("\nfertig", flush=True)


if __name__ == "__main__":
    main()
