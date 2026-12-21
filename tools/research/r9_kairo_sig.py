"""Runde 9 (21.12.2026): Wie stark ist die Kairo-Strategie (Momentum Top 10, Puffer 20, 12-1, vierteljährlich) statistisch?
Streng mit historischen S&P-500-Mitgliedern (Kurse aus Runde 1), 2001–heute. Mehrrendite gegen S&P 500 (SPY), Welt-ETF und
Momentum-Faktor-ETF (Ersatzreihe), t-Wert nach Newey-West, Sharpe-Differenz (Memmel), dazu Varianten (Top 30, 6 Monate).
Nur Analyse – keine Änderung an der App.
"""
from __future__ import annotations

import pickle
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r1_fundament as R1  # noqa: E402
from r3_etf_mix import stats, ff_monthly, mix  # noqa: E402
from r8_signifikanz import show  # noqa: E402


def main(px: Path):
    D = pickle.load(open(px / "px.pkl", "rb"))
    close, vol = D["close"], D["vol"]
    eng = R1.Engine(close, vol, close["SPY"].dropna())
    snaps = D.get("snaps") or []
    cache = {}

    def pit(d):
        k = d.strftime("%Y-%m")
        if k not in cache:
            cache[k] = R1.members_at(snaps, d)
        return cache[k]
    spy = close["SPY"].dropna().resample("ME").last().pct_change().dropna()
    dev = ff_monthly("Developed_3_Factors_CSV.zip"); W = dev["Mkt-RF"] + dev["RF"] - .0019 / 12; RF = dev["RF"]
    MOM = [c for c in ff_monthly("Developed_6_Portfolios_ME_Prior_12_2_CSV.zip").items() if "BIG" in c[0].upper() and "HI" in c[0].upper()][0][1] - .003 / 12
    V = {"KAIRO (App-Regel: Top 10, Puffer 20, 12-1)": (10, 20, 12), "Variante Top 30, Puffer 60": (30, 60, 12), "Variante 6-1-Monats-Momentum Top 10": (10, 20, 6),
         "Variante 6-1 Top 30": (30, 60, 6)}
    S = {}
    for nm, (n, h, lb) in V.items():
        p = eng.path(n, h, lb, 0, "2000-01-01", None, pit, "sp500pit")
        S[nm] = eng.curve(p).resample("ME").last().pct_change().dropna().loc["2001-01":]
        at = R1.after_tax(eng, p)["cagr"]
        st = stats(S[nm])
        print(f"{nm}: {st['cagr']*100:.1f} % p. a. (nach Steuer {at*100:.1f} %), Sharpe {st['sharpe']:.2f}, MaxDD {st['mdd']*100:.0f} %, längste Zeit unter Hoch {st['uw_months']} Mon.", flush=True)
    for lbl, base in (("S&P 500 (SPY)", spy), ("Welt-ETF", W), ("Momentum-Faktor-ETF (Ersatzreihe)", MOM)):
        st = stats(base.loc["2001-01":S[list(V)[0]].index[-1]])
        print(f"\n===== gegen {lbl} (selbst {st['cagr']*100:.1f} % p. a., Sharpe {st['sharpe']:.2f}, MaxDD {st['mdd']*100:.0f} %) =====", flush=True)
        for nm, s in S.items():
            show(nm, s, base, RF)
        show("70 Welt / 30 KAIRO (wie in der App)", mix({"w": W.loc["2001-01":], "k": S[list(V)[0]]}, {"w": .7, "k": .3}), base, RF)
    print("\nfertig", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "px"))
