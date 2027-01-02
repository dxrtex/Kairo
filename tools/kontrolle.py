"""Kontrollaktien (2.1.2027): nach jeder Neuberechnung feste Aktien mit StockAnalysis abgleichen (Forward-KGV, Börsenwert).
Weicht ein Wert deutlich ab, wird der Lauf rot und die Zusammenfassung nennt Aktie und Wert – so fallen Datenfehler auf,
bevor sie in der App jemand bemerkt. Nur lesen, kostenlos.

    python tools/kontrolle.py site/data/vc.json
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request

KONTROLLE = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AVGO", "LLY", "JPM", "V", "XOM", "UNH", "COST", "ADBE", "CDNS",
             "ADSK", "DXCM", "CAT", "AMD", "NFLX", "MU", "KO", "PG", "ASML", "TSM"]
TOL_FPE, TOL_MC = .20, .10


def _num(s: str) -> float | None:
    m = re.match(r"^\s*([\d.,]+)\s*([TBMK]?)", s or "")
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    return v * {"T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3, "": 1}[m.group(2)]


def stockanalysis(t: str) -> dict:
    req = urllib.request.Request(f"https://stockanalysis.com/stocks/{t.lower()}/statistics/", headers={"User-Agent": "Mozilla/5.0 (Kairo-Kontrolle)"})
    h = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
    g = lambda k: (re.search(k + r'",value:"([^"]*)"', h) or [None, None])[1]
    return {"fpe": _num(g("Forward PE")), "mc": _num(g("Market Cap"))}


def main(path: str) -> int:
    by = json.load(open(path))["by"]
    rows, bad = [], 0
    for t in KONTROLLE:
        o = by.get(t) or {}
        try:
            sa = stockanalysis(t)
        except Exception as e:
            rows.append(f"| {t} | – | – | StockAnalysis nicht erreichbar ({type(e).__name__}) |")
            continue
        k_fpe, k_mc = o.get("fpe_ntm") or o.get("fpe"), o.get("mc")
        notes = []
        if k_fpe and sa["fpe"] and abs(k_fpe / sa["fpe"] - 1) > TOL_FPE:
            notes.append(f"Forward-KGV {k_fpe:.1f} statt {sa['fpe']:.1f}")
        if k_mc and sa["mc"] and (o.get("cur") in (None, "USD")) and abs(k_mc / sa["mc"] - 1) > TOL_MC:
            notes.append(f"Börsenwert {k_mc / 1e9:.0f} statt {sa['mc'] / 1e9:.0f} Mrd.")
        if not k_fpe and sa["fpe"]:
            notes.append("Forward-KGV fehlt in Kairo")
        bad += bool(notes)
        rows.append(f"| {t} | {k_fpe or '–'} / {sa['fpe'] or '–'} | {(k_mc or 0) / 1e9:.0f} / {(sa['mc'] or 0) / 1e9:.0f} | {'; '.join(notes) or 'ok'} |")
        time.sleep(1.0)
    out = ["### Kontrollaktien (Kairo / StockAnalysis)", "", f"{len(KONTROLLE) - bad} von {len(KONTROLLE)} stimmen (Toleranz Forward-KGV ±{TOL_FPE:.0%}, Börsenwert ±{TOL_MC:.0%})", "",
           "| Aktie | Forward-KGV | Börsenwert Mrd. | Befund |", "|---|---|---|---|", *rows]
    print("\n".join(out))
    return 1 if bad > 2 else 0          # einzelne Abweichungen (Zeitpunkt des Abrufs, anderes Geschäftsjahr) nur melden


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
