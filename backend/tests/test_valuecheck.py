"""Bewertung & Qualität: Rechenwege mit künstlichen SEC-Daten prüfen (ohne Netz)."""
from backend import valuecheck as V


def fact(start, end, val, form="10-K", filed="2026-02-01"):
    d = {"end": end, "val": val, "form": form, "filed": filed}
    if start:
        d["start"] = start
    return d


def facts(**tags):
    return {t: {"units": {"USD": rows}} for t, rows in tags.items()}


def test_ttm_jahr_plus_laufendes_jahr_minus_vorjahr():
    f = facts(Revenues=[fact("2024-10-01", "2025-09-30", 400.0), fact("2025-10-01", "2025-12-31", 120.0, "10-Q"),
                        fact("2024-10-01", "2024-12-31", 100.0, "10-Q")])
    v, e = V.ttm(V.flows(f, ("Revenues",)))
    assert v == 420.0 and e == "2025-12-31"            # 400 + 120 − 100


def test_ttm_nur_jahr_wenn_kein_quartal():
    f = facts(Revenues=[fact("2025-01-01", "2025-12-31", 500.0)])
    assert V.ttm(V.flows(f, ("Revenues",))) == (500.0, "2025-12-31")


def test_korrektur_gewinnt():
    f = facts(Revenues=[fact("2025-01-01", "2025-12-31", 500.0, filed="2026-02-01"), fact("2025-01-01", "2025-12-31", 510.0, "10-K/A", "2026-05-01")])
    assert V.ttm(V.flows(f, ("Revenues",)))[0] == 510.0


def test_schulden_inklusive_leasing():
    f = facts(LongTermDebtNoncurrent=[fact(None, "2025-12-31", 80.0)], LongTermDebtCurrent=[fact(None, "2025-12-31", 20.0)],
              OperatingLeaseLiability=[fact(None, "2025-12-31", 15.0)], CommercialPaper=[fact(None, "2025-12-31", 5.0)])
    S = {k: V.stocks(f, t) for k, t in V.STOCK.items()}
    assert V._debt(S, None) == 120.0


def test_kennzahlen_aus_sec(monkeypatch):
    monkeypatch.setattr(V, "_today", lambda: V._d("2025-03-01"))
    y = ("2024-01-01", "2024-12-31")
    f = facts(Revenues=[fact(*y, 1000.0)], OperatingIncomeLoss=[fact(*y, 250.0)], NetIncomeLoss=[fact(*y, 200.0)],
              IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest=[fact(*y, 260.0)],
              IncomeTaxExpenseBenefit=[fact(*y, 52.0)], NetCashProvidedByUsedInOperatingActivities=[fact(*y, 300.0)],
              PaymentsToAcquirePropertyPlantAndEquipment=[fact(*y, 50.0)], ShareBasedCompensation=[fact(*y, 40.0)],
              DepreciationDepletionAndAmortization=[fact(*y, 60.0)], CashAndCashEquivalentsAtCarryingValue=[fact(None, "2024-12-31", 400.0)],
              LongTermDebt=[fact(None, "2024-12-31", 100.0)], StockholdersEquity=[fact(None, "2024-12-31", 900.0)])
    sec = V.sec_part(f)
    o = V.derive(sec, {"mc": 5000.0, "fpe": 20.0, "est": {"rev0": 1100.0, "rev1": 1210.0, "eps0": 2.0, "eps1": 2.42, "eps_prev": 2.0},
                       "trend": {"now": 2.42, "d90": 2.2}})
    assert o["om"] == 0.25
    assert o["fcf"] == 250 and o["fcf_sbc"] == 210 and o["p_fcf"] == 20.0
    assert o["netcash"] == 300 and o["ev_ebitda"] == round((5000 - 300) / 310, 2)
    assert o["rev_g1"] == 0.1 and o["eps_g1"] == 0.21 and o["eps_rev90"] == 0.1
    assert o["roic"] == round(250 * (1 - 0.2) / (100 + 900 - 400), 4)
    assert o["peg"] == round(20 / (((2.42 / 2.0) ** .5 - 1) * 100), 2)
    assert o["flags"] == ["berichte_veraltet"]          # Testdaten von 2024 → älter als 200 Tage


def test_fehlende_werte_bleiben_leer():
    o = V.derive(None, {"mc": 100.0})
    assert o["fcf"] is None and o["p_fcf"] is None and o.get("ev_ebitda") is None
    assert o["rev_g1"] is None and o["peg"] is None and o["om"] is None


def test_forward_kgv_nachbildung():
    # 4 Jahre Quartale mit je 1,00 € Gewinn → Gewinn der folgenden 12 Monate = 4 €; Kurs konstant 80 € → Forward-KGV 20
    q = []
    for y in range(2015, 2027):
        for m in (2, 5, 8, 11):
            q.append([f"{y}-{m:02d}-01", 1.0])
    pxm = {"m0": "2015-01", "c": [80.0] * (12 * 12)}
    h = V.fwd_pe_history(pxm, q, 4.0, 5)
    assert h and h["avg"] == 20.0 and len(h["ser"]) >= 59 and h["ser"][-1][1] == 20.0


def test_forward_kgv_ohne_genug_daten_leer():
    assert V.fwd_pe_history({"m0": "2025-01", "c": [10.0] * 12}, [["2025-02-01", 1.0]] * 3, 4.0, 5) is None


def test_plausibilitaet_markiert():
    o = {"om": 3.0, "src": "SEC", "fcf": 100, "rev_ttm": 1000}
    assert set(V.flags(o, {"y_fcf": 150, "y_rev": 1000})) == {"om_unplausibel", "fcf_sec_yahoo_abweichung"}


def test_luecke_mit_yahoo_gefuellt_und_markiert():
    y = ("2025-01-01", "2025-12-31")
    sec = V.sec_part(facts(Revenues=[fact(*y, 1000.0)], NetCashProvidedByUsedInOperatingActivities=[fact(*y, 300.0)]))
    ys = {"src": "Yahoo", "ttm_end": "2025-12-31", "ttm": {"oi": 200.0, "da": 50.0}, "bal": {}}
    o = V.derive(sec, {"mc": 1000.0, "stmt": ys})
    assert o["om"] == 0.2 and set(o["yahoo_fill"]) == {"oi", "da"} and o["src"] == "SEC"


def test_veraltete_sec_jahreszahlen_durch_yahoo_quartale_ersetzt():
    sec = V.sec_part(facts(Revenues=[fact("2024-01-01", "2024-12-31", 1000.0)]))
    ys = {"src": "Yahoo", "ttm_end": "2025-09-30", "ttm": {"rev": 1200.0, "oi": 240.0}, "bal": {}}
    o = V.derive(sec, {"mc": 1000.0, "stmt": ys})
    assert o["src"] == "Yahoo" and o["om"] == 0.2


def test_schlank_fuer_die_app():
    vc = {"generated": "2026-12-31", "med": {"sec:Technology": {"fpe": 20}},
          "by": {"AAA": {"fpe": 20.0, "om": None, "hist": {"y": ["2025"]}, "fpe_log": [["2026-12-31", 20.0]], "flags": ["x"], "yahoo_fill": []}}}
    s, d = V.slim(vc)
    assert s["by"]["AAA"] == {"fpe": 20.0, "fl": ["x"]} and d["AAA"]["hist"] == {"y": ["2025"]} and s["med"]


def test_berichtswaehrung_nicht_gemischt():
    # ausländische Firma meldet in JPY, einzelne Werte zusätzlich in USD – Kairo darf sie nicht mischen
    f = {"Revenues": {"units": {"JPY": [fact("2025-04-01", "2026-03-31", 1000.0), fact("2024-04-01", "2025-03-31", 900.0)], "USD": [fact("2025-04-01", "2026-03-31", 7.0)]}},
         "NetIncomeLoss": {"units": {"JPY": [fact("2025-04-01", "2026-03-31", 100.0)], "USD": [fact("2025-04-01", "2026-03-31", 0.7)]}},
         "StockholdersEquity": {"units": {"JPY": [fact(None, "2026-03-31", 1000.0)]}}}
    sec = V.sec_part(f)
    assert sec["fcur"] == "JPY" and sec["ttm"]["rev"] == 1000.0 and sec["ttm"]["ni"] == 100.0


def test_wenige_analysten_markiert():
    assert "wenige_analysten" in V.flags({"n_an": 1}, {})


def test_spanne_der_schaetzungen():
    o = V.derive(None, {"mc": 1.0, "est": {"eps0": 2.0, "eps1": 2.2, "eps1_lo": 2.0, "eps1_hi": 2.6, "rev0": 100.0, "rev1": 110.0, "rev1_lo": 104.0, "rev1_hi": 118.0}})
    assert (o["eps_g1_lo"], o["eps_g1_hi"], o["rev_g1_lo"], o["rev_g1_hi"]) == (0.0, 0.3, 0.04, 0.18)


def test_bereinigter_gewinn_je_geschaeftsjahr():
    # Geschäftsjahr endet 31.12.; gemeldet wird je ~5 Wochen nach Quartalsende
    q = [["2024-02-05", 0.9], ["2024-05-05", 1.0], ["2024-08-05", 1.0], ["2024-11-05", 1.0], ["2025-02-05", 1.0],
         ["2025-05-05", 1.5], ["2025-08-05", 1.5], ["2025-11-05", 1.5], ["2026-02-05", 1.5]]
    assert V.fy_adj_eps(q, ["2024-12-31", "2025-12-31", "2026-12-31"]) == [4.0, 6.0, None]


def test_fuenf_jahres_vergleich_und_jahrestabelle():
    ends = [f"{y}-12-31" for y in range(2020, 2026)]
    H = {"y": ends, "rev": [100.0] * 6, "oi": [20.0] * 6, "ocf": [30.0] * 6, "capex": [10.0] * 6, "cash": [50.0] * 6, "debt": [10.0] * 6,
         "sh": [10.0] * 6, "gp": [60.0] * 6, "ni": [15.0] * 6}
    q = []
    for y in range(2019, 2027):
        for m in (2, 5, 8, 11):
            q.append([f"{y}-{m:02d}-05", 1.0])
    pxm = {"m0": "2019-01", "c": [80.0] * 96}
    out = {"hist": V.hist_metrics(H), "om": 0.25, "fcf": 30, "netcash": 40, "p_fcf": 20.0, "peg": None}
    r = V.five_year(out, {"hist": H}, {"q": q, "pxm": pxm, "px": 80.0, "mc": 800.0, "est": {"rev0": 110.0, "rev1": 120.0, "eps0": 4.4, "eps1": 4.8, "n0": 5, "n": 4}}, 1.0)
    assert r["om5"] == 0.2 and r["om_vs5"] == 0.25          # 25 % heute gegen Ø 20 %
    assert r["fcf5"] == 20 and r["fcf_vs5"] == 0.5 and r["nc5"] == 40 and r["nc_vs5"] == 0.0
    assert r["cc5"] == round(20 / 15, 4)                     # freier Cashflow 20 ÷ Nettogewinn 15 je Jahr
    assert r["pe"] == 20.0 and r["pe5"] == 20.0 and r["pe_vs5"] == 0.0
    assert r["pfcf5"] == 40.0 and r["pfcf_vs5"] == -0.5     # Börsenwert 800 ÷ freier Cashflow 20 je Jahr
    fy = r["fy"]
    assert fy["y"] == ["2021", "2022", "2023", "2024", "2025"] and fy["eps"] == [4.0] * 5 and fy["pe"] == [20.0] * 5
    assert [e["y"] for e in fy["e"]] == ["2026", "2027"] and fy["e"][0]["pe"] == round(80 / 4.4, 2)


def test_vorzeichenwechsel_ohne_prozent():
    assert V._vs(-5, 10) is None and V._vs(5, -10) is None and V._vs(12, 10) == 0.2


def test_cash_conversion():
    y = ("2025-01-01", "2025-12-31")
    sec = V.sec_part(facts(Revenues=[fact(*y, 1000.0)], NetIncomeLoss=[fact(*y, 100.0)], NetCashProvidedByUsedInOperatingActivities=[fact(*y, 130.0)],
                           PaymentsToAcquirePropertyPlantAndEquipment=[fact(*y, 50.0)]))
    o = V.derive(sec, {"mc": 1000.0})
    assert o["cconv"] == 0.8 and o["ni_ttm"] == 100


def test_finanzierungsleasing_zaehlt_zu_den_schulden():
    f = facts(LongTermDebtNoncurrent=[fact(None, "2026-09-30", 40.0)], OperatingLeaseLiability=[fact(None, "2026-09-30", 20.0)],
              FinanceLeaseLiabilityNoncurrent=[fact(None, "2026-09-30", 65.0)], FinanceLeaseLiabilityCurrent=[fact(None, "2026-09-30", 5.0)])
    S = {k: V.stocks(f, t) for k, t in V.STOCK.items()}
    assert V._debt(S, None) == 130.0


def test_leasing_nicht_doppelt_wenn_schon_in_den_schulden():
    f = facts(LongTermDebtAndCapitalLeaseObligations=[fact(None, "2026-09-30", 100.0)], FinanceLeaseLiabilityNoncurrent=[fact(None, "2026-09-30", 30.0)])
    S = {k: V.stocks(f, t) for k, t in V.STOCK.items()}
    assert V._debt(S, None) == 100.0


def test_gewinn_naechste_12_monate_ohne_gemeldete_quartale():
    from datetime import datetime
    lfy = datetime(2026, 6, 30).timestamp()
    q = [["2026-07-28", 3.5], ["2026-10-28", 4.0]]            # Q4 des Vorjahres (zählt nicht) und Q1 des laufenden Jahres
    e = V.ntm_eps({"eps0": 20.0, "eps1": 24.0, "lfy": lfy}, q, datetime(2027, 1, 1).timestamp())
    assert e == (20.0 - 4.0) + 24.0 / 4                      # 3 offene Quartale + 1 Quartal des nächsten Jahres
    assert V.ntm_eps({"eps0": 20.0, "eps1": 24.0}, q) is None


def test_langfristige_wertpapiere_zaehlen_zum_cash():
    y = ("2025-09-01", "2026-08-31")
    f = facts(Revenues=[fact(*y, 1000.0)], CashAndCashEquivalentsAtCarryingValue=[fact(None, "2026-08-31", 60.0)],
              ShortTermInvestments=[fact(None, "2026-08-31", 10.0)], MarketableSecuritiesNoncurrent=[fact(None, "2026-08-31", 50.0)],
              LongTermDebtNoncurrent=[fact(None, "2026-08-31", 5.0)])
    sec = V.sec_part(f)
    assert sec["bal"]["sti"] == 60.0 and V.derive(sec, {"mc": 1000.0})["netcash"] == 115


def test_stale_tag_ignored():
    """Ein aufgegebener Tag mit altem Wert darf nicht in die letzten 12 Monate rutschen (AMD-Abschreibungen)."""
    def row(s, e, v, fy="2026-11-01"):
        return {"start": s, "end": e, "val": v, "filed": fy, "form": "10-Q"}
    facts = {
        "Revenues": {"units": {"USD": [row("2025-01-01", "2025-12-31", 100, "2026-02-01"), row("2026-01-01", "2026-09-30", 90), row("2025-01-01", "2025-09-30", 70)]}},
        "NetIncomeLoss": {"units": {"USD": [row("2025-01-01", "2025-12-31", 10, "2026-02-01"), row("2026-01-01", "2026-09-30", 9), row("2025-01-01", "2025-09-30", 7)]}},
        "DepreciationDepletionAndAmortization": {"units": {"USD": [row("2019-01-01", "2019-12-31", 1, "2020-02-01")]}},
        "OtherDepreciationAndAmortization": {"units": {"USD": [row("2025-01-01", "2025-12-31", 4, "2026-02-01"), row("2026-01-01", "2026-09-30", 3), row("2025-01-01", "2025-09-30", 3)]}},
        "AmortizationOfIntangibleAssets": {"units": {"USD": [row("2025-01-01", "2025-12-31", 2, "2026-02-01"), row("2026-01-01", "2026-09-30", 2), row("2025-01-01", "2025-09-30", 2)]}},
    }
    T = V.sec_part(facts)["ttm"]
    assert T["rev"] == 120 and T["da"] == 6


def test_q_complete():
    q = [["2026-07-29", 6.18], ["2026-10-21", 3.83]]
    assert V.q_complete(q, "2026-09-30")
    assert not V.q_complete(q[:1], "2026-09-30")
    assert V.q_complete(q, None)


def _sec(rev=100e9, ni=20e9, ocf=30e9, oi=25e9, da=5e9, cash=10e9, sti=5e9, lti=None, debt=8e9):
    return {"fcur": "USD", "ttm": {"rev": rev, "ni": ni, "ocf": ocf, "oi": oi, "da": da},
            "bal": {"cash": cash, "sti": sti, "lti": lti, "debt": debt}}


def test_xcheck_agree_no_stmt_needed():
    yh = {"fcur": "USD", "yi": {"rev": 101e9, "ni": 20.5e9, "ocf": 29e9, "ebitda": 31e9, "cash": 15e9, "debt": 8.5e9}}
    called = []
    assert V.xcheck(_sec(), yh, 500e9, lambda: called.append(1)) == {}
    assert not called                       # dritte Quelle nur bei Abweichung


def test_xcheck_ours_wrong_when_others_agree():
    # eigener operativer Cashflow ohne Investitionen o. Ä. falsch: Yahoo-Kennzahl und Yahoo-Berichte sagen 20
    yh = {"fcur": "USD", "yi": {"rev": 100e9, "ocf": 20e9}}
    xc = V.xcheck(_sec(), yh, 500e9, lambda: {"ttm": {"ocf": 20.5e9}, "bal": {}})
    assert xc["ocf"][3] == "falsch"
    o = {"fcf": 25e9, "p_fcf": 20.0, "rev_ttm": 100e9}
    V.apply_xcheck(o, xc)
    assert o["fcf"] is None and o["p_fcf"] is None and o["rev_ttm"] == 100e9 and "fcf" in o["xc_drop"]


def test_xcheck_stmt_confirms_ours():
    yh = {"fcur": "USD", "yi": {"ocf": 20e9}}      # Yahoo-Kennzahl veraltet, Berichte bestätigen uns
    assert V.xcheck(_sec(), yh, 500e9, lambda: {"ttm": {"ocf": 30.2e9}, "bal": {}}) == {}


def test_xcheck_unsure_when_nothing_agrees():
    yh = {"fcur": "USD", "yi": {"rev": 60e9}}
    xc = V.xcheck(_sec(), yh, 500e9, lambda: {"ttm": {"rev": 80e9}, "bal": {}})
    assert xc["rev"][3] == "unsicher"


def test_xcheck_netcash_small_diff_and_lti():
    # Differenz unter 3 % vom Börsenwert zählt nicht (z. B. Leasing bei Yahoo in den Schulden)
    yh = {"fcur": "USD", "yi": {"cash": 15e9, "debt": 20e9}}
    assert V.xcheck(_sec(), yh, 1000e9, lambda: {}) == {}
    # langfristige Wertpapiere: Yahoo zählt sie nicht – ohne sie stimmt es → ok (Apple)
    yh = {"fcur": "USD", "yi": {"cash": 15e9, "debt": 8e9}}
    assert V.xcheck(_sec(lti=80e9, sti=85e9), yh, 100e9, lambda: {}) == {}


def test_da_check():
    assert V.da_check({"ttm": {"rev": 45e9, "capex": 2e9, "da": .26e9, "oi": 8e9}})["ebitda"][3] == "unsicher"   # AMD-Fall
    assert V.da_check({"ttm": {"rev": 45e9, "capex": 2e9, "da": 3e9, "oi": 8e9}}) == {}


def test_sec_uralt_wird_verworfen(monkeypatch):
    monkeypatch.setattr(V, "_today", lambda: V._d("2027-01-01"))
    y = ("2010-01-01", "2010-12-31")
    assert V.sec_part(facts(Revenues=[fact(*y, 1000.0)], NetIncomeLoss=[fact(*y, 200.0)])) is None


def test_da_check_hohe_investitionen_ok():
    # Google: Investitionen riesig, Abschreibungen aber > 1 % vom Umsatz → kein Alarm
    assert V.da_check({"ttm": {"rev": 470e9, "capex": 150e9, "da": 25e9, "oi": 160e9}}) == {}


def test_ifrs_abbildung(monkeypatch):
    monkeypatch.setattr(V, "_today", lambda: V._d("2026-10-01"))
    def r(s, e, v, form="20-F"):
        return {"start": s, "end": e, "val": v, "filed": e, "form": form}
    ifr = {"Revenue": {"units": {"EUR": [r("2025-01-01", "2025-12-31", 100.0), r("2025-01-01", "2025-06-30", 48.0, "6-K"), r("2026-01-01", "2026-06-30", 52.0, "6-K")]}},
           "ProfitLossAttributableToOwnersOfParent": {"units": {"EUR": [r("2025-01-01", "2025-12-31", 10.0)]}},
           "Borrowings": {"units": {"EUR": [{"end": "2026-06-30", "val": 30.0, "filed": "2026-07-30", "form": "6-K"}]}},
           "ShorttermBorrowings": {"units": {"EUR": [{"end": "2026-06-30", "val": 5.0, "filed": "2026-07-30", "form": "6-K"}]}},
           "CashAndCashEquivalents": {"units": {"EUR": [{"end": "2026-06-30", "val": 8.0, "filed": "2026-07-30", "form": "6-K"}]}}}
    f = V.sec_facts({"ifrs-full": ifr, "us-gaap": {}})
    assert "ShortTermBorrowings" not in f          # steckt schon in Borrowings
    s = V.sec_part(f)
    assert s["fcur"] == "EUR" and s["ttm"]["rev"] == 104.0 and s["bal"]["debt"] == 30.0 and s["bal"]["cash"] == 8.0


def test_yahoo_stmt_jahresbericht_wenn_keine_quartale():
    """Halbjahres-Melder (Nestlé, LVMH, Tencent): keine 4 Quartale → letztes Geschäftsjahr zählt, als Jahresbericht markiert."""
    import pandas as pd
    from backend import valuecheck as V
    cols = [pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31")]
    ai = pd.DataFrame({cols[0]: [100.0, 20.0, 15.0], cols[1]: [90.0, 18.0, 14.0]}, index=["TotalRevenue", "OperatingIncome", "NetIncome"])
    ac = pd.DataFrame({cols[0]: [25.0, -5.0], cols[1]: [22.0, -4.0]}, index=["OperatingCashFlow", "CapitalExpenditure"])
    ab = pd.DataFrame({cols[0]: [30.0, 10.0], cols[1]: [28.0, 12.0]}, index=["CashAndCashEquivalents", "TotalDebt"])
    qb = pd.DataFrame({pd.Timestamp("2026-06-30"): [33.0, 9.0]}, index=["CashAndCashEquivalents", "TotalDebt"])
    semi = pd.DataFrame({pd.Timestamp("2026-06-30"): [55.0], pd.Timestamp("2025-06-30"): [50.0]}, index=["TotalRevenue"])

    class TK:
        def get_income_stmt(self, freq="yearly"):
            return semi if freq == "quarterly" else ai

        def get_cashflow(self, freq="yearly"):
            return pd.DataFrame() if freq == "quarterly" else ac

        def get_balance_sheet(self, freq="yearly"):
            return qb if freq == "quarterly" else ab

    st = V.yahoo_stmt(TK())
    assert st["annual"] is True and st["ttm_end"] == "2025-12-31"
    assert st["ttm"]["rev"] == 100.0 and st["ttm"]["ni"] == 15.0 and st["ttm"]["ocf"] == 25.0 and st["ttm"]["capex"] == 5.0
    assert st["bal"]["cash"] == 33.0 and st["bal"]["debt"] == 9.0      # Bilanz vom neuesten Halbjahr
    assert st["hist"]["rev"] == [90.0, 100.0]


def test_yahoo_jahre_nach_datum_statt_position():
    """Cashflow-Tabelle mit mehr Jahren als die Gewinntabelle (Toyota): Werte nach Datum zuordnen, kein Absturz."""
    import pandas as pd
    from backend import valuecheck as V
    r = pd.Series({pd.Timestamp("2026-03-31"): 5.0, pd.Timestamp("2025-03-31"): 4.0, pd.Timestamp("2024-03-31"): 3.0, pd.Timestamp("2022-03-31"): 1.0})
    assert V._yalign(r, ["2024-03-31", "2025-03-31", "2026-03-31"], -1) == [-3.0, -4.0, -5.0]
    assert V._yalign(None, ["2025-03-31"]) == [None]
    m = V.hist_metrics({"y": ["2024", "2025", "2026"], "rev": [10.0, 11.0, 12.0], "ocf": [2.0, 3.0], "capex": [1.0]})
    assert isinstance(m, dict)


def test_roic_ohne_nettokapital_kein_unsinn():
    """Kaum investiertes Kapital (Bargeld ≈ Schulden + Eigenkapital): Rendite wird ohne Bargeld-Abzug gerechnet."""
    from backend import valuecheck as V
    r = V.roic(oi=2.0, tax=0.0, pretax=2.0, debt=5.0, eq=1.0, cash=5.7, sti=0.0)
    assert r is not None and r < 1


def test_xcheck_netcash_mehrheit_ersetzt():
    """GM/Ford: Schulden der Finanztochter fehlen in den SEC-Standardfeldern; Yahoo-Kennzahl und Yahoo-Bilanz stimmen überein →
    Yahoo-Wert übernehmen, Kennzahlen neu rechnen, kennzeichnen (nicht verwerfen)."""
    xc = {"netcash": [26e9, -100e9, -101e9, "falsch"]}
    o = {"netcash": 26e9, "nc_mc": .26, "ev_ebitda": 7.4, "ebitda": 25e9, "nc_vs5": .1, "roic": .2, "netdebt_ebitda": None}
    V.apply_xcheck(o, xc)
    assert o["netcash"] == -100e9 and abs(o["nc_mc"] + 1.0) < 1e-3
    assert o["xc"]["netcash"][3] == "ersetzt" and o["netdebt_ebitda"] == 4.0
    assert o["ev_ebitda"] > 7.4 and o["nc_vs5"] is None and o["roic"] is None     # Historie und ROIC bleiben ausgeblendet
    assert "netcash" not in o["xc_drop"]


def test_fix_units_waehrung_kaspi():
    """Schätzungen und Quartale in Tenge, Kurs in Dollar (Kaspi 2.1.2027: Forward-KGV 0,01)."""
    from backend.valuecheck import fix_units
    fx = 0.0019
    yh = {"px": 88.0, "fx": fx, "est": {"eps0": 5626.7, "eps1": 6341.4, "eps_prev": 5592.0},
          "q": [["2026-01-20", 1400.0], ["2026-04-20", 1350.0], ["2026-07-20", 1420.0], ["2026-10-20", 1480.0]]}
    fix_units(yh, 0.01, 0.02)
    assert 6 < yh["fpe"] < 9
    assert abs(yh["est"]["eps1"] - 6341.4 * fx) < 1e-6
    assert abs(sum(a for _, a in yh["q"]) - 5650 * fx) < 1e-6


def test_fix_units_split_tokyo_electron():
    """Schätzungen noch je alter Aktie, Kurs und Quartale je neuer (Tokyo Electron 2.1.2027: Forward-KGV 6,4 statt ~26)."""
    import datetime as dt
    from backend.valuecheck import fix_units
    lfy = dt.datetime(2026, 3, 31).timestamp()
    q = [["2025-07-30", 33.0], ["2025-10-30", 35.0], ["2026-01-30", 37.0], ["2026-04-30", 38.5],
         ["2026-07-30", 40.0], ["2026-10-30", 42.0]]
    t4 = sum(a for _, a in q[-4:])
    px = 45.66 * t4
    yh = {"px": px, "est": {"eps0": 908.1, "eps1": 1280.2, "eps_prev": 588.9, "lfy": lfy}, "q": q}
    fix_units(yh, 6.36, 45.66)
    assert yh.get("est_split") and 0.2 < yh["est_split"] < 0.3
    assert 20 < yh["fpe"] < 32


def test_fix_units_laesst_stimmige_werte():
    """Bereinigt vs. GAAP (Cadence) oder normale Aktie: nichts ändern."""
    import datetime as dt
    from backend.valuecheck import fix_units
    lfy = dt.datetime(2025, 12, 31).timestamp()
    q = [["2025-04-28", 1.57], ["2025-07-28", 1.65], ["2025-10-27", 1.93], ["2026-02-17", 1.99]]
    yh = {"px": 270.0, "est": {"eps0": 8.1, "eps1": 9.4, "eps_prev": 7.14, "lfy": lfy}, "q": q}
    fix_units(yh, 28.5, 38.9)
    assert "est_split" not in yh and "fpe" not in yh and yh["est"]["eps1"] == 9.4


def test_fix_fx_asml_euro_gegen_dollar():
    """ASML 2.1.2027: Schätzungen und Quartale in Euro, Kurs in Dollar (Yahoo-KGV in Dollar)."""
    yh = {"px": 1354.29, "fx": 1.056, "est": {"eps0": 41.458, "eps1": 57.027, "eps_prev": 24.71},
          "q": [["2026-01-28", 7.34], ["2026-04-15", 7.15], ["2026-07-15", 7.58], ["2026-10-15", 11.82]]}
    V.fix_fx(yh, 21.139, 33.324)
    assert abs(yh["est"]["eps1"] - 57.027 * 1.056) < 1e-6 and yh.get("q_fx") == 1.056
    assert 37 < 1354.29 / sum(a for _, a in yh["q"]) < 39


def test_fix_fx_laesst_sap_in_dollar():
    """SAP-ADR 2.1.2027: Yahoo liefert Schätzungen schon in Dollar – nichts umrechnen."""
    yh = {"px": 205.24, "fx": 1.056, "est": {"eps0": 7.972, "eps1": 9.43}, "q": [["2026-01-28", 1.93], ["2026-04-22", 2.01], ["2026-07-22", 1.81], ["2026-10-21", 2.12]]}
    V.fix_fx(yh, 21.662, 25.559)
    assert "est_fx" not in yh and "q_fx" not in yh and yh["est"]["eps1"] == 9.43


def test_fix_fx_quartale_ueber_vorjahresgewinn():
    """Constellation Software 2.1.2027: Kurs in CAD, Schätzungen und Quartale in USD; Yahoos KGV (GAAP) passt nicht zu den
    bereinigten Quartalen – die Quartale müssen trotzdem mit umgerechnet werden."""
    import datetime as dt
    lfy = dt.datetime(2025, 12, 31).timestamp()
    q = [["2025-04-30", 19.0], ["2025-07-30", 20.5], ["2025-10-30", 21.5], ["2026-02-27", 22.8], ["2026-04-30", 24.0]]
    yh = {"px": 2764.0, "fx": 1.39, "est": {"eps0": 121.7, "eps1": 142.5, "eps_prev": 83.8, "lfy": lfy}, "q": q}
    V.fix_fx(yh, 2764.0 / 142.5 / 1.39, 42.85)
    assert yh.get("est_fx") == 1.39 and yh.get("q_fx") == 1.39
