"""Bewertung & Qualität (31.12.2026, Wunsch Jonny: „wie StockAnalysis, aber kostenlos und seriös“).

Je Aktie die Kennzahlen, die man zur Beurteilung „ist die Aktie für ihre Verhältnisse günstig – und ist sie es zu Recht?“
braucht – ohne Punktzahl, jede mit Vergleichswert und Quelle:

  Wachstum   Umsatz nächstes Jahr, Gewinn je Aktie nächstes Jahr (Analysten-Konsens), Änderung der Gewinnschätzung in 90 Tagen
  Bewertung  Forward-KGV gegen eigenen 5-/10-Jahres-Schnitt, Kurs/freier Cashflow, EV/EBITDA (letzte 12 Monate), PEG
  Qualität   operative Marge, Kapitalrendite (ROIC), freier Cashflow (auch nach Aktienvergütung) – je mit Verlauf über 5 Jahre
  Bilanz     Net Cash (Barmittel + kurzfristige Anlagen − Finanzschulden inkl. Leasing), sonst Nettoschulden/EBITDA
  Aktionäre  Veränderung der Aktienanzahl über 3 Jahre
  Banken/Versicherungen stattdessen: Kurs/Buchwert, Eigenkapitalrendite (Verlauf)

Quellen (alle kostenlos): Pflichtberichte der Firmen bei der SEC (companyfacts, 10-K/10-Q; letzte 12 Monate = letztes
Geschäftsjahr + laufendes Jahr bis heute − gleicher Zeitraum im Vorjahr), Analysten-Konsens und Kurse von Yahoo Finance,
außerhalb der USA die Berichte von Yahoo (Quartale/Jahre). Fehlende Werte bleiben leer – nichts wird geschätzt oder aufgefüllt.
Unplausible Werte (Marge außerhalb ±100 %, KGV > 500, Abweichung SEC ↔ Yahoo > 5 %) werden markiert.

Forward-KGV im 5-/10-Jahres-Schnitt: Historische Analysten-Schätzungen gibt es nicht kostenlos. Kairo bildet sie nach:
Monatskurs ÷ tatsächlich erzielter (bereinigter) Gewinn je Aktie der folgenden 4 Quartale; für die jüngsten Monate, deren
Folgequartale noch ausstehen, zählt dafür der Analysten-Konsens. Ab jetzt schreibt Kairo zusätzlich jede Woche das echte
Forward-KGV mit („fpe_log“), sodass ein echter Verlauf entsteht.

    python -m backend.valuecheck --tickers AAPL,MSFT        # Stichprobe → vc_sample.json (Ausgabe auf dem Bildschirm)
    python -m backend.valuecheck --shard 0 --shards 8       # Teil → vc_part_0.json
    python -m backend.valuecheck --combine parts --prev alt.json   # → site/data/vc.json (mit Branchen-Mittelwerten)
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import time
from datetime import date
from pathlib import Path

from .config import ROOT

# ------------------------------------------------------------------ SEC (us-gaap)
FLOW = {   # Zeitraum-Werte
    "rev": ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
            "RevenueFromContractWithCustomerIncludingAssessedTax", "RevenuesNetOfInterestExpense"),
    "gp": ("GrossProfit",),
    "cogs": ("CostOfRevenue", "CostOfGoodsAndServicesSold"),
    "oi": ("OperatingIncomeLoss",),
    "ni": ("NetIncomeLoss", "ProfitLoss"),
    "pretax": ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"),
    "tax": ("IncomeTaxExpenseBenefit",),
    "eps": ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"),
    "ocf": ("NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets", "PaymentsToAcquireOtherPropertyPlantAndEquipment"),  # Other…: Eli Lilly
    "capl": ("PaymentsToAcquireEquipmentOnLease",),   # an Kunden vermietete Maschinen – zählen zu den Investitionen (Caterpillar)
    "sbc": ("ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"),
    "da": ("DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet", "DepreciationAndAmortization",
           "DepreciationAmortizationAndOther"),
    "dep": ("Depreciation", "OtherDepreciationAndAmortization"),   # AMD: Abschreibungen ohne immaterielle in „Other…“
    "amort": ("AmortizationOfIntangibleAssets",),
    "sh": ("WeightedAverageNumberOfDilutedSharesOutstanding",),
}
STOCK = {  # Stichtags-Werte (Bilanz)
    "cash": ("CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"),
    "sti": ("ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent", "DebtSecuritiesCurrent"),  # DebtSecuritiesCurrent: Nvidia seit 2026
    # langfristige Wertpapiere (Anleihen u. ä., keine Beteiligungen) – zählen wie bei S&P/StockAnalysis zu „Cash & Investments“
    # (1.1.2027: bei Micron rund 52 Mrd., bei Apple rund 80 Mrd.)
    "mst": ("MarketableSecurities",),            # Wertpapiere gesamt (nur wenn größer als kurz- + langfristig einzeln)
    "osti": ("OtherShortTermInvestments",),
    "lti": ("MarketableSecuritiesNoncurrent", "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent", "HeldToMaturitySecuritiesNoncurrent", "DebtSecuritiesNoncurrent"),
    # Anleihen/Kredite: manche Firmen nutzen „Notes“-Tags statt LongTermDebt (1.1.2027 per Gegenprobe gefunden: Teva 12,7 Mrd.,
    # Applied Digital 6,3 Mrd., Urban Edge 1,6 Mrd. fehlten)
    # Wandelanleihen, Kreditlinien, Senior Notes als Ersatz, wenn der Haupt-Tag an diesem Stichtag fehlt (2.1.2027 per Gegenprobe:
    # DraftKings, AST SpaceMobile, PTC, Five9 u. a.)
    "ltd": ("LongTermDebtNoncurrent", "LongTermNotesAndLoans", "LongTermNotesPayable", "ConvertibleDebtNoncurrent", "ConvertibleNotesPayable",
            "SeniorNotes", "LongTermLineOfCredit", "LongTermDebtAndCapitalLeaseObligationsNoncurrent"),
    "ltdc": ("LongTermDebtCurrent", "NotesPayableCurrent", "DebtCurrent", "ConvertibleDebtCurrent", "ConvertibleNotesPayableCurrent"),
    "ltdcl": ("LongTermDebtAndCapitalLeaseObligations",),          # Schulden inkl. Finanzierungsleasing (dann nicht doppelt zählen)
    "ltdclc": ("LongTermDebtAndCapitalLeaseObligationsCurrent",),
    "ltd_all": ("LongTermDebt", "NotesAndLoansPayable", "NotesPayable"),
    # Gesamtschulden als Kontrollwert (nur am selben Stichtag): hebt die Summe der Einzelposten an, wenn dort Teile fehlen
    # (2.1.2027 per Gegenprobe: PTC 1,6 statt 0,03 Mrd., DraftKings 2,2 statt 0,05 Mrd.)
    "dtot": ("DebtLongtermAndShorttermCombinedAmount", "DebtInstrumentCarryingAmount"),
    "std": ("ShortTermBorrowings", "CommercialPaper", "LineOfCredit", "FloorPlanNotesPayable"),   # Floor-Plan: Händlerfinanzierung (Autohäuser)
    "opl": ("OperatingLeaseLiability",),
    "opln": ("OperatingLeaseLiabilityNoncurrent",),
    "oplc": ("OperatingLeaseLiabilityCurrent",),
    "fl": ("FinanceLeaseLiability",),                              # Finanzierungsleasing (1.1.2027: bei Microsoft ~70 Mrd. – fehlte)
    "fln": ("FinanceLeaseLiabilityNoncurrent",),
    "flc": ("FinanceLeaseLiabilityCurrent",),
    "eq": ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
}
FORMS = ("10-K", "10-Q", "10-K/A", "10-Q/A", "20-F", "40-F", "20-F/A", "6-K", "6-K/A")   # 6-K: Halbjahres-/Quartalsberichte ausländischer Firmen


def _today() -> date:                        # eigene Funktion, damit Tests ein festes Datum setzen können
    return date.today()


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


def report_currency(facts: dict) -> str:
    """Berichtswährung = die Währung mit den meisten Werten bei Umsatz, Gewinn und Bilanzsumme. Ausländische Firmen melden
    manchmal einzelne Werte zusätzlich in USD (Umrechnung) – ohne feste Währung würden Yen und Dollar gemischt (Nomura 31.12.2026)."""
    cnt: dict = {}
    for tag in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "NetIncomeLoss", "Assets", "StockholdersEquity"):
        for u, rows in ((facts.get(tag) or {}).get("units") or {}).items():
            if "/" not in u and u != "shares":
                cnt[u] = cnt.get(u, 0) + len(rows)
    return max(cnt, key=cnt.get) if cnt else "USD"


def _rows(facts: dict, tag: str, cur: str = "USD") -> list:
    units = (facts.get(tag) or {}).get("units") or {}
    for u in (cur, f"{cur}/shares", "shares"):
        if u in units:
            return units[u]
    return []


def _latest(rows: list, key) -> dict:
    """Je Zeitraum (Schlüssel) der zuletzt eingereichte Wert – Korrekturen und Nachträge gewinnen."""
    best: dict = {}
    for u in rows:
        if u.get("val") is None or not u.get("end") or not str(u.get("form", "")).startswith(FORMS):
            continue
        k = key(u)
        if k is None:
            continue
        f = str(u.get("filed", ""))
        if k not in best or f > best[k][0]:
            best[k] = (f, float(u["val"]), u)
    return best


def flows(facts: dict, tags: tuple, cur: str = "USD") -> dict:
    """{(start, end): (wert, eingereicht)} aller Zeiträume (Quartal, Halbjahr, 9 Monate, Jahr), Tags zusammengeführt."""
    out: dict = {}
    for tag in tags:
        for k, (f, v, _) in _latest(_rows(facts, tag, cur), lambda u: (u["start"], u["end"]) if u.get("start") else None).items():
            out.setdefault(k, (v, f))
    return out


def stocks(facts: dict, tags: tuple, cur: str = "USD") -> dict:
    out: dict = {}
    for tag in tags:
        for k, (f, v, _) in _latest(_rows(facts, tag, cur), lambda u: u["end"]).items():
            out.setdefault(k, (v, f))
    return out


def _len(k) -> int:
    return (_d(k[1]) - _d(k[0])).days


def fiscal_years(fl: dict) -> dict:
    """{Jahresende: wert} – nur Jahreszeiträume (330–380 Tage)."""
    return {e: v for (s, e), (v, _) in fl.items() if 330 <= _len((s, e)) <= 380}


def ttm(fl: dict) -> tuple:
    """Letzte 12 Monate: (wert, stichtag). Liegt ein Quartalsbericht nach dem letzten Jahresbericht, dann
    Jahr + laufendes Jahr bis heute − gleicher Zeitraum im Vorjahr (so rechnen auch Profi-Terminals)."""
    fy = fiscal_years(fl)
    if not fy:
        return None, None
    last_fy = max(fy)
    ytd = [(s, e) for (s, e) in fl if _d(e) > _d(last_fy) and 80 <= _len((s, e)) <= 290 and abs((_d(s) - _d(last_fy)).days) <= 10]
    if not ytd:
        return fy[last_fy], last_fy
    s, e = max(ytd, key=lambda k: k[1])
    L = _len((s, e))
    prev = [(a, b) for (a, b) in fl if abs(_len((a, b)) - L) <= 10 and abs((_d(e) - _d(b)).days - 365) <= 10]
    if not prev:
        return fy[last_fy], last_fy
    return fy[last_fy] + fl[(s, e)][0] - fl[prev[0]][0], e


def latest_stock(st: dict) -> tuple:
    if not st:
        return None, None
    e = max(st)
    return st[e][0], e


def _at(st: dict, e: str):
    """Stichtagswert am Jahresende (±10 Tage für 52/53-Wochen-Jahre)."""
    if e in st:
        return st[e][0]
    near = [k for k in st if abs((_d(k) - _d(e)).days) <= 10]
    return st[near[0]][0] if near else None


def _recent(st: dict, e: str, days: int = 400):
    """Wert zum Stichtag e, sonst der jüngste Wert davor aus höchstens `days` Tagen (Leasing u. ä. stehen oft nur im
    Jahresbericht). Ältere Werte zählen nicht – das wären Tags, die eine Firma nicht mehr verwendet."""
    v = _at(st, e)
    if v is not None:
        return v
    E = _d(e)
    prev = sorted(k for k in st if 0 <= (E - _d(k)).days <= days)
    return st[prev[-1]][0] if prev else None


def _debt(S: dict, e: str | None, recent: bool = False):
    """Finanzschulden inkl. Leasing am Stichtag (Definition wie bei StockAnalysis/S&P: Anleihen, Kredite, Leasing)."""
    g = (lambda k: _at(S[k], e) if k in S else None) if e else (lambda k: latest_stock(S[k])[0] if k in S else None)
    if e and recent:
        g = lambda k: _recent(S[k], e) if k in S else None
    lt, ltc, lta, lcl, lclc = g("ltd"), g("ltdc"), g("ltd_all"), g("ltdcl"), g("ltdclc")
    if lcl is not None or lclc is not None:          # Finanzierungsleasing steckt schon in diesen Werten
        core, fin = (lcl or 0) + (lclc or 0), 0
    else:
        core = (lt or 0) + (ltc or 0) if (lt is not None or ltc is not None) else lta
        if lt is None and lta is not None and core is not None:
            core = max(core, lta)    # nur der kurzfristige Teil einzeln gemeldet, Rest steckt in „LongTermDebt“ (PTC, Adobe)
        fin = g("fl") if g("fl") is not None else (g("fln") or 0) + (g("flc") or 0)
    tot = _at(S["dtot"], e) if e and "dtot" in S else None
    if tot is not None and tot > (core or 0):
        core = tot
    if core is None and g("std") is None and g("opl") is None and g("opln") is None and not fin:
        return None
    # Leasing: größerer Wert aus Gesamtposten und Einzelteilen (BJ's: alter Gesamtposten 0,05 statt 2,2 Mrd.)
    parts = (g("opln") or 0) + (g("oplc") or 0)
    lease = max(g("opl") or 0, parts)
    return (core or 0) + (g("std") or 0) + (lease or 0) + (fin or 0)


def sec_part(facts: dict) -> dict | None:
    """us-gaap-Fakten → letzte 12 Monate, Bilanz heute, Jahresverlauf (bis 11 Jahre)."""
    cur = report_currency(facts)
    F = {k: flows(facts, t, cur) for k, t in FLOW.items()}
    S = {k: stocks(facts, t, cur) for k, t in STOCK.items()}
    if not F["rev"] and not F["ni"]:
        return None
    out: dict = {"src": "SEC"}
    T = {}
    # Stichtag = jüngster Stand von Umsatz, Gewinn oder operativem Cashflow (Umsatz-Tags werden teils aufgegeben – Exxon)
    rev_end = max((e for e in (ttm(F[k])[1] for k in ("rev", "ni", "ocf")) if e), default=None)
    if rev_end and (_today() - _d(rev_end)).days > 550:
        return None     # SEC-Zahlen uralt (Firma meldet nicht mehr per XBRL, z. B. Barrick: Stand 2010) → Yahoo-Berichte nehmen
    for k in ("rev", "oi", "ni", "pretax", "tax", "ocf", "capex", "capl", "sbc", "da", "dep", "amort"):
        # Tags einzeln prüfen und nur aktuelle Werte nehmen: Ein Tag, den die Firma vor Jahren aufgegeben hat, lieferte sonst
        # einen uralten Wert (1.1.2027: AMD-Abschreibungen 0,26 Mrd. von 2020 statt 3,1 Mrd. → EV/EBITDA 92 statt 69).
        for fl in (F[k],) + tuple(flows(facts, (tag,), cur) for tag in FLOW[k]):
            v, e = ttm(fl)
            if v is not None and (not rev_end or abs((_d(rev_end) - _d(e)).days) <= 100):
                T[k] = v
                if k == "rev":
                    out["ttm_end"] = e
                break
    if T.get("da") is None and T.get("dep") is not None:        # Abschreibungen getrennt gemeldet (Sachanlagen + immaterielle)
        T["da"] = T["dep"] + (T.get("amort") or 0)
    if T.get("rev") is None and T.get("ni") is None:
        return None     # keine Jahreszahlen (z. B. neue Holding-Gesellschaft wie Exxon 2026) → Yahoo-Berichte nehmen
    if T.get("capex") is not None and T.get("capl"):
        T["capex"] += T.pop("capl")
    out["ttm"] = T
    out["fcur"] = cur
    cash, ce = latest_stock(S["cash"])
    if ce and rev_end and (_d(rev_end) - _d(ce)).days > 200:
        cash, ce = None, None    # Cash-Tag aufgegeben (2.1.2027: Paccar – Bilanz von 2019) → keine Bilanz statt einer veralteten
    # alle Bilanzposten zum selben Stichtag wie die Barmittel – sonst mischen sich alte Werte von Tags ein, die eine Firma
    # nicht mehr verwendet (1.1.2027: Alphabet meldete Schulden unter neuem Tag, der alte Stand von 2025 blieb hängen)
    # je Tag einzeln und den größten Wert nehmen: manche Firmen melden „ShortTermInvestments“ = 0 und die Wertpapiere unter
    # einem anderen Tag (1.1.2027: Nvidia – 47 Mrd. fehlten, Net Cash −9,6 statt +38 Mrd.)
    def _best(key):
        vals = [_recent(stocks(facts, (t,), cur), ce, 100) for t in STOCK[key]] if ce else []
        vals = [v for v in vals if v is not None]
        return max(vals) if vals else None
    sti, lti = _best("sti"), _best("lti")
    lti_only = lti
    sti = (sti or 0) + (lti or 0) if sti is not None or lti is not None else None
    # Manche melden Wertpapiere nur als Gesamtposten (kurz- + langfristig) plus „sonstige kurzfristige Anlagen“
    # (1.1.2027: Coca-Cola 2,9 + 0,2 Mrd. fehlten – Net Cash −30,1 statt −25,9 Mrd.)
    alt = [v for v in (_best("mst"), _best("osti")) if v is not None]
    if alt and sum(alt) > (sti or 0):
        sti = sum(alt)
    out["bal"] = {"cash": cash, "sti": sti, "lti": lti_only, "debt": _debt(S, ce, recent=True) if ce else None, "eq": _recent(S["eq"], ce, 100) if ce else None, "end": ce}
    years = sorted(fiscal_years(F["rev"]) or fiscal_years(F["ni"]))[-11:]
    H: dict = {"y": [e[:10] for e in years]}
    for k in ("rev", "gp", "cogs", "oi", "ni", "pretax", "tax", "ocf", "capex", "sbc", "da", "eps", "sh"):
        fy = fiscal_years(F[k])
        H[k] = [next((v for ee, v in fy.items() if abs((_d(ee) - _d(e)).days) <= 10), None) for e in years]
    for k in ("cash", "sti", "eq"):
        H[k] = [_at(S[k], e) for e in years]
    H["sti"] = [(a or 0) + (b or 0) if a is not None or b is not None else None for a, b in zip(H["sti"], [_at(S["lti"], e) for e in years])]
    H["debt"] = [_debt(S, e) for e in years]
    H["gp"] = [g if g is not None else (r - c if r is not None and c is not None else None) for g, r, c in zip(H["gp"], H["rev"], H["cogs"])]
    del H["cogs"]
    out["hist"] = H
    return out


# ------------------------------------------------------------------ Kennzahlen
def _div(a, b):
    return a / b if a is not None and b not in (None, 0) else None


def _tax_rate(tax, pretax):
    r = _div(tax, pretax)
    return min(max(r, 0.0), 0.35) if r is not None and pretax and pretax > 0 else 0.21


def roic(oi, tax, pretax, debt, eq, cash, sti):
    """Kapitalrendite: operatives Ergebnis nach Steuern ÷ investiertes Kapital (Schulden + Eigenkapital − Barmittel)."""
    if oi is None or eq is None:
        return None
    ic = (debt or 0) + eq - (cash or 0) - (sti or 0)
    nopat = oi * (1 - _tax_rate(tax, pretax))
    r = _div(nopat, ic) if ic > 0 else None
    # fast kein Nettokapital (viel Bargeld gegen wenig Eigenkapital) → Rendite über 100 % sagt nichts; dann ohne Abzug der
    # Barmittel rechnen (2.1.2027: Rolls-Royce 557 %)
    if r is not None and r > 1 and (debt or 0) + eq > 0:
        r = _div(nopat, (debt or 0) + eq)
    return r


def hist_metrics(H: dict) -> dict:
    """Verläufe je Geschäftsjahr: operative Marge, ROIC, freier Cashflow (auch nach Aktienvergütung), Aktienanzahl."""
    n = len(H.get("y", []))
    g = lambda k, i: (lambda L: L[i] if i < len(L) else None)(H.get(k) or [])     # kurze Reihen → fehlt statt Absturz
    om, ro, fcf, fcfs, gm, nc = [], [], [], [], [], []
    for i in range(n):
        om.append(_div(g("oi", i), g("rev", i)))
        gm.append(_div(g("gp", i), g("rev", i)))
        c, d = g("cash", i), g("debt", i)
        nc.append((c or 0) + (g("sti", i) or 0) - (d or 0) if c is not None and d is not None else None)
        ro.append(roic(g("oi", i), g("tax", i), g("pretax", i), g("debt", i), g("eq", i), g("cash", i), g("sti", i)))
        f = g("ocf", i) - (g("capex", i) or 0) if g("ocf", i) is not None else None
        fcf.append(f)
        fcfs.append(f - (g("sbc", i) or 0) if f is not None else None)
    return {"y": [y[:4] for y in H.get("y", [])], "om": om, "roic": ro, "fcf": fcf, "fcf_sbc": fcfs, "sh": H.get("sh"),
            "rev": H.get("rev"), "eps": H.get("eps"),       # tatsächliches Wachstum der Vorjahre – zum Vergleich mit der Prognose
            "gp": H.get("gp"), "gm": gm, "oi": H.get("oi"), "ni": H.get("ni"), "nc": nc}


def ntm_eps_series(q: list, est_next4: float | None) -> list:
    """Bereinigter Gewinn je Aktie der folgenden 4 Quartale für jedes Quartalsdatum: [[datum, eps_12m]].
    q = [[datum, tatsächlich], …] aufsteigend. Fehlen Folgequartale (jüngste Zeit), wird mit dem Konsens aufgefüllt."""
    out = []
    for i, (d0, _) in enumerate(q):
        nxt = [a for _, a in q[i + 1:i + 5]]
        if len(nxt) == 4:
            out.append([d0, sum(nxt)])
        elif est_next4 is not None and len(nxt) < 4:
            out.append([d0, sum(nxt) + est_next4 * (4 - len(nxt)) / 4])
    return out


def ttm_eps_series(q: list) -> list:
    """Bereinigter Gewinn je Aktie der letzten 4 gemeldeten Quartale je Meldedatum: [[datum, eps_12m]]."""
    return [[q[i][0], sum(a for _, a in q[i - 3:i + 1])] for i in range(3, len(q))]


def _months(pxm: dict) -> list:
    y0, m0 = map(int, pxm["m0"].split("-"))
    return [(date(y0 + (m0 - 1 + i) // 12, (m0 - 1 + i) % 12 + 1, 28), c) for i, c in enumerate(pxm["c"])]


def px_at(pxm: dict | None, ym: str):
    """Monatsschlusskurs für „JJJJ-MM“ (z. B. Ende des Geschäftsjahres)."""
    if not pxm:
        return None
    for d, c in _months(pxm):
        if d.strftime("%Y-%m") == ym:
            return c
    return None


def fwd_pe_history(pxm: dict | None, q: list, est_next4: float | None, years: int) -> dict | None:
    """Ø Forward-KGV der letzten `years` Jahre (Monatskurs ÷ Gewinn je Aktie der folgenden 12 Monate)."""
    if not pxm or not q or len(q) < 6:
        return None
    return pe_history(pxm, ntm_eps_series(q, est_next4), years)


def pe_history(pxm: dict | None, ser: list, years: int) -> dict | None:
    """Ø KGV der letzten `years` Jahre: Monatskurs ÷ Gewinn je Aktie laut `ser` (Stand der letzten Meldung davor).
    Nur wenn ≥ 80 % der Monate einen positiven Gewinn haben – sonst nicht aussagekräftig (None)."""
    if not pxm or not ser:
        return None
    months = _months(pxm)
    end = months[-1][0]
    start = date(end.year - years, end.month, 28)
    vals, n, line = [], 0, []
    for d, c in months:
        if d <= start or c is None:
            continue
        n += 1
        prev = [e for dd, e in ser if _d(dd) <= d]   # Stand nach der letzten Meldung vor diesem Monat
        pe = None
        if prev and prev[-1] > 0 and 0 < c / prev[-1] < 500:
            pe = c / prev[-1]
            vals.append(pe)
        line.append([d.strftime("%Y-%m"), None if pe is None else round(pe, 1)])
    if n < years * 12 * 0.8 or len(vals) < n * 0.8:
        return None
    return {"avg": round(statistics.fmean(vals), 2), "med": round(statistics.median(vals), 2), "n": len(vals), "ser": line}


def q_complete(q: list | None, ttm_end: str | None) -> bool:
    """Enthält die Quartalsliste schon den Bericht zum jüngsten Quartal laut SEC? (Meldung liegt nach dem Quartalsende.)"""
    if not ttm_end:
        return True
    return bool(q) and _d(q[-1][0]) > _d(ttm_end)


def ntm_eps(est: dict, q: list, now: float | None = None) -> float | None:
    """Gewinn je Aktie der nächsten 12 Monate = noch offene Quartale des laufenden Geschäftsjahres (Jahresschätzung minus
    schon gemeldete Quartale) + anteilig das nächste Geschäftsjahr. Genauer als die reine Zeitgewichtung, weil schon
    gemeldete Quartale nicht doppelt zählen (1.1.2027, Abgleich mit StockAnalysis bei Microsoft/Nvidia)."""
    e0, e1, lfy = est.get("eps0"), est.get("eps1"), est.get("lfy")
    if e0 is None or e1 is None or not lfy:
        return None
    start = date.fromtimestamp(lfy)
    rep_ = [a for d, a in q if (_d(d) - start).days > 85 and (now is None or _d(d) <= date.fromtimestamp(now))]
    k = len(rep_)
    if not 0 <= k <= 3:
        return None
    rest = e0 - sum(rep_)
    if k and rest <= 0:
        return None
    return rest + e1 * k / 4


def fy_adj_eps(q: list, ends: list) -> list:
    """Bereinigter Gewinn je Aktie je Geschäftsjahr = Summe der 4 Quartalsmeldungen, die zu diesem Jahr gehören
    (gemeldet zwischen 272 Tagen vor und 100 Tagen nach dem Jahresende; Banken melden das 1. Quartal schon Mitte April). Gleiche Basis wie die Analysten-Schätzungen."""
    out = []
    for e in ends:
        E = _d(e)
        xs = [a for d, a in q if -272 < (_d(d) - E).days <= 100]
        out.append(round(sum(xs), 4) if len(xs) == 4 else None)
    return out


def _mean5(L: list):
    """Mittelwert der letzten 5 Geschäftsjahre mit Wert (mindestens 3) → (Ø, Anzahl Jahre)."""
    v = [x for x in (L or []) if x is not None][-5:]
    return (statistics.fmean(v), len(v)) if len(v) >= 3 else (None, 0)


def _med5(L: list):
    """Median der letzten 5 Geschäftsjahre mit Wert (mindestens 3) → (Median, Anzahl Jahre)."""
    v = [x for x in (L or []) if x is not None][-5:]
    return (statistics.median(v), len(v)) if len(v) >= 3 else (None, 0)


def _vs(now, ref):
    """Abweichung vom 5-Jahres-Schnitt in Prozent – nur wenn beide dasselbe Vorzeichen haben (sonst nicht sinnvoll)."""
    if now is None or ref is None or ref == 0 or (now > 0) != (ref > 0):
        return None
    return round(now / ref - 1, 4)


def five_year(out: dict, src: dict, yh: dict, fx: float) -> dict:
    """Je Kennzahl der Schnitt der letzten 5 Geschäftsjahre und die Abweichung von heute (Wunsch Jonny 31.12.2026)
    plus die Jahrestabelle wie bei StockAnalysis (5 Jahre Ist + dieses und nächstes Jahr Schätzung)."""
    H, hm = src.get("hist") or {}, out["hist"]
    ends, q, pxm = H.get("y") or [], yh.get("q") or [], yh.get("pxm")
    est = yh.get("est") or {}
    px = yh.get("px") or (pxm["c"][-1] if pxm and pxm.get("c") else None)
    A = fy_adj_eps(q, ends) if q else [None] * len(ends)
    P = [px_at(pxm, e[:7]) for e in ends]
    r: dict = {}
    # Qualität
    for k, L, now in (("om", hm.get("om"), out.get("om")), ("fcf", hm.get("fcf"), out.get("fcf")), ("nc", hm.get("nc"), out.get("netcash"))):
        m, n = _mean5(L)
        if m is not None:
            r[f"{k}5"], r[f"{k}5_n"] = (_r4(m) if k == "om" else _r(m)), n
            r[f"{k}_vs5"] = _vs(now, m)
    cc = [f / n if f is not None and n and n > 0 else None for f, n in zip(hm.get("fcf") or [], hm.get("ni") or [])]
    m, n = _mean5([min(x, 5.0) if x is not None else None for x in cc])      # Ausreißer (Gewinn fast null) gedeckelt
    if m is not None:
        r["cc5"], r["cc5_n"], r["cc_vs5"] = _r4(m), n, _vs(out.get("cconv"), m)
    # KGV (letzte 12 Monate, bereinigt) gegen Monats-Schnitt der letzten 5 Jahre
    t4 = sum(a for _, a in q[-4:]) if len(q) >= 4 else None
    r["pe"] = round(px / t4, 2) if px and t4 and t4 > 0 and px / t4 < 500 else None
    if not q_complete(q, out.get("ttm_end")):
        # Yahoo liefert das jüngste Quartal manchmal (noch) nicht – dann Börsenwert ÷ Gewinn der letzten 12 Monate laut Bericht
        # (1.1.2027: Meta-KGV sprang je nach Abruf zwischen 24,0 und 26,8)
        ni = out.get("ni_ttm")
        r["pe"] = _ratio(out.get("mc") or yh.get("mc"), ni, fx) if ni and ni > 0 else None
    h = pe_history(pxm, ttm_eps_series(q), 5) if len(q) >= 8 else None
    if not h and len(q) >= 8:                  # kürzere Börsen-/Gewinnhistorie (Börsengang, Abspaltung): 3-Jahres-Schnitt, gekennzeichnet
        h = pe_history(pxm, ttm_eps_series(q), 3)
        if h:
            r["pe5_y"] = 3
    if h:
        r["pe5"], r["pe_vs5"] = h["med"], _vs(r["pe"], h["med"])   # Median: robust gegen einzelne Hype-Jahre
    # Kurs / freier Cashflow je Geschäftsjahr: Börsenwert am Jahresende (Kurs × Aktienanzahl; Aktiensplits ausgeklammert)
    sh, mc = H.get("sh") or [None] * len(ends), yh.get("mc")
    shl = next((x for x in reversed(sh) if x), None)
    pf = []
    for i, f in enumerate(hm.get("fcf") or []):
        if f and f > 0 and P[i] and px and mc:
            s = (sh[i] / shl) if sh[i] and shl else 1.0
            s = s if 0.7 <= s <= 1.4 else 1.0          # Faktor ≥ 1,4 = Aktiensplit, kein echter Rückkauf
            pf.append(mc * P[i] / px * s / (f * fx))
        else:
            pf.append(None)
    m, n = _med5([x for x in pf if x is None or x < 500])
    if m is not None:
        r["pfcf5"], r["pfcf5_n"], r["pfcf_vs5"] = round(m, 2), n, _vs(out.get("p_fcf"), m)
    # PEG je Geschäftsjahr: Kurs am Jahresende ÷ Gewinn des Folgejahres, geteilt durch das Gewinnwachstum p. a. über 2 Jahre
    pg = []
    for i in range(len(ends)):
        a0, a2 = (A[i - 1] if i >= 1 else None), (A[i + 1] if i + 1 < len(A) else None)
        g = _cagr(a2, a0, 2)
        v = P[i] / a2 / (g * 100) if P[i] and a2 and a2 > 0 and g and g > 0 else None
        pg.append(v if v is not None and v <= 10 else None)      # PEG über 10 (kaum Wachstum) wäre nicht aussagekräftig
    m, n = _mean5(pg)
    if m is not None:
        r["peg5"], r["peg5_n"], r["peg_vs5"] = round(m, 2), n, _vs(out.get("peg"), m)
    # Jahrestabelle: 5 Jahre Ist + Schätzung dieses und nächstes Geschäftsjahr
    k5 = slice(-5, None)
    fy = {"y": [e[:4] for e in ends][k5], "rev": (hm.get("rev") or [])[k5], "gp": (hm.get("gp") or [])[k5], "oi": (hm.get("oi") or [])[k5],
          "ni": (hm.get("ni") or [])[k5], "eps": A[k5], "fcf": (hm.get("fcf") or [])[k5],
          "pe": [round(p / a, 2) if p and a and a > 0 and p / a < 500 else None for p, a in zip(P, A)][k5]}
    if fy["y"] and (est.get("rev0") or est.get("eps0")):
        y1 = int(fy["y"][-1])
        fy["e"] = [{"y": str(y1 + 1), "rev": _r(est.get("rev0")), "eps": est.get("eps0"), "n": est.get("n0"), "rev_prev": _r(est.get("rev_prev")), "eps_prev": est.get("eps_prev"),
                    "pe": round(px / est["eps0"], 2) if px and est.get("eps0") and est["eps0"] > 0 else None},
                   {"y": str(y1 + 2), "rev": _r(est.get("rev1")), "eps": est.get("eps1"), "n": est.get("n"),
                    "pe": round(px / est["eps1"], 2) if px and est.get("eps1") and est["eps1"] > 0 else None}]
    if fy["y"]:
        r["fy"] = fy
    return r


def derive(sec: dict | None, yh: dict) -> dict:
    """Alle Kennzahlen aus SEC-Teil (oder Yahoo-Berichten außerhalb der USA) und Yahoo-Teil."""
    ys = yh.get("stmt")
    # 20-F/40-F-Firmen melden nur jährlich – sind die SEC-Zahlen älter als 200 Tage und Yahoo hat Quartale, gelten diese
    if sec and ys and not ys.get("annual") and ys.get("ttm_end") and sec.get("ttm_end") and (_d(ys["ttm_end"]) - _d(sec["ttm_end"])).days > 200:
        sec = None
    src = sec or ys or {}
    T, B = dict(src.get("ttm", {})), src.get("bal", {})
    fill = []
    if sec and ys:                           # einzelne Lücken der SEC-Daten (anderer Tag) mit Yahoo-Berichten füllen – markiert
        for k in ("oi", "da", "sbc"):
            if T.get(k) is None and (ys.get("ttm") or {}).get(k) is not None:
                T[k] = ys["ttm"][k]
                fill.append(k)
    fx = yh.get("fx") or 1.0                 # Berichtswährung → Kurswährung
    mc = yh.get("mc")
    out: dict = {"src": src.get("src"), "ttm_end": src.get("ttm_end"), "cur": yh.get("cur"), "fcur": src.get("fcur") or yh.get("fcur"),
                 "mc": _r(mc), "rev_ttm": _r(T.get("rev")), "yahoo_fill": fill}
    if src is ys and ys.get("annual"):
        out["ttm_ann"] = 1                   # Zahlen = letztes Geschäftsjahr (Firma meldet keine Quartale)
    # Wachstum (Konsens)
    est = yh.get("est") or {}
    out["rev_g1"] = _g(est.get("rev1"), est.get("rev0"))
    out["eps_g1"] = _g(est.get("eps1"), est.get("eps0"))
    # Spanne der Analysten (niedrigste/höchste Schätzung) – zeigt, wie einig sie sich sind
    out["rev_g1_lo"], out["rev_g1_hi"] = _g(est.get("rev1_lo"), est.get("rev0")), _g(est.get("rev1_hi"), est.get("rev0"))
    out["eps_g1_lo"], out["eps_g1_hi"] = _g(est.get("eps1_lo"), est.get("eps0")), _g(est.get("eps1_hi"), est.get("eps0"))
    tr = yh.get("trend") or {}
    out["eps_rev90"] = _g(tr.get("now"), tr.get("d90"))
    out["n_an"] = est.get("n")
    for k in ("rev0", "rev1", "rev_prev"):
        out[k] = _r(est.get(k))
    for k in ("eps0", "eps1", "eps_prev"):
        out[k] = est.get(k)
    out["rm"] = yh.get("rm")                  # Analysten-Urteil (1 = Starker Kauf … 5 = Verkaufen)
    # Bewertung
    fpe = yh.get("fpe")
    out["fpe"] = round(fpe, 2) if fpe and 0 < fpe < 500 else None
    # eigenes Forward-KGV auf die nächsten 12 Monate (gleiche Basis wie die Nachbildung des 5-/10-Jahres-Schnitts)
    mixed = yh.get("est_fx") and not yh.get("q_fx")       # Schätzungen umgerechnet, Quartale nicht: nicht mischen
    e4 = ntm_eps(est, yh.get("q") or []) if q_complete(yh.get("q"), out.get("ttm_end")) and not mixed else None
    if e4 is not None:
        est["eps_next4"] = e4
    px, e4n = yh.get("px"), est.get("eps_next4")
    out["fpe_ntm"] = round(px / e4n, 2) if px and e4n and e4n > 0 and px / e4n < 500 else None
    q, e4 = yh.get("qe") or yh.get("q") or [], est.get("eps_next4")
    for yrs in (5, 10):
        h = fwd_pe_history(yh.get("pxm"), q, e4, yrs)
        if h:
            out[f"fpe{yrs}"] = h["med"]
            out["fpe_ser"] = h["ser"]                 # Verlauf für den Chart (wie TIKR/Koyfin): 10 Jahre, sonst 5
    if not out.get("fpe5"):
        h = fwd_pe_history(yh.get("pxm"), q, e4, 3)
        if h:
            out["fpe5"], out["fpe5_y"], out["fpe_ser"] = h["med"], 3, h["ser"]
    if out["fpe_ntm"] and out.get("fpe5"):
        out["fpe_vs5"] = round(out["fpe_ntm"] / out["fpe5"] - 1, 4)
    # ohne gemeldete Investitionen kein freier Cashflow (sonst würde der operative Cashflow als FCF gelten – Eli Lilly 1.1.2027)
    fcf = T["ocf"] - T["capex"] if T.get("ocf") is not None and T.get("capex") is not None else None
    fcf_s = fcf - (T.get("sbc") or 0) if fcf is not None else None
    out["fcf"], out["fcf_sbc"] = _r(fcf), _r(fcf_s)
    out["sbc_share"] = round(T["sbc"] / fcf, 4) if T.get("sbc") is not None and fcf and fcf > 0 else None
    out["p_fcf"] = _ratio(mc, fcf, fx)
    out["fcf_yield"] = round(1 / out["p_fcf"], 4) if out["p_fcf"] else None
    ebitda = T["oi"] + T["da"] if T.get("oi") is not None and T.get("da") is not None else None
    debt, cash, sti = B.get("debt"), B.get("cash"), B.get("sti")
    netcash = (cash or 0) + (sti or 0) - (debt or 0) if cash is not None and debt is not None else None
    out["ebitda"], out["netcash"] = _r(ebitda), _r(netcash)
    if mc and netcash is not None and ebitda:
        ev = mc - netcash * fx
        out["ev_ebitda"] = round(ev / (ebitda * fx), 2) if ebitda > 0 else None
    if netcash is not None and netcash < 0 and ebitda and ebitda > 0:
        out["netdebt_ebitda"] = round(-netcash / ebitda, 2)
    g2 = _cagr(est.get("eps1"), est.get("eps_prev"), 2)     # erwartetes Gewinnwachstum p. a. vom letzten bis zum nächsten Geschäftsjahr
    out["peg"] = round(out["fpe"] / (g2 * 100), 2) if out["fpe"] and g2 and g2 > 0 else None
    # Qualität
    out["om"] = _r4(_div(T.get("oi"), T.get("rev")))
    out["roic"] = _r4(roic(T.get("oi"), T.get("tax"), T.get("pretax"), debt, B.get("eq"), cash, sti))
    out["hist"] = hist_metrics(src.get("hist") or {})
    # Burggraben-Check (Feedback 2.1.2027): in wie vielen der letzten 5 Geschäftsjahre lag der ROIC über 15 %?
    _ro = [x for x in (out["hist"].get("roic") or [])[-5:] if x is not None]
    out["roic15"] = [sum(1 for x in _ro if x >= .15), len(_ro)] if len(_ro) >= 3 else None
    sh = [x for x in (out["hist"].get("sh") or []) if x]
    out["sh3"] = _r4(sh[-1] / sh[-4] - 1) if len(sh) >= 4 and sh[-4] > 0 else None
    out["fcf_m"] = _r4(_div(fcf, T.get("rev")))
    # Cash Conversion (1.1.2027): freier Cashflow ÷ Nettogewinn – entlarvt Gewinne, die nur auf dem Papier stehen
    out["ni_ttm"] = _r(T.get("ni"))
    out["cconv"] = _r4(fcf / T["ni"]) if fcf is not None and T.get("ni") and T["ni"] > 0 else None
    out["nc_mc"] = _r4(netcash * fx / mc) if netcash is not None and mc else None
    out.update(five_year(out, src, yh, fx))
    # Banken/Versicherungen
    out["fin"] = bool(yh.get("fin"))
    if out["fin"]:
        out["pb"] = yh.get("pb")
        out["roe"] = _r4(_div(T.get("ni"), B.get("eq")))
    out["beat"] = yh.get("beat")               # [geschlagen, von, Ø Überraschung]
    out["flags"] = flags(out, yh)
    return out


def flags(o: dict, yh: dict) -> list:
    """Plausibilitätsprüfung: auffällige Werte werden markiert statt stillschweigend übernommen."""
    f = []
    if o.get("ttm_end"):
        try:
            if (date.today() - _d(o["ttm_end"])).days > 200:
                f.append("berichte_veraltet")
        except ValueError:
            pass
    if o.get("n_an") is not None and o["n_an"] < 3:
        f.append("wenige_analysten")
    if o.get("fpe") and o.get("fpe_ntm") and abs(o["fpe"] / o["fpe_ntm"] - 1) > .25:
        f.append("forward_kgv_yahoo_abweichung")
    if o.get("om") is not None and not -1 <= o["om"] <= 1:
        f.append("om_unplausibel")
    ysh = yh.get("y_fcf")                    # Gegenprobe: freier Cashflow SEC ↔ Yahoo
    if o.get("src") == "SEC" and ysh and o.get("fcf") and abs(o["fcf"] / ysh - 1) > .05:
        f.append("fcf_sec_yahoo_abweichung")
    yrev, rev = yh.get("y_rev"), o.get("rev_ttm")
    if o.get("src") == "SEC" and yrev and rev and abs(rev / yrev - 1) > .05:
        f.append("umsatz_sec_yahoo_abweichung")
    return f


def _g(a, b):
    return round(a / b - 1, 4) if a is not None and b not in (None, 0) and b > 0 else None


def _cagr(a, b, n):
    return (a / b) ** (1 / n) - 1 if a and b and a > 0 and b > 0 else None


def _ratio(mc, x, fx):
    return round(mc / (x * fx), 2) if mc and x and x > 0 else None


def _r(v):
    return None if v is None else round(v)


def _r4(v):
    return None if v is None or not math.isfinite(v) else round(v, 4)


# ------------------------------------------------------------------ Yahoo
# Banken/Versicherungen: freier Cashflow, Marge und Net Cash sind dort nicht aussagekräftig. Zahlungsdienste (Visa, PayPal)
# heißen bei Yahoo ebenfalls „Credit Services“ – sie bleiben normale Firmen.
FIN_IND = ("bank", "insurance", "capital markets", "asset management", "mortgage")


def _est_row(df, key):
    try:
        return df.loc[key]
    except Exception:
        return None


def _num(v):
    try:
        v = float(v)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def yahoo_part(t: str, need_stmt: bool) -> dict:
    """Kurs, Börsenwert, Forward-KGV, Konsens (Umsatz/Gewinn dieses und nächstes Jahr), Schätzungsänderung,
    bereinigter Gewinn je Quartal (bis 12 Jahre), Monatskurse; außerhalb der USA auch die Berichte."""
    import yfinance as yf
    tk = yf.Ticker(t)
    try:                                     # yfinance wirft bei manchen Börsen IndexError (31.12.2026: ~800 Aktien fielen so ganz weg)
        info = tk.get_info() or {}
    except Exception:
        info = {}
        try:
            fi = tk.fast_info
            info = {"currency": fi.get("currency"), "marketCap": fi.get("marketCap"), "currentPrice": fi.get("lastPrice")}
        except Exception:
            pass
    yh: dict = {"cur": info.get("currency"), "mc": _num(info.get("marketCap")), "fpe": _num(info.get("forwardPE")), "px": _num(info.get("currentPrice")),
                "pb": _num(info.get("priceToBook")), "sec": info.get("sector"), "ind": info.get("industry"), "rm": _num(info.get("recommendationMean"))}
    # zweite Quelle für die Gegenprobe (Yahoo-Kennzahlen, Berichtswährung): letzte 12 Monate und Bilanz
    yh["yi"] = {"rev": _num(info.get("totalRevenue")), "ni": _num(info.get("netIncomeToCommon")), "ocf": _num(info.get("operatingCashflow")),
                "ebitda": _num(info.get("ebitda")), "cash": _num(info.get("totalCash")), "debt": _num(info.get("totalDebt"))}
    ind = str(info.get("industry") or "").lower()
    yh["fin"] = info.get("sector") == "Financial Services" and any(w in ind for w in FIN_IND)
    fc = info.get("financialCurrency")
    yh["fcur"] = fc
    if fc and yh["cur"] and fc != yh["cur"]:
        try:
            r = tk_rate(fc, yh["cur"])
            if r:
                yh["fx"] = r
        except Exception:
            pass
    est = {}
    try:
        ee = tk.get_earnings_estimate()
        r0, r1 = _est_row(ee, "0y"), _est_row(ee, "+1y")
        est["eps0"], est["eps1"] = _num(r0["avg"]) if r0 is not None else None, _num(r1["avg"]) if r1 is not None else None
        if r1 is not None:
            est["eps1_lo"], est["eps1_hi"] = _num(r1.get("low")), _num(r1.get("high"))
        est["n"] = int(_num(r1["numberOfAnalysts"]) or 0) if r1 is not None else None
        est["n0"] = int(_num(r0["numberOfAnalysts"]) or 0) if r0 is not None else None
        est["eps_prev"] = _num(r0["yearAgoEps"]) if r0 is not None and "yearAgoEps" in r0.index else None
        # Gewinn der nächsten 12 Monate: laufendes und nächstes Geschäftsjahr nach Restlaufzeit gewichtet (übliche Methode der Terminals)
        nfy = _num(info.get("nextFiscalYearEnd"))
        if nfy and est.get("eps0") is not None and est.get("eps1") is not None:
            f = min(max((nfy - time.time()) / (365.25 * 86400), 0.0), 1.0)
            est["eps_next4"] = f * est["eps0"] + (1 - f) * est["eps1"]
        est["lfy"] = _num(info.get("lastFiscalYearEnd"))
    except Exception:
        pass
    try:
        re_ = tk.get_revenue_estimate()
        r0, r1 = _est_row(re_, "0y"), _est_row(re_, "+1y")
        est["rev0"], est["rev1"] = _num(r0["avg"]) if r0 is not None else None, _num(r1["avg"]) if r1 is not None else None
        if r1 is not None:
            est["rev1_lo"], est["rev1_hi"] = _num(r1.get("low")), _num(r1.get("high"))
        est["rev_prev"] = _num(r0["yearAgoRevenue"]) if r0 is not None and "yearAgoRevenue" in r0.index else None
    except Exception:
        pass
    yh["est"] = est
    try:
        tr = _est_row(tk.get_eps_trend(), "+1y")
        if tr is not None:
            yh["trend"] = {"now": _num(tr["current"]), "d90": _num(tr["90daysAgo"])}
    except Exception:
        pass
    try:
        ed = tk.get_earnings_dates(limit=60)
        rows = [(str(ix)[:10], _num(r.get("Reported EPS")), _num(r.get("EPS Estimate"))) for ix, r in ed.iterrows()] if ed is not None else []
        yh["q"] = sorted([[d, a] for d, a, _ in rows if a is not None])
        # Konsens kurz vor jeder Meldung (für die Nachbildung des historischen Forward-KGV näher an der damaligen Erwartung)
        yh["qe"] = sorted([[d, e if e is not None else a] for d, a, e in rows if a is not None])
        # Überraschung der letzten 4 gemeldeten Quartale (gemeldet vs. Konsens) – „Underpromise & Overdeliver“ (Feedback 2.1.2027)
        sp = sorted([(d, a, e) for d, a, e in rows if a is not None and e is not None and abs(e) > 1e-9])[-4:]
        if len(sp) >= 2:
            yh["beat"] = [sum(1 for _, a, e in sp if a > e), len(sp), round(statistics.fmean((a - e) / abs(e) for _, a, e in sp), 4)]
    except Exception:
        yh["q"] = []
    # Gewinn je Aktie in Kurswährung und je gehandeltem Papier: Bei manchen ADRs meldet Yahoo die Quartalsgewinne und Schätzungen in
    # Heimatwährung oder je Originalaktie (2.1.2027: Novo Nordisk KGV 1,6 statt ~11, Takeda 274). Maßstab ist Yahoos eigenes KGV
    # (Kurs ÷ KGV = Gewinn je Papier in Kurswährung); weicht unsere Summe der letzten 4 Quartale stark ab, wird alles umgerechnet.
    try:
        tpe, q = _num(info.get("trailingPE")), yh.get("q") or []
        t4 = sum(a for _, a in q[-4:]) if len(q) >= 4 else None
        fpe_y = _num(info.get("forwardPE"))
        # Gegencheck mit Yahoos Forward-KGV (bereinigte Basis wie die Quartale): passt der Vorwärts-Gewinn zu unseren Quartalen,
        # liegt kein Einheitenfehler vor, sondern nur der Abstand GAAP ↔ bereinigt (2.1.2027: AbbVie-Quartale wurden sonst auf
        # GAAP geschrumpft → Forward-KGV-Schnitt 31,5 statt ~15, Aktie wirkte 57 % günstiger als üblich)
        same_unit = bool(fpe_y and fpe_y > 0 and yh.get("px") and t4 and t4 > 0 and .4 <= yh["px"] / fpe_y / t4 <= 2.5)
        if tpe and tpe > 0 and yh.get("px") and t4 and t4 > 0 and not same_unit:
            s = yh["px"] / tpe / t4
            if not .6 <= s <= 1.6 and 1e-4 < s < 1e4:
                yh["eps_scale"] = round(s, 6)
                yh["q"] = [[d, a * s] for d, a in q]
                yh["qe"] = [[d, a * s] for d, a in yh.get("qe") or []]
    except Exception:
        pass
    # Schätzungen getrennt prüfen (können in anderer Einheit kommen als die gemeldeten Quartale): Maßstab Yahoos Forward-KGV
    try:
        fpe_y, E = _num(info.get("forwardPE")), yh.get("est") or {}
        ref = E.get("eps1") or E.get("eps0")
        if fpe_y and fpe_y > 0 and yh.get("px") and ref and ref > 0:
            s = yh["px"] / fpe_y / ref
            if not .5 <= s <= 2 and 1e-4 < s < 1e4:
                yh["est_scale"] = round(s, 6)
                for k in ("eps0", "eps1", "eps_prev", "eps1_lo", "eps1_hi", "eps_next4"):
                    if E.get(k) is not None:
                        E[k] = E[k] * s
    except Exception:
        pass
    try:
        fix_fx(yh, _num(info.get("forwardPE")), _num(info.get("trailingPE")))
    except Exception:
        pass
    try:
        fix_units(yh, _num(info.get("forwardPE")), _num(info.get("trailingPE")))
    except Exception:
        pass
    try:
        h = tk.history(period="12y", interval="1mo", auto_adjust=False)["Close"].dropna()
        h = h[h.index.day == 1] if len(h) else h
        yh["pxm"] = {"m0": h.index[0].strftime("%Y-%m"), "c": [round(float(v), 4) for v in h]} if len(h) else None
    except Exception:
        yh["pxm"] = None
    try:                                     # Gegenprobe, Lückenfüller und Ersatz außerhalb der USA: Yahoo-Berichte (4 Quartale = letzte 12 Monate)
        st = yahoo_stmt(tk)
        if st:
            st["fcur"] = fc
            yh["y_rev"], yh["y_fcf"] = st["ttm"].get("rev"), (st["ttm"]["ocf"] - (st["ttm"].get("capex") or 0)) if st["ttm"].get("ocf") is not None else None
            yh["stmt"] = st
    except Exception as exc:
        yh["stmt_err"] = repr(exc)[:160]
    return yh


def fix_fx(yh: dict, fpe_y: float | None, tpe: float | None) -> None:
    """Gewinn je Aktie in Berichtswährung, Kurs in Handelswährung bei nahe beieinander liegenden Währungen (2.1.2027: ASML und
    Unilever – Schätzungen und Quartale in Euro, Kurs in Dollar → KGV 40 statt 34, Forward-KGV 23,5 statt ~20). Die grobe
    Prüfung oben fängt nur große Abstände (Dänische Krone, Yuan); Euro ↔ Dollar liegt mit ~17 % innerhalb ihrer Spanne.
    Maßstab ist Yahoos eigenes KGV (in Handelswährung): Entspricht der Abstand dem Wechselkurs, wird umgerechnet. Bei SAP, TSMC
    und den meisten ADRs liefert Yahoo schon Dollar – dann passt der Abstand nicht zum Kurs, und es ändert sich nichts."""
    fx, px, E, q = yh.get("fx"), yh.get("px"), yh.get("est") or {}, yh.get("q") or []
    if not (fx and px and px > 0 and abs(fx - 1) > .03):
        return
    ref = E.get("eps1") or E.get("eps0")
    s = px / fpe_y / ref if fpe_y and fpe_y > 0 and ref and ref > 0 else None
    # Schätzungen in Berichtswährung: Yahoos Gewinn (Kurs ÷ Forward-KGV) weicht um etwa den Wechselkurs ab, nicht um ~0
    if not (s and abs(s / fx - 1) < .10 and abs(s - 1) > .03):
        return
    for k in ("eps0", "eps1", "eps_prev", "eps1_lo", "eps1_hi", "eps_next4"):
        if E.get(k) is not None:
            E[k] = E[k] * fx
    yh["est_fx"] = fx
    # gemeldete Quartale kommen aus derselben Quelle: mit umrechnen, wenn auch Yahoos KGV grob in diese Richtung weist
    t4 = sum(a for _, a in q[-4:]) if len(q) >= 4 else None
    sq = px / tpe / t4 if tpe and tpe > 0 and t4 and t4 > 0 else None
    # zweite Probe (2.1.2027, Constellation Software): Yahoos KGV ist GAAP, die Quartale bereinigt – dann passt die erste Probe
    # nicht. Stimmen die Quartale des letzten Geschäftsjahres mit Yahoos Vorjahresgewinn in Berichtswährung überein, sind auch
    # sie in Berichtswährung und werden mit umgerechnet (sonst mischt das Forward-KGV Dollar und Kanadische Dollar).
    same = False
    ep, lfy = E.get("eps_prev"), E.get("lfy")
    if ep and ep > 0 and lfy:
        L = date.fromtimestamp(lfy)
        xs = [a for d, a in q if -272 < (_d(d) - L).days <= 100]
        same = len(xs) == 4 and sum(xs) > 0 and abs(sum(xs) / (ep / fx) - 1) < .15
    if (sq and abs(sq / fx - 1) < .20 and abs(sq - 1) > .03) or same:
        yh["q"] = [[d, a * fx] for d, a in q]
        yh["qe"] = [[d, a * fx] for d, a in yh.get("qe") or []]
        yh["q_fx"] = fx


def fix_units(yh: dict, fpe_y: float | None, tpe: float | None) -> None:
    """Schätzungen in falscher Einheit erkennen, wenn auch Yahoos eigenes Forward-KGV davon betroffen ist (dann greift die
    Prüfung oben nicht, weil beide gleich falsch sind). Zwei Fälle (2.1.2027):
    1. Währung: Schätzungen und Quartale in Berichtswährung, Kurs in Handelswährung (Kaspi: Tenge gegen Dollar → KGV 0,01).
    2. Aktiensplit: Schätzungen noch je alter Aktie, Kurs und gemeldete Quartale schon je neuer (Tokyo Electron: Forward-KGV
       5,6 statt ~26; viele japanische Werte). Erkennung: Yahoos „Vorjahresgewinn“ passt nicht zu den gemeldeten Quartalen
       dieses Jahres, und erst die Umrechnung macht Forward- und normales KGV zueinander stimmig."""
    E, q, px, fx = yh.get("est") or {}, yh.get("q") or [], yh.get("px"), yh.get("fx")
    keys = ("eps0", "eps1", "eps_prev", "eps1_lo", "eps1_hi", "eps_next4")
    if not px or px <= 0:
        return
    e1 = E.get("eps1") or E.get("eps0")
    # 1. Währung
    if fx and not .2 <= fx <= 5 and e1 and e1 > 0 and px / e1 < 1 and 2 <= px / (e1 * fx) <= 300:
        for k in keys:
            if E.get(k) is not None:
                E[k] = E[k] * fx
        t4 = sum(a for _, a in q[-4:]) if len(q) >= 4 else None
        if t4 and t4 > 0 and px / t4 < 1 and 2 <= px / (t4 * fx) <= 500:
            yh["q"] = [[d, a * fx] for d, a in q]
            yh["qe"] = [[d, a * fx] for d, a in yh.get("qe") or []]
        yh["fpe"] = round(px / E["eps1"], 2) if E.get("eps1") and E["eps1"] > 0 else None
        yh["est_fx"] = fx
        return
    # 2. Aktiensplit (nur gleiche Währung – sonst wäre es Fall 1)
    if fx and abs(fx - 1) > .02:
        return
    ep, lfy, e1 = E.get("eps_prev"), E.get("lfy"), E.get("eps1")
    if not (ep and ep > 0 and lfy and e1 and e1 > 0 and fpe_y and fpe_y > 0 and tpe and tpe > 0 and len(q) >= 4):
        return
    t4 = sum(a for _, a in q[-4:])
    if not (t4 > 0 and .6 <= px / tpe / t4 <= 1.6):     # gemeldete Quartale müssen zu Yahoos KGV passen
        return
    L = date.fromtimestamp(lfy)
    xs = [a for d, a in q if -272 < (_d(d) - L).days <= 100]
    if len(xs) != 4 or sum(xs) <= 0:
        return
    r = sum(xs) / ep                                   # tatsächlicher Vorjahresgewinn ÷ Yahoos Vorjahresgewinn
    k = (tpe / fpe_y) / (e1 / ep)                      # vom KGV-Verhältnis unterstelltes Wachstum ÷ geschätztes Wachstum
    if .02 <= r < .6 and fpe_y / tpe < .35 and not .5 <= k <= 2 and .6 <= k * r <= 1.6 and 5 <= fpe_y / r <= 150:
        for kk in keys:
            if E.get(kk) is not None:
                E[kk] = E[kk] * r
        yh["fpe"] = round(fpe_y / r, 2)
        yh["est_split"] = round(r, 4)


def tk_rate(a: str, b: str) -> float | None:
    import yfinance as yf
    h = yf.Ticker(f"{a}{b}=X").history(period="5d")["Close"].dropna()
    return float(h.iloc[-1]) if len(h) else None


Y_ROWS = {"rev": ("TotalRevenue", "OperatingRevenue"), "gp": ("GrossProfit",), "oi": ("OperatingIncome", "TotalOperatingIncomeAsReported"),
          "ni": ("NetIncomeCommonStockholders", "NetIncome"), "pretax": ("PretaxIncome",), "tax": ("TaxProvision",),
          "da": ("ReconciledDepreciation", "DepreciationAndAmortization", "DepreciationAmortizationDepletion"),
          "ocf": ("OperatingCashFlow", "CashFlowFromContinuingOperatingActivities"),   # 2.1.2027: ASML, Unilever u. a. nur unter dem zweiten Namen
          "capex": ("CapitalExpenditure", "CapitalExpenditureReported"), "sbc": ("StockBasedCompensation",), "sh": ("DilutedAverageShares",),
          "eps": ("DilutedEPS",)}
Y_BAL = {"cash": ("CashAndCashEquivalents",), "sti": ("OtherShortTermInvestments", "ShortTermInvestments"),
         "debt": ("TotalDebt",), "eq": ("StockholdersEquity", "CommonStockEquity")}


def _yrow(df, keys):
    for k in keys:
        if df is not None and k in df.index:
            return df.loc[k]
    return None


def _yalign(r, ys: list, sign: int = 1) -> list:
    """Zeile einer Yahoo-Jahrestabelle auf die Jahresliste ys (aufsteigend) abbilden, Abweichung bis 10 Tage."""
    if r is None:
        return [None] * len(ys)
    by = {str(c)[:10]: _num(v) for c, v in r.items()}
    out = []
    for y in ys:
        v = by.get(y)
        if v is None:
            near = [d for d in by if abs((_d(d) - _d(y)).days) <= 10]
            v = by[near[0]] if near else None
        out.append(v * sign if v is not None else None)
    return out


def yahoo_stmt(tk) -> dict | None:
    # freq="quarterly" liefert die Zeilen als „TotalRevenue“ (wie die Jahrestabellen); .quarterly_income_stmt hätte „Total Revenue“
    qi, qc, qb = tk.get_income_stmt(freq="quarterly"), tk.get_cashflow(freq="quarterly"), tk.get_balance_sheet(freq="quarterly")
    ai, ac, ab = tk.get_income_stmt(), tk.get_cashflow(), tk.get_balance_sheet()
    T = {}
    for k, keys in Y_ROWS.items():
        if k in ("sh", "eps"):
            continue
        r = _yrow(qi if k in ("rev", "gp", "oi", "ni", "pretax", "tax", "da") else qc, keys)
        if r is None and k == "da":
            r = _yrow(qc, keys)
        if r is not None:
            v = [_num(x) for x in list(r.values)[:4]]
            if len(v) == 4 and all(x is not None for x in v):
                T[k] = sum(v) * (-1 if k == "capex" else 1)
    te = str(qi.columns[0])[:10] if qi is not None and len(qi.columns) else None
    if T.get("rev") is None and T.get("ni") is None:
        # Keine 4 Quartale: Europa, Australien, Hongkong, Schweiz melden halbjährlich (2.1.2027: Nestlé, LVMH, Tencent, CSL,
        # Rolls-Royce u. a. – rund 950 Aktien ganz ohne Zahlen). Dann gilt das letzte Geschäftsjahr, als „Jahresbericht“ markiert.
        T, te = {}, str(ai.columns[0])[:10] if ai is not None and len(ai.columns) else None
        for k, keys in Y_ROWS.items():
            if k in ("sh", "eps"):
                continue
            df = ai if k in ("rev", "gp", "oi", "ni", "pretax", "tax", "da") else ac
            r = _yrow(df, keys)
            if r is None and k == "da":
                r = _yrow(ac, keys)
            if r is not None and len(r.values) and df is not None and str(df.columns[0])[:10] == te:
                v = _num(r.values[0])
                if v is not None:
                    T[k] = v * (-1 if k == "capex" else 1)
        if T.get("rev") is None and T.get("ni") is None:
            return None
        T["annual"] = 1
    B = {}
    for k, keys in Y_BAL.items():
        r = _yrow(qb, keys)
        if r is not None:
            B[k] = _num(r.values[0])
    H: dict = {"y": [str(c)[:10] for c in reversed(list(ai.columns))]} if ai is not None and len(ai.columns) else {"y": []}
    for k, keys in Y_ROWS.items():
        df = ai if k in ("rev", "gp", "oi", "ni", "pretax", "tax", "da", "sh", "eps") else ac
        r = _yrow(df, keys)
        if r is None and k == "da":
            r = _yrow(ac, keys)
        # nach Datum zuordnen: Gewinn-, Cashflow- und Bilanztabelle haben bei Yahoo teils unterschiedlich viele Jahre
        # (2.1.2027: Toyota, Honda – 4 gegen 5 Spalten → Absturz, Aktie fehlte ganz)
        H[k] = _yalign(r, H["y"], -1 if k == "capex" else 1)
    for k, keys in Y_BAL.items():
        H[k] = _yalign(_yrow(ab, keys), H["y"])
    ann = bool(T.pop("annual", 0))
    return {"src": "Yahoo", "ttm": T, "bal": B, "hist": H, "ttm_end": te, "annual": ann}


# ------------------------------------------------------------------ IFRS-Berichte bei der SEC (20-F/6-K)
# Ausländische Firmen mit US-Notierung (Unilever, BAT, HSBC, Rio Tinto, Novo …) melden der SEC nach IFRS. Yahoo hat für diese
# Papiere keine Berichte (2.1.2027: über 70 große Aktien ohne Zahlen). Die IFRS-Tags werden auf die US-GAAP-Namen abgebildet,
# dann rechnet derselbe Code (letzte 12 Monate aus Jahr + Halbjahr, Bilanz zum selben Stichtag, Verlauf).
IFRS_MAP = [   # (US-GAAP-Name, IFRS-Tags in Reihenfolge der Vorliebe)
    ("Revenues", ("Revenue", "RevenueFromContractsWithCustomers")),
    ("GrossProfit", ("GrossProfit",)), ("CostOfRevenue", ("CostOfSales",)),
    ("OperatingIncomeLoss", ("ProfitLossFromOperatingActivities",)),
    ("NetIncomeLoss", ("ProfitLossAttributableToOwnersOfParent",)), ("ProfitLoss", ("ProfitLoss",)),
    ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", ("ProfitLossBeforeTax",)),
    ("IncomeTaxExpenseBenefit", ("IncomeTaxExpenseContinuingOperations",)),
    ("EarningsPerShareDiluted", ("DilutedEarningsLossPerShare",)),
    ("NetCashProvidedByUsedInOperatingActivities", ("CashFlowsFromUsedInOperatingActivities",)),
    ("PaymentsToAcquirePropertyPlantAndEquipment", ("PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "PurchaseOfPropertyPlantAndEquipment",
        "PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets",
        "PurchaseOfPropertyPlantAndEquipmentAndIntangibleAssets")),
    ("ShareBasedCompensation", ("ExpenseFromSharebasedPaymentTransactionsWithEmployees", "ExpenseFromSharebasedPaymentTransactions")),
    ("DepreciationDepletionAndAmortization", ("DepreciationAndAmortisationExpense", "DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss")),
    ("Depreciation", ("DepreciationExpense", "DepreciationPropertyPlantAndEquipment")), ("AmortizationOfIntangibleAssets", ("AmortisationExpense", "AmortisationIntangibleAssetsOtherThanGoodwill")),
    ("WeightedAverageNumberOfDilutedSharesOutstanding", ("AdjustedWeightedAverageShares",)),
    ("CashAndCashEquivalentsAtCarryingValue", ("CashAndCashEquivalents",)),
    ("StockholdersEquity", ("EquityAttributableToOwnersOfParent", "Equity")),
    ("Assets", ("Assets",)),
    ("OperatingLeaseLiability", ("LeaseLiabilities",)),   # IFRS 16: alle Leasingverträge in der Bilanz – zählen wie bei S&P zu den Schulden
]


def ifrs_as_usgaap(ifr: dict) -> dict:
    out = {}
    for us, tags in IFRS_MAP:
        for tg in tags:
            if tg in ifr:
                out[us] = ifr[tg]
                break
    if "Borrowings" in ifr:                  # Gesamtschulden; Einzelposten dann nicht zusätzlich zählen
        out["LongTermDebt"] = ifr["Borrowings"]
    else:
        for us, tg in (("LongTermDebtNoncurrent", "LongtermBorrowings"), ("LongTermDebtNoncurrent", "NoncurrentPortionOfNoncurrentBorrowings"),
                       ("LongTermDebtCurrent", "CurrentPortionOfLongtermBorrowings"), ("ShortTermBorrowings", "ShorttermBorrowings")):
            if tg in ifr and us not in out:
                out[us] = ifr[tg]
    return out


def sec_facts(facts: dict) -> dict:
    """US-GAAP, oder – wenn dort weder Umsatz noch Gewinn stehen – die IFRS-Berichte in US-GAAP-Namen."""
    us = facts.get("us-gaap") or {}
    if any(k in us for k in FLOW["rev"] + FLOW["ni"]):
        return us
    ifr = facts.get("ifrs-full") or {}
    return ifrs_as_usgaap(ifr) if ifr else us


# ------------------------------------------------------------------ Gegenprobe mit mehreren Quellen
# Welche Werte hängen an welcher Rohzahl? Ist eine Rohzahl unsicher, fallen diese Werte weg (Kriterium „nicht prüfbar“)
XC_DROP = {
    "rev": ("rev_ttm", "om", "om_vs5", "fcf_m"),
    "ni": ("ni_ttm", "cconv", "cc_vs5"),
    "ocf": ("fcf", "fcf_sbc", "fcf_m", "fcf_yield", "p_fcf", "pfcf_vs5", "fcf_vs5", "cconv", "cc_vs5"),
    "ebitda": ("ebitda", "ev_ebitda", "netdebt_ebitda"),
    "netcash": ("netcash", "nc_mc", "nc_vs5", "ev_ebitda", "netdebt_ebitda", "roic"),
}
XC_TOL = {"rev": .05, "ni": .10, "ocf": .10, "netcash": .15}


def _agree(a, b, tol: float, absmin: float = 0.0) -> bool:
    if a is None or b is None:
        return False
    d = abs(a - b)
    return d <= tol * max(abs(a), abs(b)) or d <= absmin


def xcheck(sec: dict, yh: dict, mc_rep: float | None, get_stmt) -> dict:
    # Zeitraum muss passen: Yahoo zeigt die letzten 12 Monate von heute – sind unsere Berichtszahlen älter als 5 Monate
    # (Halbjahresmelder), wäre ein Unterschied kein Fehler, sondern ein anderer Zeitraum. Dann nur Markierung „Berichte veraltet“.
    te = sec.get("ttm_end")
    if te and (_today() - _d(te)).days > 150:
        return {}
    """Eigene Rohzahlen (SEC) gegen Yahoo-Kennzahlen prüfen; bei Abweichung entscheidet eine dritte Quelle
    (Yahoo-Quartalsberichte). Ergebnis je Rohzahl: [eigen, Yahoo, Yahoo-Berichte, Urteil]; Urteil „ok“ wird nicht gespeichert.
    Urteil „falsch“: beide anderen Quellen stimmen überein, die eigene nicht. „unsicher“: keine zwei Quellen stimmen überein.
    Kleine Beträge zählen nicht: Bilanzdifferenzen unter 3 % vom Börsenwert ändern keine Kennzahl spürbar."""
    yi = yh.get("yi") or {}
    T, B = sec.get("ttm") or {}, sec.get("bal") or {}
    if (yh.get("fcur") or "USD") != (sec.get("fcur") or "USD"):
        return {}
    ours = {"rev": T.get("rev"), "ni": T.get("ni"), "ocf": T.get("ocf"),
            "netcash": (B.get("cash") or 0) + (B.get("sti") or 0) - B["debt"] if B.get("cash") is not None and B.get("debt") is not None else None}
    # EBITDA nicht im Quellenvergleich: Yahoo rechnet Sonderposten heraus (1.1.2027: Bill, Teva, Edwards – anders abgegrenzt,
    # nicht falsch). Stattdessen Plausibilität der Abschreibungen (der AMD-Fehler) in apply_xcheck/da_check.
    yv = {"rev": yi.get("rev"), "ni": yi.get("ni"), "ocf": yi.get("ocf"),
          "netcash": yi["cash"] - yi["debt"] if yi.get("cash") is not None and yi.get("debt") is not None else None}
    absmin = {"netcash": .03 * mc_rep if mc_rep else 0.0}
    st, out = None, {}
    for k, a in ours.items():
        b = yv.get(k)
        if a is None or b is None:
            continue
        alts = [a]
        if k == "netcash" and B.get("lti"):      # Yahoo zählt langfristige Wertpapiere nicht zu Cash – beide Lesarten gelten
            alts.append(a - B["lti"])
        if any(_agree(x, b, XC_TOL[k], absmin.get(k, 0)) for x in alts):
            continue
        if st is None:
            try:
                st = get_stmt() or {}
            except Exception:
                st = {}
        s3, b3 = st.get("ttm") or {}, st.get("bal") or {}
        c = {"rev": s3.get("rev"), "ni": s3.get("ni"), "ocf": s3.get("ocf"),
             "netcash": (b3.get("cash") or 0) + (b3.get("sti") or 0) - b3["debt"] if b3.get("cash") is not None and b3.get("debt") is not None else None}[k]
        if any(_agree(x, c, XC_TOL[k], absmin.get(k, 0)) for x in alts):
            continue                              # Yahoo-Kennzahl veraltet oder anders abgegrenzt, Berichte bestätigen uns
        verdict = "falsch" if _agree(b, c, XC_TOL[k], absmin.get(k, 0)) else "unsicher"
        out[k] = [a, b, c, verdict]
    return out


def da_check(sec: dict) -> dict:
    """Abschreibungen unplausibel klein (unter 1 % vom Umsatz und unter 20 % der Investitionen, bei nennenswerten
    Investitionen) → EBITDA unsicher. AMD hatte 0,6 % vom Umsatz; Google/Lilly investieren viel, schreiben aber > 2 % ab."""
    T = sec.get("ttm") or {}
    da, capex, rev = T.get("da"), T.get("capex"), T.get("rev")
    if da is None or not capex or not rev or capex < .02 * rev or da >= .2 * capex or da >= .01 * rev:
        return {}
    return {"ebitda": [T["oi"] + da if T.get("oi") is not None else None, None, None, "unsicher"]}


def apply_xcheck(o: dict, xc: dict) -> None:
    """Unsichere Rohzahlen: abhängige Kennzahlen entfernen (der Score zählt sie dann als „nicht prüfbar“)."""
    if not xc:
        return
    xc = dict(xc)
    # Net Cash: stimmen Yahoo-Kennzahlen und Yahoo-Bilanz überein und nur die SEC-Standardfelder weichen ab, fehlen dort meist
    # Schulden unter firmeneigenen Tags (2.1.2027: GM/Ford/Deere – Schulden der Finanztöchter, Versorger). Dann gilt die Mehrheit:
    # Yahoo-Wert übernehmen und Net Cash, Net Cash/Börsenwert, EV/EBITDA, Nettoschulden/EBITDA neu rechnen – gekennzeichnet.
    nc = xc.get("netcash")
    old = o.get("netcash")
    if nc and nc[3] == "falsch" and nc[1] is not None and old and o.get("nc_mc") is not None:
        new = nc[1]
        k = o["nc_mc"] / old                                  # = Kurs-Wechselkurs / Börsenwert
        o["netcash"], o["nc_mc"] = _r(new), _r4(new * k)
        if o.get("ev_ebitda") is not None and 1 - old * k > 0 and 1 - new * k > 0:
            o["ev_ebitda"] = round(o["ev_ebitda"] * (1 - new * k) / (1 - old * k), 2)
        else:
            o["ev_ebitda"] = None
        eb = o.get("ebitda")
        o["netdebt_ebitda"] = round(-new / eb, 2) if new < 0 and eb and eb > 0 else None
        xc["netcash"] = [nc[0], nc[1], nc[2], "ersetzt"]
    o["xc"] = {k: [_r(v[0]), _r(v[1]), _r(v[2]), v[3]] for k, v in xc.items()}
    keep = {"netcash", "nc_mc", "ev_ebitda", "netdebt_ebitda"} if xc.get("netcash", [0, 0, 0, ""])[3] == "ersetzt" else set()
    drop = sorted({d for k in xc for d in XC_DROP[k] if o.get(d) is not None and not (k == "netcash" and d in keep)})
    for d in drop:
        o[d] = None
    o["xc_drop"] = drop


# ------------------------------------------------------------------ Lauf
def one(t: str, cik: int | None) -> dict | None:
    sec, facts = None, {}
    if cik:
        import requests
        from .earnfast import _sec_ua
        r = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json", headers=_sec_ua(), timeout=40)
        if r.status_code == 200:
            facts = r.json().get("facts", {})
            us = facts.get("us-gaap") or {}
            sec = sec_part(us) if any(k in us for k in FLOW["rev"] + FLOW["ni"]) else None
    yh = yahoo_part(t, need_stmt=sec is None)
    if sec is None and not yh.get("stmt") and facts.get("ifrs-full"):
        # Auslandsaktie ohne Yahoo-Berichte: IFRS-Originalberichte bei der SEC (Unilever, BAT, Rio Tinto …)
        sec = sec_part(ifrs_as_usgaap(facts["ifrs-full"]))
    o = derive(sec, yh)
    if sec and o.get("src") == "SEC" and not yh.get("fin"):
        import yfinance as yf
        mc_rep = yh["mc"] / (yh.get("fx") or 1.0) if yh.get("mc") else None
        try:                                  # Gegenprobe darf eine Aktie nie zum Absturz bringen
            apply_xcheck(o, {**xcheck(sec, yh, mc_rep, lambda: yahoo_stmt(yf.Ticker(t))), **da_check(sec)})
        except Exception as e:
            print(f"  Gegenprobe {t}: {e}", flush=True)
    o["sec"], o["ind"] = yh.get("sec"), yh.get("ind")
    if yh.get("stmt_err"):
        o["stmt_err"] = yh["stmt_err"]
    if o["fpe"]:
        o["fpe_log"] = [[time.strftime("%Y-%m-%d"), o["fpe"]]]
    return o


def combine(parts: list[Path], prev: Path | None) -> dict:
    """Teile zusammenführen, das wöchentliche Forward-KGV fortschreiben, Branchen-Mediane berechnen."""
    old = {}
    if prev and prev.exists():
        try:
            old = json.loads(prev.read_text()).get("by", {})
        except Exception:
            old = {}
    by: dict = {}
    for p in parts:
        by.update(json.loads(p.read_text()))
    for t, o in by.items():                  # echtes Forward-KGV über die Zeit (eigene Aufzeichnung, höchstens 10 Jahre wöchentlich)
        log = (old.get(t) or {}).get("fpe_log") or []
        new = o.get("fpe_log") or []
        if new and (not log or log[-1][0] != new[-1][0]):
            log = log + new
        o["fpe_log"] = log[-520:]
    for t, o in old.items():
        by.setdefault(t, o)
    med: dict = {}
    for key in ("ind", "sec"):
        groups: dict = {}
        for o in by.values():
            if o.get(key):
                groups.setdefault(o[key], []).append(o)
        for g, xs in groups.items():
            if len(xs) < 8:
                continue
            m = {}
            for k in ("fpe", "p_fcf", "ev_ebitda", "om", "roic", "pb", "roe"):   # pb/roe: Banken & Versicherungen
                v = [x[k] for x in xs if x.get(k) is not None]
                if len(v) >= 8:
                    m[k] = round(statistics.median(v), 4)
            med[f"{key}:{g}"] = m
    xc = sorted(t for t, o in by.items() if o.get("xc"))
    print(f"Gegenprobe: {len(xc)} von {len(by)} Aktien mit widersprüchlichen Rohzahlen (Kriterien ausgeblendet): {', '.join(xc[:60])}", flush=True)
    return {"generated": time.strftime("%Y-%m-%d"), "n": len(by), "xc_n": len(xc), "med": med, "by": by}


DETAIL = ("hist", "fpe_log", "fpe_ser", "fy", "flags", "yahoo_fill", "stmt_err")


def slim(vc: dict) -> tuple[dict, dict]:
    """Für die App: kleine vc.json (nur Werte für Screener und Karte) + Details je Aktie (Verläufe) für die Detaildateien."""
    by, det = {}, {}
    for t, o in (vc.get("by") or {}).items():
        by[t] = {k: v for k, v in o.items() if k not in DETAIL and v is not None and v != []}
        if o.get("flags"):
            by[t]["fl"] = o["flags"]
        if o.get("yahoo_fill"):
            by[t]["yf"] = o["yahoo_fill"]
        d = {k: o[k] for k in ("hist", "fpe_log", "fpe_ser", "fy") if o.get(k)}
        if d:
            det[t] = d
    return {"generated": vc.get("generated"), "n": len(by), "med": vc.get("med", {}), "by": by}, det


def main(argv=None) -> int:
    from .earnfast import ciks
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers")
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=1)
    ap.add_argument("--combine")
    ap.add_argument("--prev")
    a = ap.parse_args(argv)
    if a.combine:
        res = combine(sorted(Path(a.combine).glob("vc_part_*.json")), Path(a.prev) if a.prev else None)
        dst = ROOT / "site" / "data" / "vc.json"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(json.dumps(res, separators=(",", ":")))
        print(f"vc.json: {res['n']} Aktien, {len(res['med'])} Branchen")
        return 0
    cm = ciks()
    if a.tickers:
        ts = a.tickers.split(",")
    else:
        from .universe import load as load_universe          # dieselben Aktien wie Screener und Fundamentaldaten (ab 2 Mrd. USD)
        ts = sorted(set(load_universe()["ticker"]))[a.shard::a.shards]
    out, t0, failed = {}, time.time(), []

    def run(t: str, waits=(20, 40, 80)) -> bool:
        """Eine Aktie holen; bei Yahoo-Drosselung (429) mit Pause wiederholen. False = (noch) nicht geschafft."""
        import traceback
        for w in waits:
            try:
                o = one(t, cm.get(t))
                if o:
                    out[t] = o
                return True
            except Exception as exc:
                if "429" in str(exc) or "Too Many" in str(exc) or "Rate" in str(exc):
                    time.sleep(w)
                    continue
                tb = traceback.extract_tb(exc.__traceback__)[-1]
                print(f"{t}: {exc!r} ({Path(tb.filename).name}:{tb.lineno})")
                return True
        return False
    for i, t in enumerate(ts):
        if not run(t):
            failed.append(t)            # 31.12.2026: früher fiel die Aktie nach 3 Fehlversuchen still weg (u. a. Microsoft)
        time.sleep(0.25)
        if i % 50 == 0:
            print(f"{i}/{len(ts)} · {len(out)} · {time.time() - t0:.0f} s", flush=True)
    if failed:                          # zweiter Durchgang nach einer Pause – Yahoo gibt nach ein paar Minuten wieder frei
        print(f"Gedrosselt: {len(failed)} Aktien – zweiter Versuch nach 3 Minuten", flush=True)
        time.sleep(180)
        left = [t for t in failed if not run(t, (60, 120, 240))]
        print(f"Nach dem zweiten Versuch fehlen noch {len(left)}: {', '.join(left[:30])}", flush=True)
    name = "vc_sample.json" if a.tickers else f"vc_part_{a.shard}.json"
    Path(name).write_text(json.dumps(out, separators=(",", ":"), default=str))
    if a.tickers:
        for t, o in out.items():
            print(t, json.dumps({k: v for k, v in o.items() if k not in ("hist", "fpe_log")}, default=str), flush=True)
            print("   Verlauf", json.dumps(o.get("hist"), default=str), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
