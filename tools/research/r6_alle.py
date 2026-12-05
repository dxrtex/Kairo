"""Runde 6 (05.12.2026): Kairo-Strategie gegen alle bekannten, etablierten Strategien.

Teil A – 2001 bis heute (USD, monatlich, ~25 Jahre mit Dotcom-Crash und Finanzkrise):
  Kairo (70 % Welt-ETF + 30 % Momentum Top 10 / Puffer 20 / vierteljährlich wie in der App, streng mit historischen
  S&P-500-Mitgliedern, Kurse aus Runde 1) gegen reine Aktien-ETFs, Faktor-Mischungen, Core-Satellite, Aktien/Anleihen,
  All-Weather, Permanent Portfolio, Golden Butterfly, Dual Momentum (GEM) und Trendfolge (10-Monats-Linie).
  Kennzahlen: Rendite, Sharpe, größter Rückgang, schlechtestes Jahr, längste Zeit unter Hoch, nach Steuer (DE),
  Anteil der 10-Jahres-Zeiträume vor dem Welt-ETF, und je Hälfte (2001–2013 / 2014–heute) als Robustheitsprobe.
Teil B – alle 15-Jahres-Zeiträume seit 1992 (ohne Kairo/Gold/Nasdaq – Daten erst später).
Ersatzreihen: Ken-French-Faktorportfolios (abzgl. ETF-Kosten), Anleihen = Vanguard-Fonds (VBMFX, VUSTX, VFITX),
Gold = Gold-Future (GC=F), Nasdaq = QQQ, Cash = T-Bills. Nur Analyse – keine Änderung an der App.
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r1_fundament as R1  # noqa: E402
from r3_etf_mix import ff_monthly, stats, mix, roll_beat, after_tax_bh, TAX, TAX_ETF  # noqa: E402

SWITCH = 0.001   # Kosten je Wechsel (dynamische Strategien)


def col(df, *must):
    return df[[x for x in df.columns if all(m in x.upper().replace(" ", "") for m in must)][0]]


def yahoo(tickers, start="1986-01-01") -> pd.DataFrame:
    import yfinance as yf
    out = {}
    for t in tickers:
        for _ in range(3):
            try:
                c = yf.download(t, start=start, interval="1d", auto_adjust=True, progress=False)["Close"].squeeze().dropna()
                if len(c):
                    out[t] = c.resample("ME").last().pct_change()
                    print(f"  {t}: ab {c.index[0].date()}", flush=True)
                    break
            except Exception as e:
                print("  Fehler", t, repr(e)[:80], flush=True)
    return pd.DataFrame(out)


def data() -> pd.DataFrame:
    us, dev, xus = ff_monthly("F-F_Research_Data_Factors_CSV.zip"), ff_monthly("Developed_3_Factors_CSV.zip"), ff_monthly("Developed_ex_US_3_Factors_CSV.zip")
    em = ff_monthly("Emerging_5_Factors_CSV.zip")
    rf = us["RF"]
    D = {"RF": rf, "US": us["Mkt-RF"] + rf - .0003 / 12, "XUS": xus["Mkt-RF"] + xus["RF"] - .0015 / 12,
         "DM": dev["Mkt-RF"] + dev["RF"] - .0015 / 12, "EM": em["Mkt-RF"] + em["RF"] - .0018 / 12}
    D["W"] = (0.9 * (dev["Mkt-RF"] + dev["RF"]) + 0.1 * (em["Mkt-RF"] + em["RF"]).reindex(dev.index)).fillna(dev["Mkt-RF"] + dev["RF"]) - .0019 / 12
    D["SCV"] = col(ff_monthly("Developed_6_Portfolios_ME_BE-ME_CSV.zip"), "SMALL", "HI") - .0039 / 12
    D["MOM"] = col(ff_monthly("Developed_6_Portfolios_ME_Prior_12_2_CSV.zip"), "BIG", "HI") - .0030 / 12
    D["QUAL"] = col(ff_monthly("Developed_6_Portfolios_ME_OP_CSV.zip"), "BIG", "HI") - .0025 / 12
    D["EMSCV"] = col(ff_monthly("Emerging_Markets_6_Portfolios_ME_BE-ME_CSV.zip"), "SMALL", "HI") - .0036 / 12
    p6us = ff_monthly("6_Portfolios_2x3_CSV.zip")
    D["USSCV"] = col(p6us, "SMALL", "HI") - .0025 / 12
    D["USLV"] = col(p6us, "BIG", "HI") - .0010 / 12          # große Value-Aktien USA
    D["USSM"] = col(p6us, "ME1", "BM2") - .0010 / 12 if any("ME1" in c.upper() for c in p6us.columns) else col(p6us, "SMALL", "2") - .0010 / 12
    D["IV"] = col(ff_monthly("Developed_6_Portfolios_ME_BE-ME_CSV.zip"), "BIG", "HI") - .0020 / 12   # große Value-Aktien Industrieländer
    try:
        D["DIV"] = col(ff_monthly("Portfolios_Formed_on_D-P_CSV.zip"), "HI30") - .0006 / 12
    except Exception as e:
        print("  Dividenden-Reihe fehlt", e, flush=True)
    df = pd.DataFrame(D)
    y = yahoo(["VBMFX", "VUSTX", "VFITX", "GC=F", "QQQ", "VT", "VGSIX", "VIPSX"])
    df = df.join(y.rename(columns={"VBMFX": "BND", "VUSTX": "LTT", "VFITX": "ITT", "GC=F": "GOLD", "QQQ": "NDX", "VT": "VT", "VGSIX": "REIT", "VIPSX": "TIPS"}), how="left")
    return df


def gem(df: pd.DataFrame) -> pd.Series:
    """Dual Momentum (Antonacci): 12-Monats-Rendite USA gegen Welt ohne USA; liegt die bessere unter T-Bills → Anleihen."""
    g = lambda s: (1 + s).rolling(12).apply(np.prod, raw=True) - 1
    us, xus, rf = g(df["US"]), g(df["XUS"]), g(df["RF"])
    out, prev = [], None
    idx = df.index
    for i in range(1, len(idx)):
        d0, d1 = idx[i - 1], idx[i]
        if pd.isna(us[d0]) or pd.isna(xus[d0]):
            out.append(np.nan); continue
        best = "US" if us[d0] >= xus[d0] else "XUS"
        pick = best if max(us[d0], xus[d0]) > rf[d0] else "BND"
        r = df[pick][d1] - (SWITCH if prev is not None and pick != prev else 0)
        prev = pick
        out.append(r)
    return pd.Series(out, index=idx[1:]).dropna()


def trend(df: pd.DataFrame, k="W") -> pd.Series:
    """Trendfolge (Faber): über der 10-Monats-Linie im Welt-ETF, sonst T-Bills."""
    v = (1 + df[k].fillna(0)).cumprod()
    sma = v.rolling(10).mean()
    out, prev = [], None
    for i in range(1, len(v)):
        d0, d1 = v.index[i - 1], v.index[i]
        if pd.isna(sma[d0]):
            out.append(np.nan); continue
        pick = k if v[d0] >= sma[d0] else "RF"
        out.append(df[pick][d1] - (SWITCH if prev is not None and pick != prev else 0))
        prev = pick
    return pd.Series(out, index=v.index[1:]).dropna()


def tax_yearly(r: pd.Series, rate: float) -> float:
    """Jährlich realisiert (dynamische Strategien), Verlustvortrag."""
    yr = (1 + r).groupby(r.index.year).prod() - 1
    v, pot = 1.0, 0.0
    for x in yr:
        g = v * x
        base = g + pot
        t = max(0.0, base) * rate
        pot = min(0.0, base)
        v = v + g - t
    return v ** (12 / len(r)) - 1


STATIC = {
    # Aktien pur
    "100 % Welt-ETF": {"W": 1},
    "100 % S&P 500": {"US": 1},
    "100 % Nasdaq-100": {"NDX": 1},
    "70/30 Industrieländer/Schwellenländer": {"DM": .7, "EM": .3},
    "Dividendenstrategie (USA, höchste Rendite)": {"DIV": 1},
    # Faktoren
    "Zettel B: 70 Welt / 30 Small Cap Value": {"W": .7, "SCV": .3},
    "Zettel A: 60 Welt / 25 SCV / 15 Momentum": {"W": .6, "SCV": .25, "MOM": .15},
    "60 Welt / 30 SCV / 10 Schwellenl. SCV": {"W": .6, "SCV": .3, "EMSCV": .1},
    "Multi-Faktor 40 SCV / 30 Mom / 30 Qualität": {"SCV": .4, "MOM": .3, "QUAL": .3},
    # Core-Satellite (ohne Kairo)
    "Core-Satellite 80 Welt / 20 Nasdaq-100": {"W": .8, "NDX": .2},
    "Core-Satellite 80 Welt / 20 Momentum-ETF": {"W": .8, "MOM": .2},
    # Mischportfolios
    "80/20 Welt/Anleihen": {"W": .8, "BND": .2},
    "60/40 Welt/Anleihen (Klassiker)": {"W": .6, "BND": .4},
    "All-Weather (30 Aktien/40 lang/15 mittel/15 Gold)": {"US": .3, "LTT": .4, "ITT": .15, "GOLD": .15},
    "Permanent Portfolio (je 25 Aktien/Anleihen/Gold/Cash)": {"US": .25, "LTT": .25, "GOLD": .25, "RF": .25},
    "Golden Butterfly (je 20 %)": {"US": .2, "USSCV": .2, "LTT": .2, "RF": .2, "GOLD": .2},
    # Methoden erfolgreicher Privatanleger / Anlage-Autoren (soweit mit Daten nachbildbar)
    "Buffett-Regel: 90 S&P 500 / 10 Cash": {"US": .9, "RF": .1},
    "Bogleheads Drei-Fonds (48 USA/32 Welt ex USA/20 Anl.)": {"US": .48, "XUS": .32, "BND": .2},
    "Kommer-Ansatz (angelehnt): 50 Industrie/20 Schwellen/30 SCV": {"DM": .5, "EM": .2, "SCV": .3},
    "Swensen-Portfolio (Yale für Privatanleger)": {"US": .3, "XUS": .15, "EM": .05, "REIT": .2, "TIPS": .15, "ITT": .15},
    "Merriman Ultimate Buy & Hold (Aktienteil)": {"US": 1/9, "USLV": 1/9, "USSM": 1/9, "USSCV": 1/9, "REIT": 1/9, "XUS": 1/9, "IV": 1/9, "SCV": 1/9, "EM": 1/9},
    "Larry-Portfolio (Swedroe): 30 Small Value/70 Anleihen": {"USSCV": .15, "SCV": .1, "EMSCV": .05, "ITT": .7},
    "Coffeehouse (Schultheis)": {"BND": .4, "US": .1, "USLV": .1, "USSM": .1, "USSCV": .1, "XUS": .1, "REIT": .1},
    "Value-Investing (große, günstige Aktien, Industrieländer)": {"IV": 1},
    "Qualitätsaktien (Buffett-Stil, hohe Profitabilität)": {"QUAL": 1},
}
GROUP = {"100 % Welt-ETF": "Aktien pur", "Zettel B: 70 Welt / 30 Small Cap Value": "Faktoren", "Core-Satellite 80 Welt / 20 Nasdaq-100": "Core-Satellite",
         "80/20 Welt/Anleihen": "Mischportfolios"}


def series_all(df: pd.DataFrame, K: dict) -> dict:
    S = {}
    for nm, w in STATIC.items():
        if all(k in df for k in w):
            S[nm] = mix({k: df[k] for k in w}, w) if len(w) > 1 else df[list(w)[0]].dropna()
    S["Dual Momentum (GEM)"] = gem(df)
    S["Trendfolge Welt-ETF (10-Monats-Linie)"] = trend(df)
    for nm, s in K.items():
        S[nm] = s
    return S


def row(nm, r, base, tax):
    st = stats(r)
    if not st:
        return None
    st["tax"] = round(tax, 4)
    st["beat10"] = roll_beat(r, base)
    return st


def main(px: Path | None, out: Path) -> None:
    df = data()
    print("Daten", df.index[0].date(), "–", df.dropna(subset=["W"]).index[-1].date(), flush=True)
    # Gegenprobe Welt-Ersatzreihe gegen echten VT
    if "VT" in df:
        i = df[["W", "VT"]].dropna().index
        if len(i) > 24:
            print(f"  Gegenprobe Welt-Ersatzreihe vs. VT {str(i[0].date())[:7]}–: {stats(df.W[i])['cagr']*100:.1f} % vs {stats(df.VT[i])['cagr']*100:.1f} % p. a., Korrelation {df.W[i].corr(df.VT[i]):.2f}", flush=True)
    K, KTAX = {}, {}
    if px is not None and (px / "px.pkl").exists():
        D = pickle.load(open(px / "px.pkl", "rb"))
        close, vol = D["close"], D["vol"]
        eng = R1.Engine(close, vol, close["SPY"].dropna())
        snaps, today = D.get("snaps") or [], set(D["today"]) & set(close.columns)
        cache = {}

        def pit(d):
            k = d.strftime("%Y-%m")
            if k not in cache:
                cache[k] = R1.members_at(snaps, d)
            return cache[k]
        for key, el, lbl in (("sp500pit", pit, "streng"), ("today", lambda d: today, "heutige Liste – zu optimistisch")):
            p = eng.path(10, 20, 12, 0, "2000-01-01", None, el, key)
            m = eng.curve(p).resample("ME").last().pct_change().dropna()
            at = R1.after_tax(eng, p)["cagr"]
            K[f"Kairo-Depot 100 % ({lbl})"] = m
            KTAX[f"Kairo-Depot 100 % ({lbl})"] = at
            K[f"KAIRO-APP: 70 Welt / 30 Kairo-Depot ({lbl})"] = ("mix", m, .3, at)
            if key == "sp500pit":
                K["Core-Satellite 80 Welt / 20 Kairo-Depot (streng)"] = ("mix", m, .2, at)
    else:
        print("  keine Kairo-Kurse (Artefakt r1-px fehlt) – Kairo wird übersprungen", flush=True)
    R = {"A": {}, "B": {}}
    # ---------------- Teil A
    start = "2001-01"
    end = min(df.dropna(subset=["W"]).index[-1], *(v.index[-1] for v in K.values() if isinstance(v, pd.Series))) if K else df.dropna(subset=["W"]).index[-1]
    sub = df.loc[start:end]
    Kser = {}
    for nm, v in K.items():
        if isinstance(v, tuple):
            _, m, w, at = v
            Kser[nm] = mix({"W": sub["W"], "M": m.loc[start:end]}, {"W": 1 - w, "M": w})
        else:
            Kser[nm] = v.loc[start:end]
    S = {nm: v.loc[start:end] for nm, v in series_all(df.loc["1999-01":end], {}).items()}   # Vorlauf für GEM/Trend
    S.update(Kser)
    base = S["100 % Welt-ETF"]
    wat = after_tax_bh(base, TAX_ETF)
    yrs = len(base) / 12
    for half, sl in (("ganz", slice(start, str(end.date()))), ("2001–2013", slice("2001-01", "2013-12")), ("2014–heute", slice("2014-01", str(end.date())))):
        R["A"][half] = {}
        print(f"\n===== A) {half} ({sl.start[:7]}–{sl.stop[:7]}, USD, monatlich) =====", flush=True)
        print(f"  {'Strategie':58s} {'Rendite':>8s} {'Sharpe':>6s} {'MaxDD':>7s} {'schl.J.':>8s} {'unter Hoch':>10s} {'n. Steuer':>9s} {'10J vor Welt':>12s}", flush=True)
        rows = []
        for nm, r in S.items():
            r = r.loc[sl].dropna()
            if len(r) < 36 or (half == "ganz" and r.index[0] > pd.Timestamp("2001-03-31")):
                continue
            if nm in KTAX:
                tx = KTAX[nm] if half == "ganz" else np.nan
            elif nm in K and isinstance(K[nm], tuple):
                _, m, w, at = K[nm]
                n = len(r) / 12
                w_at = after_tax_bh(base.loc[sl].dropna(), TAX_ETF)
                tx = ((1 - w) * (1 + w_at) ** n + w * (1 + at) ** n) ** (1 / n) - 1 if half == "ganz" else np.nan
            elif nm.startswith(("Dual", "Trend")):
                tx = tax_yearly(r, TAX_ETF)
            else:
                tx = after_tax_bh(r, TAX_ETF)
            st = row(nm, r, base.loc[sl], tx)
            if st:
                rows.append((nm, st))
        for nm, st in sorted(rows, key=lambda x: -x[1]["cagr"]):
            R["A"][half][nm] = st
            b = st["beat10"]
            print(f"  {nm[:58]:58s} {st['cagr']*100:7.1f} % {st['sharpe']:6.2f} {st['mdd']*100:6.0f} % {st['worst_y']*100:7.0f} % {st['uw_months']:7d} Mo {(st['tax'] if st['tax']==st['tax'] else float('nan'))*100:8.1f} % {(b*100 if b is not None else float('nan')):10.0f} %", flush=True)
    # ---------------- Teil B: rollierende 15 Jahre seit 1992
    print("\n===== B) alle 15-Jahres-Zeiträume (monatlich verschoben), Rendite p. a. =====", flush=True)
    sub = df.loc["1992-01":]
    SB = series_all(sub, {})
    n = 180
    roll = {nm: ((1 + s).rolling(n).apply(np.prod, raw=True) ** (12 / n) - 1).dropna() for nm, s in SB.items()}
    bw = roll["100 % Welt-ETF"]
    print(f"  {'Strategie':58s} {'ab':>7s} {'schlechtester':>13s} {'Median':>7s} {'bester':>7s} {'vor Welt':>8s}", flush=True)
    for nm, x in sorted(roll.items(), key=lambda kv: -kv[1].median() if len(kv[1]) else 0):
        if len(x) < 24:
            continue
        i = x.index.intersection(bw.index)
        rr = {"from": str(SB[nm].index[0].date())[:7], "min": round(float(x.min()), 4), "med": round(float(x.median()), 4), "max": round(float(x.max()), 4),
              "beat": round(float((x[i] > bw[i]).mean()), 3), "n": int(len(x))}
        R["B"][nm] = rr
        print(f"  {nm[:58]:58s} {rr['from']:>7s} {rr['min']*100:12.1f} % {rr['med']*100:6.1f} % {rr['max']*100:6.1f} % {rr['beat']*100:7.0f} %", flush=True)
    out.write_text(json.dumps(R, ensure_ascii=False, indent=1, default=str))
    print("\nfertig →", out, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--px", default=None); ap.add_argument("--out", default="r6.json")
    a = ap.parse_args()
    main(Path(a.px) if a.px else None, Path(a.out))
