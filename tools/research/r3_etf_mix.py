"""Runde 3 (30.11.2026): Kairo-Strategie (70 % Welt-ETF + 30 % Momentum Top 10) gegen 70 % Welt-ETF + 30 % Global Small Cap Value.

Fragestellung (Jonny): langfristig über 15+ Jahre – möglichst viel Rendite bei überschaubarem Risiko.
Daten
  Welt-ETF (Vanguard FTSE All-World, VWRL/VWCE): Ersatzreihe Kenneth-French-Datenbank „Developed Markets“ (Markt gesamt, ab 1990),
      abzüglich 0,19 % Kosten p. a.; Gegenprobe ab 2008 mit dem echten Vanguard Total World (VT).
  Global Small Cap Value (Avantis AVGV, erst seit 09/2024): Ersatzreihe French „Developed Small Value“ (kleine Firmen mit
      hohem Buchwert/Kurs), abzüglich 0,39 % Kosten p. a.; Gegenprobe ab 10/2019 mit den echten Avantis-Fonds
      (60 % AVUV USA + 40 % AVDV Welt ohne USA ≈ Aufteilung von AVGV).
  Kairo-Strategie: Regel wie in der App (12-1-Momentum, Top 10, Puffer 20, vierteljährlich), Kurse aus Runde 1 – einmal mit
      der heutigen Aktienliste (zu optimistisch), einmal mit S&P-500-Mitgliedern zum Zeitpunkt (ohne Blick in die Zukunft).
Alles in US-Dollar, monatlich, Ausgleich auf 70/30 jährlich im Januar. Nach Steuer (vereinfacht): ETF-Teile kaufen & halten
mit Teilfreistellung (30 % der Gewinne steuerfrei), Momentum-Teil mit Abgeltungsteuer bei jedem Tausch (Runde 1).
Nur Analyse – keine Änderung an der App.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import pickle
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r1_fundament as R1  # noqa: E402

FF = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
TER_W, TER_SCV = 0.0019, 0.0039
TAX = 0.26375
TAX_ETF = TAX * 0.7          # Aktienfonds: 30 % Teilfreistellung


def ff_monthly(name: str) -> pd.DataFrame:
    """Erster Monatsblock einer French-CSV (Prozent → Dezimal), Index = Monatsende."""
    import requests
    raw = requests.get(FF + name, timeout=60, headers={"User-Agent": "research-script"}).content
    z = zipfile.ZipFile(io.BytesIO(raw))
    txt = z.read(z.namelist()[0]).decode("latin-1").splitlines()
    rows, head, started = [], None, False
    for ln in txt:
        parts = [p.strip() for p in ln.split(",")]
        if parts and len(parts[0]) == 6 and parts[0].isdigit():
            started = True
            rows.append(parts)
        elif started:
            break
        elif len(parts) > 2 and not parts[0] and any(parts[1:]):
            head = parts
    df = pd.DataFrame([r[1:] for r in rows], index=pd.to_datetime([r[0] for r in rows], format="%Y%m") + pd.offsets.MonthEnd(0),
                      columns=[h for h in head[1:len(rows[0])]] if head else None).apply(pd.to_numeric, errors="coerce") / 100
    return df.mask(df <= -0.99)          # −99,99 = fehlender Wert


def stats(r: pd.Series, rf: pd.Series | None = None) -> dict:
    r = r.dropna()
    if len(r) < 24:
        return {}
    v = (1 + r).cumprod()
    yrs = len(r) / 12
    cagr = v.iloc[-1] ** (1 / yrs) - 1
    vol = r.std() * math.sqrt(12)
    rfa = float(((1 + rf.reindex(r.index).fillna(0)).prod()) ** (1 / yrs) - 1) if rf is not None else 0.0
    dd = float((v / v.cummax() - 1).min())
    yr = (1 + r).groupby(r.index.year).prod() - 1
    roll12 = (1 + r).rolling(12).apply(np.prod, raw=True) - 1
    under, longest, cur = (v < v.cummax()), 0, 0
    for u in under:
        cur = cur + 1 if u else 0
        longest = max(longest, cur)
    roll10 = ((1 + r).rolling(120).apply(np.prod, raw=True)) ** (1 / 10) - 1
    return {"cagr": round(cagr, 4), "vol": round(vol, 4), "sharpe": round((cagr - rfa) / vol, 3) if vol else None, "mdd": round(dd, 4),
            "worst_y": round(float(yr.min()), 4), "worst_12m": round(float(roll12.min()), 4), "uw_months": int(longest),
            "min_10y": round(float(roll10.min()), 4) if roll10.notna().any() else None, "years": round(yrs, 1), "from": str(r.index[0].date())[:7]}


def mix(parts: dict, w: dict) -> pd.Series:
    """Monatliche Rendite einer Mischung, Ausgleich jährlich im Januar."""
    df = pd.DataFrame(parts).dropna()
    out, wt = [], dict(w)
    for d, row in df.iterrows():
        if d.month == 1:
            wt = dict(w)
        g = sum(wt[k] * (1 + row[k]) for k in w)
        out.append(g - 1)
        wt = {k: wt[k] * (1 + row[k]) / g for k in w}
    return pd.Series(out, index=df.index)


def roll_beat(a: pd.Series, b: pd.Series, n=120) -> float:
    df = pd.concat([a, b], axis=1).dropna()
    ga = (1 + df.iloc[:, 0]).rolling(n).apply(np.prod, raw=True)
    gb = (1 + df.iloc[:, 1]).rolling(n).apply(np.prod, raw=True)
    m = ga.notna() & gb.notna()
    return round(float((ga[m] > gb[m]).mean()), 3) if m.any() else None


def after_tax_bh(r: pd.Series, rate: float) -> float:
    """Kaufen & halten, am Ende versteuert (CAGR nach Steuer)."""
    g = float((1 + r.dropna()).prod())
    yrs = len(r.dropna()) / 12
    return (1 + (g - 1) * (1 - rate)) ** (1 / yrs) - 1 if g > 1 else g ** (1 / yrs) - 1


def fmt(s: dict) -> str:
    if not s:
        return "–"
    return (f"CAGR {s['cagr']*100:5.1f} % · Sharpe {s['sharpe']:.2f} · Schwankung {s['vol']*100:4.1f} % · MaxDD {s['mdd']*100:5.1f} % · "
            f"schlechtestes Jahr {s['worst_y']*100:5.1f} % · längste Zeit unter Hoch {s['uw_months']} Mon. · schlechteste 10 J. {(s['min_10y'] or 0)*100:5.1f} % p. a.")


def main(px: Path, out: Path) -> None:
    import yfinance as yf
    f3 = ff_monthly("Developed_3_Factors_CSV.zip")
    p6 = ff_monthly("Developed_6_Portfolios_ME_BE-ME_CSV.zip")
    print("French-Spalten:", list(f3.columns), list(p6.columns), "bis", f3.index[-1].date(), flush=True)
    rf = f3["RF"]
    W = (f3["Mkt-RF"] + rf) - TER_W / 12
    scv_col = [c for c in p6.columns if "SMALL" in c.upper() and "HI" in c.upper()][0]
    SCV = p6[scv_col] - TER_SCV / 12
    # echte Fonds zur Gegenprobe
    etf = {}
    for t in ("VT", "AVUV", "AVDV", "ACWI"):
        try:
            c = yf.download(t, start="2007-01-01", interval="1d", auto_adjust=True, progress=False)["Close"].squeeze().dropna()
            etf[t] = c.resample("ME").last().pct_change().dropna()
        except Exception as e:
            print("  kein", t, e, flush=True)
    # Kairo-Momentum aus Runde 1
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
    MOM, MOMP = {}, {}
    for key, el in (("today", lambda d: today), ("sp500pit", pit)):
        p = eng.path(10, 20, 12, 0, "2000-01-01", None, el, key)
        s = eng.curve(p)
        MOM[key] = s.resample("ME").last().pct_change().dropna()
        MOMP[key] = p
    R = {"meta": {"ff_until": str(f3.index[-1].date()), "scv_col": scv_col}}
    end = min(W.index[-1], MOM["today"].index[-1])

    # 0) Gegenprobe Ersatzreihen gegen echte Fonds
    print("\n===== 0) Gegenprobe: Ersatzreihen gegen echte Fonds =====", flush=True)
    if "VT" in etf:
        a, b = W.loc["2008-07":end], etf["VT"].loc["2008-07":end]
        idx = a.index.intersection(b.index)
        print(f"  Welt (French) vs. VT 2008–: CAGR {stats(a.loc[idx])['cagr']*100:.1f} % vs {stats(b.loc[idx])['cagr']*100:.1f} % · Korrelation {a.loc[idx].corr(b.loc[idx]):.2f}", flush=True)
    if "AVUV" in etf and "AVDV" in etf:
        av = (0.6 * etf["AVUV"] + 0.4 * etf["AVDV"]).dropna()
        idx = av.index.intersection(SCV.index)
        R["meta"]["avantis_check"] = {"proxy": stats(SCV.loc[idx]), "real": stats(av.loc[idx])}
        print(f"  Small Value (French) vs. Avantis 60 % AVUV + 40 % AVDV {str(idx[0].date())[:7]}–: CAGR {stats(SCV.loc[idx])['cagr']*100:.1f} % vs {stats(av.loc[idx])['cagr']*100:.1f} % · "
              f"Korrelation {SCV.loc[idx].corr(av.loc[idx]):.2f}", flush=True)

    # 1) Vergleich über mehrere Startjahre
    print("\n===== 1) Vergleich (USD, monatlich, jährlicher Ausgleich) =====", flush=True)
    R["cmp"] = {}
    for start in ("2001-01", "2008-01", "2011-01"):
        sl = slice(start, str(end.date()))
        cand = {
            "100 % Welt-ETF": W.loc[sl],
            "70/30 Welt + Global Small Cap Value": mix({"w": W.loc[sl], "s": SCV.loc[sl]}, {"w": .7, "s": .3}),
            "50/50 Welt + Global Small Cap Value": mix({"w": W.loc[sl], "s": SCV.loc[sl]}, {"w": .5, "s": .5}),
            "70/30 Kairo (heutige Liste, zu optimistisch)": mix({"w": W.loc[sl], "m": MOM["today"].loc[sl]}, {"w": .7, "m": .3}),
            "70/30 Kairo (S&P-500-Mitglieder, streng)": mix({"w": W.loc[sl], "m": MOM["sp500pit"].loc[sl]}, {"w": .7, "m": .3}),
            "100 % Global Small Cap Value": SCV.loc[sl],
        }
        print(f"\n  ab {start}:", flush=True)
        R["cmp"][start] = {}
        for nm, r in cand.items():
            st = stats(r, rf)
            R["cmp"][start][nm] = st
            print(f"   {nm:46s} {fmt(st)}", flush=True)
        a, b, c = cand["70/30 Welt + Global Small Cap Value"], cand["70/30 Kairo (S&P-500-Mitglieder, streng)"], cand["70/30 Kairo (heutige Liste, zu optimistisch)"]
        R["cmp"][start]["_beat"] = {"scv_vs_world_10y": roll_beat(a, cand["100 % Welt-ETF"]), "scv_vs_kairo_strict_10y": roll_beat(a, b), "scv_vs_kairo_today_10y": roll_beat(a, c)}
        print(f"   → 10-Jahres-Zeiträume: 70/30 SCV schlägt reinen Welt-ETF in {R['cmp'][start]['_beat']['scv_vs_world_10y']*100:.0f} %, "
              f"Kairo streng in {R['cmp'][start]['_beat']['scv_vs_kairo_strict_10y']*100:.0f} %, Kairo heutige Liste in {R['cmp'][start]['_beat']['scv_vs_kairo_today_10y']*100:.0f} % der Fälle", flush=True)

    # 2) Langfristig: Welt gegen Small Value seit 1990 (35 Jahre, ohne Kairo – Kurse dafür erst ab 2000)
    print("\n===== 2) 35 Jahre: Welt-ETF gegen 70/30 mit Global Small Cap Value (1990–) =====", flush=True)
    sl = slice(str(W.index[0].date()), str(end.date()))
    R["long"] = {"world": stats(W.loc[sl], rf), "mix_scv": stats(mix({"w": W.loc[sl], "s": SCV.loc[sl]}, {"w": .7, "s": .3}), rf), "scv": stats(SCV.loc[sl], rf)}
    for nm, k in (("100 % Welt-ETF", "world"), ("70/30 Welt + Small Cap Value", "mix_scv"), ("100 % Small Cap Value", "scv")):
        print(f"   {nm:46s} {fmt(R['long'][k])}", flush=True)
    R["long"]["beat10"] = roll_beat(mix({"w": W.loc[sl], "s": SCV.loc[sl]}, {"w": .7, "s": .3}), W.loc[sl])
    print(f"   → 70/30 SCV schlägt Welt-ETF in {R['long']['beat10']*100:.0f} % aller 10-Jahres-Zeiträume seit 1990", flush=True)
    # Jahrzehnte
    for a_, b_ in (("1990-07", "1999-12"), ("2000-01", "2009-12"), ("2010-01", "2019-12"), ("2020-01", str(end.date()))):
        w_, m_ = stats(W.loc[a_:b_]), stats(mix({"w": W.loc[a_:b_], "s": SCV.loc[a_:b_]}, {"w": .7, "s": .3}))
        print(f"   {a_[:4]}–{b_[:4]}: Welt {w_['cagr']*100:5.1f} % · 70/30 SCV {m_['cagr']*100:5.1f} %", flush=True)

    # 3) Nach Steuer (vereinfacht), ab 2001 und 2011
    print("\n===== 3) Nach deutscher Steuer (vereinfacht, je Teil kaufen & halten) =====", flush=True)
    R["tax"] = {}
    for start in ("2001-01", "2011-01"):
        sl = slice(start, str(end.date()))
        w_at, s_at = after_tax_bh(W.loc[sl], TAX_ETF), after_tax_bh(SCV.loc[sl], TAX_ETF)
        yrs = len(W.loc[sl]) / 12
        res = {"world": w_at, "scv_mix": ((.7 * (1 + w_at) ** yrs + .3 * (1 + s_at) ** yrs)) ** (1 / yrs) - 1}
        for key in ("today", "sp500pit"):
            p = [x for x in MOMP[key] if x[0] >= pd.Timestamp(start + "-01")]
            m_at = R1.after_tax(eng, p)["cagr"]
            res["kairo_" + key] = ((.7 * (1 + w_at) ** yrs + .3 * (1 + m_at) ** yrs)) ** (1 / yrs) - 1
            res["mom_" + key] = m_at
        R["tax"][start] = {k: round(float(v), 4) for k, v in res.items()}
        print(f"  ab {start}: 100 % Welt {res['world']*100:.1f} % · 70/30 Small Value {res['scv_mix']*100:.1f} % · "
              f"70/30 Kairo streng {res['kairo_sp500pit']*100:.1f} % · 70/30 Kairo heutige Liste {res['kairo_today']*100:.1f} % (p. a. nach Steuer)", flush=True)
    out.write_text(json.dumps(R, ensure_ascii=False, indent=1, default=str))
    print("\nfertig →", out, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--px", default="px"); ap.add_argument("--out", default="r3.json")
    a = ap.parse_args(); main(Path(a.px), Path(a.out))
