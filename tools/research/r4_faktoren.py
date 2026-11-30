"""Runde 4 (30.11.2026): Geht es mit Faktor-ETFs langfristig noch besser als 70 % Welt + 30 % Global Small Cap Value?

Ersatzreihen aus der Kenneth-French-Datenbank (Industrieländer ab 1990, Schwellenländer ab ~1990), je abzüglich
typischer ETF-Kosten p. a.:
  Welt-ETF (FTSE All-World)  = 90 % Industrieländer-Markt + 10 % Schwellenländer-Markt, 0,19 %
  Small Cap Value (Avantis)  = Industrieländer „Small Value“, 0,39 %
  Momentum-ETF (MSCI World Momentum) = Industrieländer große Firmen mit höchstem 12-1-Momentum, 0,30 %
  Qualität (MSCI World Quality)      = Industrieländer große Firmen mit höchster operativer Profitabilität, 0,25 %
  Schwellenländer Small Value (Avantis AVES) = Schwellenländer kleine Firmen mit hohem Buchwert/Kurs, 0,36 %
Gerechnet in USD, monatlich, Ausgleich jährlich im Januar. Bewertet über den ganzen Zeitraum und je Hälfte
(1990–2007 / 2008–heute) – eine Mischung, die nur in einer Hälfte vorne liegt, ist nicht verlässlich.
Nach Steuer vereinfacht: alle Teile kaufen & halten, Teilfreistellung 30 %.
Hinweis: Papier-Portfolios ohne Handelskosten; echte Faktor-ETFs (v. a. Momentum) liegen oft 0,5–1,5 % p. a. darunter.
Nur Analyse – keine Änderung an der App.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from r3_etf_mix import ff_monthly, stats, mix, roll_beat, after_tax_bh, TAX_ETF  # noqa: E402


def col(df: pd.DataFrame, *must: str) -> pd.Series:
    c = [x for x in df.columns if all(m in x.upper() for m in must)]
    if not c:
        raise KeyError(f"{must} nicht in {list(df.columns)}")
    return df[c[0]]


def main(out: Path) -> None:
    dev = ff_monthly("Developed_3_Factors_CSV.zip")
    rf = dev["RF"]
    D = {}
    p_bm = ff_monthly("Developed_6_Portfolios_ME_BE-ME_CSV.zip")
    p_mom = ff_monthly("Developed_6_Portfolios_ME_Prior_12_2_CSV.zip")
    p_op = ff_monthly("Developed_6_Portfolios_ME_OP_CSV.zip")
    print("Spalten:", list(p_mom.columns), list(p_op.columns), flush=True)
    dm = dev["Mkt-RF"] + rf
    try:
        em = ff_monthly("Emerging_5_Factors_CSV.zip")
        em_m = (em["Mkt-RF"] + em["RF"])
    except Exception as e:
        print("  Schwellenländer-Faktoren nicht verfügbar:", repr(e)[:100], flush=True)
        em_m = None
    em_scv = None
    for nm in ("Emerging_Markets_6_Portfolios_ME_BE-ME_CSV.zip", "Emerging_6_Portfolios_ME_BE-ME_CSV.zip"):
        try:
            em_scv = col(ff_monthly(nm), "SMALL", "HI")
            print("  Schwellenländer Small Value aus", nm, flush=True)
            break
        except Exception as e:
            print("  nicht gefunden:", nm, repr(e)[:80], flush=True)
    W = (0.9 * dm + 0.1 * em_m.reindex(dm.index)).fillna(dm) if em_m is not None else dm
    D["W"] = W - 0.0019 / 12
    D["SCV"] = col(p_bm, "SMALL", "HI") - 0.0039 / 12
    D["MOM"] = col(p_mom, "BIG", "HI") - 0.0030 / 12
    D["QUAL"] = col(p_op, "BIG", "HI") - 0.0025 / 12
    if em_scv is not None:
        D["EMSCV"] = em_scv - 0.0036 / 12
    df = pd.DataFrame(D).dropna(subset=["W", "SCV", "MOM", "QUAL"])
    print("Zeitraum", df.index[0].date(), "bis", df.index[-1].date(), "· Schwellenländer SV ab", df["EMSCV"].first_valid_index() if "EMSCV" in df else "–", flush=True)
    C = {
        "100 % Welt-ETF": {"W": 1},
        "70/30 Welt + Small Value": {"W": .7, "SCV": .3},
        "60/40 Welt + Small Value": {"W": .6, "SCV": .4},
        "50/50 Welt + Small Value": {"W": .5, "SCV": .5},
        "100 % Small Value": {"SCV": 1},
        "60 Welt · 20 Small Value · 20 Momentum": {"W": .6, "SCV": .2, "MOM": .2},
        "50 Welt · 25 Small Value · 25 Momentum": {"W": .5, "SCV": .25, "MOM": .25},
        "40 Welt · 30 Small Value · 30 Momentum": {"W": .4, "SCV": .3, "MOM": .3},
        "50 Welt · 20 Small Value · 15 Momentum · 15 Qualität": {"W": .5, "SCV": .2, "MOM": .15, "QUAL": .15},
        "40 Small Value · 30 Momentum · 30 Qualität (ohne Welt)": {"SCV": .4, "MOM": .3, "QUAL": .3},
        "100 % Momentum": {"MOM": 1},
        "100 % Qualität": {"QUAL": 1},
    }
    if "EMSCV" in df:
        C["60 Welt · 30 Small Value · 10 Schwellenl. Small Value"] = {"W": .6, "SCV": .3, "EMSCV": .1}
    R = {"meta": {"from": str(df.index[0].date()), "to": str(df.index[-1].date())}, "rows": {}}
    halves = (("ganz", str(df.index[0].date()), str(df.index[-1].date())), ("1990–2007", str(df.index[0].date()), "2007-12-31"), ("2008–heute", "2008-01-01", str(df.index[-1].date())))
    base = {}
    for h, a, b in halves:
        base[h] = df.loc[a:b, "W"]
    print(f"\n  {'Mischung':58s} {'ganzer Zeitraum':58s} {'1990–2007':>16s} {'2008–heute':>16s} {'10 J. vorn':>10s} {'n. St.':>7s}", flush=True)
    for nm, w in C.items():
        cols = list(w)
        sub = df[cols].dropna()
        row = {}
        for h, a, b in halves:
            s = sub.loc[a:b]
            r = mix({k: s[k] for k in cols}, w) if len(cols) > 1 else s[cols[0]]
            row[h] = stats(r, rf)
            if h == "ganz":
                rr = r
        row["beat10_vs_world"] = roll_beat(rr, df["W"].reindex(rr.index))
        yrs = len(sub) / 12
        endv = sum(w[k] * (1 + after_tax_bh(sub[k], TAX_ETF)) ** yrs for k in cols)
        row["after_tax"] = round(endv ** (1 / yrs) - 1, 4)
        R["rows"][nm] = row
        g = row["ganz"]
        print(f"  {nm:58s} CAGR {g['cagr']*100:5.1f} % · Sharpe {g['sharpe']:.2f} · MaxDD {g['mdd']*100:5.1f} % · schlechteste 10 J. {(g['min_10y'] or 0)*100:5.1f} %"
              f"   {row['1990–2007']['cagr']*100:6.1f} %        {row['2008–heute']['cagr']*100:6.1f} %      {(row['beat10_vs_world'] or 0)*100:4.0f} %   {row['after_tax']*100:5.1f} %", flush=True)
    out.write_text(json.dumps(R, ensure_ascii=False, indent=1, default=str))
    print("\nfertig →", out, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="r4.json")
    main(Path(ap.parse_args().out))
