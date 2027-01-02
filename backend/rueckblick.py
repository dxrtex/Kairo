"""Rückblick (2.1.2027, Wunsch Jonny): Hätte der Kairo-Score in der Vergangenheit funktioniert?

Für jeden Stichtag (Ende Juni und Ende Dezember, 2012–2025) werden die Kennzahlen so berechnet, wie sie an diesem Tag
bekannt waren: nur SEC-Meldungen, die bis dahin eingereicht waren, und Kurse bis zu diesem Monat. Gerechnet wird mit
denselben Funktionen wie im echten Datenlauf (backend/valuecheck.py); den Score vergibt danach dieselbe Rechnung wie in der
App (site/index.html, tools/rueckblick.js). Verglichen wird die Rendite der folgenden 12 Monate (inkl. Dividenden).

Nicht nachbildbar: Analysten-Schätzungen der Vergangenheit (nicht kostenlos) → der Bereich „Forecast“ fehlt; geprüft werden
Qualität und Bewertung (2 von 3 Bereichen). Reine Auswertung – ändert nichts an der App, an Daten oder Strategien.

    python -m backend.rueckblick --shard 0 --shards 8 --vc vc.json   # → rb_part_0.json
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import date
from pathlib import Path

from . import valuecheck as V

KEEP = ("fcf_m", "fcf", "fcf5", "cconv", "om", "om5", "netcash", "netdebt_ebitda", "roic", "roic15", "roe", "sh3", "pe", "pe_vs5",
        "pfcf_vs5", "p_fcf", "ev_ebitda", "mc", "rev_ttm", "fcur")
TAGS = set(sum(V.FLOW.values(), ()) + sum(V.STOCK.values(), ()))


def cutoffs() -> list[date]:
    return [date(y, m, 30 if m == 6 else 31) for y in range(2012, 2026) for m in (6, 12)]


def upto(us: dict, D: date) -> dict:
    """Nur Meldungen, die bis zum Stichtag eingereicht waren (kein Blick in die Zukunft)."""
    d = D.isoformat()
    out = {}
    for tag in TAGS:
        units = (us.get(tag) or {}).get("units")
        if not units:
            continue
        u2 = {u: [r for r in rows if str(r.get("filed", "9999")) <= d] for u, rows in units.items()}
        u2 = {u: rows for u, rows in u2.items() if rows}
        if u2:
            out[tag] = {"units": u2}
    return out


def split_after(splits: list, d: str) -> float:
    f = 1.0
    for sd, r in splits:
        if sd > d and r > 0:
            f *= r
    return f


def eps_quarters(us: dict, splits: list) -> list:
    """Quartals-Gewinn je Aktie (verwässert, GAAP) mit Meldedatum, auf heutige Aktienanzahl umgerechnet (Aktiensplits).
    Viertes Quartal = Jahr minus 9 Monate."""
    fl = V.flows(us, V.FLOW["eps"])
    q = {}
    for (s, e), (v, f) in fl.items():
        n = V._len((s, e))
        if 80 <= n <= 100:
            q[e] = (v / split_after(splits, f), f)
    for (s, e), (v, f) in fl.items():
        if 330 <= V._len((s, e)) <= 380 and e not in q:
            nine = [(a, b) for (a, b) in fl if abs((V._d(a) - V._d(s)).days) <= 10 and 260 <= V._len((a, b)) <= 285]
            if nine:
                a, b = nine[0]
                v9, f9 = fl[(a, b)]
                q[e] = (v / split_after(splits, f) - v9 / split_after(splits, f9), f)
    return sorted([[f, v] for e, (v, f) in q.items()], key=lambda x: x[0])


def stock_at(us: dict, D: date, pxs: dict, splits: list, meta: dict) -> dict | None:
    d = D.isoformat()
    usD = upto(us, D)
    if not usD:
        return None
    V._today = lambda: D
    sec = V.sec_part(usD)
    if not sec or not sec.get("ttm_end") or (D - V._d(sec["ttm_end"])).days > 200:
        return None
    ym = d[:7]
    months = sorted(k for k in pxs if k <= ym)
    if not months or months[-1] != ym or len(months) < 24:
        return None
    m0 = months[0]
    y0, mo0 = map(int, m0.split("-"))
    seq, i = [], 0
    while True:                                        # lückenlose Monatsreihe (fehlende Monate = None)
        k = f"{y0 + (mo0 - 1 + i) // 12}-{(mo0 - 1 + i) % 12 + 1:02d}"
        if k > ym:
            break
        seq.append(pxs.get(k, (None, None))[0])
        i += 1
    px = pxs[ym][0]
    sh = [x for x in (sec.get("hist") or {}).get("sh") or [] if x]
    if not px or not sh:
        return None
    mc = px * split_after(splits, d) * sh[-1]          # Kurs am Stichtag (damalige Aktienanzahl) × verwässerte Aktien
    q = [x for x in eps_quarters(usD, splits) if x[0] <= d]
    yh = {"px": px, "mc": mc, "pxm": {"m0": m0, "c": seq}, "q": q, "fin": meta.get("fin"), "fx": 1.0}
    o = V.derive(sec, yh)
    r = {k: o.get(k) for k in KEEP if o.get(k) is not None}
    r.update({"fin": bool(meta.get("fin")), "ind": meta.get("ind"), "sec": meta.get("sec"), "cur": "USD"})
    if r["fin"]:
        r["roe"] = o.get("roe")
    return r


def fwd12(pxs: dict, D: date, years: int = 1):
    """Rendite der folgenden 12 Monate inkl. Dividenden (Monatsschluss zu Monatsschluss)."""
    def at(y, m, k=1):
        y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
        return pxs.get(f"{y}-{m:02d}", (None, None))[k]

    def ok(y, m):       # Kursfehler bei Yahoo (ein einzelner Monat weit weg von beiden Nachbarn) → Stichtag nicht werten
        v, n = at(y, m), [x for x in (at(y, m - 1), at(y, m + 1)) if x]
        return v and (not n or min(abs(v / x - 1) for x in n) < .35)
    a, b = at(D.year, D.month), at(D.year + years, D.month)
    if not (a and b and ok(D.year, D.month) and ok(D.year + years, D.month)):
        return None
    return round(b / a - 1, 4)


def prices(tickers: list) -> tuple[dict, dict]:
    """Monatskurse seit 2005: Schluss (nur Split-bereinigt) und Schluss inkl. Dividenden; dazu die Aktiensplits."""
    import yfinance as yf
    P, S = {}, {}
    for i in range(0, len(tickers), 80):
        chunk = tickers[i:i + 80]
        for attempt in range(3):
            try:
                df = yf.download(chunk, start="2005-01-01", interval="1mo", auto_adjust=False, actions=True,
                                 group_by="ticker", progress=False, threads=True)
                break
            except Exception as e:
                print("Kurse", e, flush=True)
                time.sleep(30)
        else:
            continue
        for t in chunk:
            try:
                x = df[t] if len(chunk) > 1 else df
                c, ac = x["Close"], x["Adj Close"]
                P[t] = {ix.strftime("%Y-%m"): (float(c[ix]), float(ac[ix])) for ix in x.index if c[ix] == c[ix] and ac[ix] == ac[ix]}
                sp = x["Stock Splits"] if "Stock Splits" in x else None
                S[t] = [(ix.strftime("%Y-%m-%d"), float(sp[ix])) for ix in x.index if sp is not None and sp[ix] == sp[ix] and sp[ix] > 0]
            except Exception:
                pass
        print(f"Kurse {i + len(chunk)}/{len(tickers)}", flush=True)
    return P, S


def main(argv=None) -> int:
    import requests
    from .earnfast import _sec_ua, ciks
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=1)
    ap.add_argument("--vc", required=True)
    ap.add_argument("--tickers")
    a = ap.parse_args(argv)
    by = json.loads(Path(a.vc).read_text())["by"]
    cm = ciks()
    ts = a.tickers.split(",") if a.tickers else sorted(t for t, o in by.items() if o.get("src") == "SEC" and o.get("fcur") == "USD" and cm.get(t))[a.shard::a.shards]
    P, S = prices(ts)
    out, t0 = [], time.time()
    for i, t in enumerate(ts):
        if t not in P:
            continue
        try:
            r = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cm[t]):010d}.json", headers=_sec_ua(), timeout=40)
            us = (r.json().get("facts") or {}).get("us-gaap") or {} if r.status_code == 200 else {}
        except Exception as e:
            print(t, e, flush=True)
            continue
        us = {k: v for k, v in us.items() if k in TAGS}
        meta = {"fin": by[t].get("fin"), "ind": by[t].get("ind"), "sec": by[t].get("sec")}
        for D in cutoffs():
            try:
                o = stock_at(us, D, P[t], S.get(t, []), meta)
            except Exception as e:
                print(t, D, repr(e), flush=True)
                continue
            if o:
                o["r12"], o["r36"] = fwd12(P[t], D), fwd12(P[t], D, 3)
                out.append({"t": t, "d": D.isoformat(), "o": o})
        time.sleep(0.9)                              # SEC: höchstens 10 Abrufe je Sekunde über alle 8 Teile
        if i % 25 == 0:
            print(f"{i}/{len(ts)} · {len(out)} Zeilen · {time.time() - t0:.0f} s", flush=True)
    Path("rb_part_%d.json" % a.shard if not a.tickers else "rb_sample.json").write_text(json.dumps(out, separators=(",", ":"), default=str))
    if a.tickers:
        for x in out[-6:]:
            print(json.dumps(x, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
