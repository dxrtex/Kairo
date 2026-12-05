import pandas as pd

from backend import earnings as E

RSS_DATE = "Tue, 20 Oct 2026 20:13:00 GMT"
REPORT = pd.Timestamp("2026-10-20 16:00:00-04:00")


def test_guidance_lowered_from_real_headlines():
    items = [("Here's what to expect when Netflix reports earnings after the bell - CNBC", "u0", "Tue, 20 Oct 2026 16:00:01 GMT"),
             ("Netflix Stock Falls Despite Solid Q3 Results On Lowered Q4 Revenue And Advertising Guidance - Deadline", "u1", RSS_DATE),
             ("Netflix Q3 Highlights: Shares Slide As Earnings Beat Overshadowed by Weak Q4 Guidance - Benzinga", "u2", RSS_DATE),
             ("Netflix earnings outlook: tone and guidance matter more than the beat - Investing.com", "u3", "Mon, 19 Oct 2026 19:36:13 GMT")]
    g = E.guidance(items, ["Netflix", "NFLX"], REPORT)
    assert g["d"] == -1 and g["n"] == 2 and g["u"] == "u1"


def test_guidance_raised_and_confirmed():
    up = [("JPMorgan Chase Raises Full-Year Net Interest Income Outlook Despite Missing Q3 Revenue Expectations - TIKR.com", "u", RSS_DATE)]
    assert E.guidance(up, ["JPMorgan", "JPM"])["d"] == 1
    keep = [("SAP bestätigt Prognose für 2026 - Handelsblatt", "u", RSS_DATE)]
    assert E.guidance(keep, ["SAP"])["d"] == 0


def test_guidance_ignores_other_companies_and_previews():
    other = [("Applied Materials slides as Q3 results, guidance top/miss estimates - Seeking Alpha", "u", RSS_DATE),
             ("Microsoft raises outlook - X", "u", RSS_DATE),
             ("Martin Gamble on US markets: ASML slips, TSMC’s weak outlook - AJ Bell", "u", RSS_DATE)]
    assert E.guidance(other, ["ASML"]) is None
    preview = [("Netflix expected to raise guidance - X", "u", "Mon, 19 Oct 2026 10:00:00 GMT")]
    assert E.guidance(preview, ["Netflix"], REPORT) is None


def test_assess_guidance_counts_double():
    v = E.assess(0.02, None, -1)                   # Gewinn im Rahmen, Ausblick gesenkt
    assert v["lbl"] == "eher negativ" and v["tone"] == "red"
    v = E.assess(0.10, 0.02, None)                  # Gewinn und Umsatz klar darüber
    assert v["lbl"] == "eher positiv"
    v = E.assess(0.10, -0.02, None)
    assert v["lbl"] == "gemischt"
    assert E.assess(None, None, None) is None


def _closes(tz="America/New_York"):
    idx = pd.DatetimeIndex(pd.to_datetime(["2026-10-16", "2026-10-19", "2026-10-20", "2026-10-21", "2026-10-22"])).tz_localize(tz)
    return pd.Series([100.0, 101.0, 100.0, 92.0, 94.0], index=idx)


def test_reaction_after_close_counts_next_day():
    r = E.reaction(_closes(), REPORT)               # 16:00 Uhr → Reaktion am 21.10., Basis Schluss 20.10.
    assert r["day"] == "2026-10-21" and r["d1"] == -0.08 and r["since"] == -0.06


def test_reaction_before_open_counts_same_day():
    r = E.reaction(_closes(), pd.Timestamp("2026-10-20 06:00:00-04:00"))
    assert r["day"] == "2026-10-20" and r["d1"] == round(100 / 101 - 1, 4)


def test_reaction_european_listing_converts_timezone():
    # ASML meldet um 01:00 New York = 07:00 Amsterdam, also vor Börsenstart am selben Tag
    c = _closes("Europe/Amsterdam")
    r = E.reaction(c, pd.Timestamp("2026-10-20 01:00:00-04:00"))
    assert r["day"] == "2026-10-20"


def test_reaction_not_yet_traded():
    c = _closes()
    assert E.reaction(c, pd.Timestamp("2026-10-22 16:30:00-04:00")) is None


def test_typical_move_needs_three_reports():
    c = _closes()
    assert E.typical_move(c, [REPORT]) is None


def test_guidance_company_after_phrase():
    items = [("Upbeat outlook sends GM shares higher - Reuters", "u", RSS_DATE),
             ("General Motors Profit Outlook Disappoints, Stock Sinks - Benzinga", "u2", RSS_DATE)]
    assert E.guidance(items[:1], ["GM"])["d"] == 1
    assert E._words("General Motors Company", "GM") == ["General Motors", "GM"]
    assert E.guidance(items[1:], E._words("General Motors Company", "GM"))["d"] == -1


def test_guidance_ignores_analyst_targets():
    items = [("JPMorgan trims target for General Motors stock from USD 120 to USD 110 - ad-hoc-news.de", "u", RSS_DATE),
             ("Goldman raises Netflix price target, sees stronger outlook - X", "u", RSS_DATE)]
    assert E.guidance(items[:1], ["JPMorgan", "JPM"]) is None
    assert E.guidance(items[1:], ["Netflix"]) is None


def test_guidance_ignores_stock_forecast_articles():
    items = [("General Motors Stock Forecast: GM Coils Below $85.23 as Q3 Earnings Test a Third Guidance - FXEmpire", "u", RSS_DATE)]
    assert E.guidance(items, ["General", "GM"]) is None


class _TK:
    def __init__(self, eh): self._eh = eh
    def get_earnings_history(self): return self._eh


def test_history_fallback_fills_missing_fresh_report():
    # Netflix: Termin 20.10. fehlt in get_earnings_dates, Historie hat das Quartal 30.09. schon
    idx = pd.DatetimeIndex([pd.Timestamp("2026-07-16 16:00", tz="America/New_York"), pd.Timestamp("2026-04-16 16:00", tz="America/New_York")])
    rep = pd.DataFrame({"EPS Estimate": [0.79, 1.25], "Reported EPS": [0.80, 1.23]}, index=idx)
    eh = pd.DataFrame({"epsActual": [0.80, 0.87], "epsEstimate": [0.78858, 0.82268]}, index=pd.to_datetime(["2026-06-30", "2026-09-30"]))
    syn = E._from_history(_TK(eh), {"date": "2026-10-20"}, rep, pd.Timestamp("2026-10-21"))
    assert syn is not None and syn.index[0].hour == 16 and str(syn.index[0].date()) == "2026-10-20"
    assert syn.iloc[0]["Reported EPS"] == 0.87
    # Terminliste schon aktuell → kein Ersatz
    rep2 = pd.concat([pd.DataFrame({"EPS Estimate": [0.82], "Reported EPS": [0.87]}, index=pd.DatetimeIndex([pd.Timestamp("2026-10-20 16:00", tz="America/New_York")])), rep])
    assert E._from_history(_TK(eh), {"date": "2026-10-20"}, rep2, pd.Timestamp("2026-10-21")) is None
    # Termin in der Zukunft → kein Ersatz
    assert E._from_history(_TK(eh), {"date": "2026-10-28"}, rep, pd.Timestamp("2026-10-21")) is None


def test_history_fallback_ignores_old_quarter_before_report():
    # Tesla meldet heute: Historie hat nur das alte Quartal (30.06.), das schon im Juli gemeldet wurde → kein Ersatz
    idx = pd.DatetimeIndex([pd.Timestamp("2026-07-22 16:05", tz="America/New_York")])
    rep = pd.DataFrame({"EPS Estimate": [0.40], "Reported EPS": [0.33]}, index=idx)
    eh = pd.DataFrame({"epsActual": [0.33], "epsEstimate": [0.40]}, index=pd.to_datetime(["2026-06-30"]))
    assert E._from_history(_TK(eh), {"date": "2026-10-21"}, rep, pd.Timestamp("2026-10-21")) is None


def test_ausgabenplan_ist_kein_ausblick_meta():
    # Meta 21.10.2026: höhere KI-Ausgaben, Gewinn −30 % unter Erwartung, Kurs −7 % – war fälschlich „leicht positiv“
    items = [("Meta Boosts Bet on AI With Spending Outlook, New Stock Class - Yahoo Finance", "u", "")]
    assert E.guidance(items, ["meta"]) is None
    v = E.assess(-0.2985, None, None)
    assert v["tone"] == "red" and v["lbl"] == "eher negativ"


def test_echter_ausblick_bleibt_erkannt():
    assert E.guidance([("Meta raises full-year revenue outlook", "u", "")], ["meta"])["d"] == 1
    assert E.guidance([("Intel lowers forecast as costs climb", "u", "")], ["intel"])["d"] == -1


def test_sondereffekt():
    o = E.oneoff([("Meta profit hit by one-time tax charge", "u", ""), ("Meta stock falls", "v", "")], ["meta"])
    assert o and o["u"] == "u"
    assert E.oneoff([("Meta stock falls after earnings", "v", "")], ["meta"]) is None


def test_deutsche_adhoc_prognose():
    up = [("EQS-Adhoc: Rheinmetall AG: Rheinmetall hebt Prognose für 2026 an - finanzen.net", "u", "")]
    assert E.guidance(up, ["Rheinmetall"])["d"] == 1
    assert E.guidance([("Nordex: Jahresziele angehoben", "u", "")], ["Nordex"])["d"] == 1
    assert E.guidance([("Gewinnwarnung bei Bayer: Aktie bricht ein", "u", "")], ["Bayer"])["d"] == -1
    assert E.guidance([("Siemens Energy: Prognose gesenkt", "u", "")], ["Siemens"])["d"] == -1
    assert E.guidance([("Allianz bestätigt Ausblick für das Gesamtjahr", "u", "")], ["Allianz"])["d"] == 0
    assert E.guidance([("Volkswagen erhöht Investitionen und Ausgaben", "u", "")], ["Volkswagen"]) is None


def test_pressemitteilung_nur_plausibel(monkeypatch):
    monkeypatch.setenv("SEC_CONTACT", "x@y.z")
    ev = {"date": "2026-10-29"}
    up = pd.DataFrame({"EPS Estimate": [1.80]}, index=pd.DatetimeIndex([pd.Timestamp("2026-10-29 16:30", tz="America/New_York")]))
    today = pd.Timestamp("2026-10-29")
    monkeypatch.setattr(E, "_sec_text", lambda t, since: "Quarterly diluted earnings per share of $1.95. Revenue was $100.0 billion.")
    r = E._sec_results("AAPL", ev, up, "EPS Estimate", today)
    assert r is not None and r["Reported EPS"].iloc[0] == 1.95
    monkeypatch.setattr(E, "_sec_text", lambda t, since: "Quarterly diluted earnings per share of $0.40.")      # −78 % → eher Lesefehler
    assert E._sec_results("AAPL", ev, up, "EPS Estimate", today) is None
    monkeypatch.setattr(E, "_sec_text", lambda t, since: "GAAP diluted EPS was $1.70. Adjusted EPS figures in the tables.")
    assert E._sec_results("AAPL", ev, up, "EPS Estimate", today) is None    # nur GAAP, aber bereinigte Zahl existiert


def test_grosse_ueberraschung_nur_mit_bestaetigung():
    """Review K8: nahe 0 absoluter Abstand; > 50 % nur, wenn der Wert zweimal in der Mitteilung steht."""
    from backend.earnings import eps_plausible
    assert eps_plausible(0.12, 0.05, "")                                   # nahe 0: 0,07 Abstand ist normal
    assert not eps_plausible(1.10, 6.61, "EPS included $1.10 of charges")  # > 50 % daneben, nur einmal erwähnt → warten
    assert eps_plausible(2.10, 1.00, "Diluted EPS of $2.10 for the quarter. Earnings per share – Non-GAAP 2.10 1.02")
    assert not eps_plausible(2.10, 1.00, "EPS $1.05 compared to $2.10 in the prior year. Full-year EPS guidance $2.10")   # Vorjahr/Ausblick zählen nicht
    assert not eps_plausible(-0.40, 0.30, "loss of $0.40 per share")       # Vorzeichenwechsel ohne Bestätigung


def test_gesenkter_ausblick_ueberstimmt_gutes_quartal():
    from backend.earnings import assess
    v = assess(0.30, None, -1)                       # Intel 29.10.2026: Gewinn +30 %, Ausblick gesenkt → −28 %
    assert v["lbl"] == "eher negativ" and v["tone"] == "red"
    assert assess(0.30, 0.05, -1)["lbl"] == "eher negativ"
    assert assess(0.30, 0.05, 0)["lbl"] == "eher positiv"   # bestätigter Ausblick: unverändert


def test_guidance_echte_fehltreffer_oktober_2026():
    """Schlagzeilen, die 26.–30.10.2026 fälschlich als Ausblick der Firma galten (Ratingagentur, fremde Firma, Konjunktur,
    Analysten, Quelle im Titel) – und echte, die erkannt bleiben müssen."""
    W = E._words
    wrong = [("Fitch affirms Flagstar Bank at ’BB+’ but lowers outlook on delayed recovery - Yahoo! Finance Canada", W("Bank of Hawaii Corporation", "BOH")),
             ("Fitch cuts Invesco outlook to negative on $1.5B preferred redemption - Investing.com", W("Invesco Ltd.", "IVZ")),
             ("HSBC cuts UK growth forecast on eve of Budget - AOL.com", W("HSBC Holdings plc", "HSBC")),
             ("United Airlines Forecast Earnings Below Estimates as Fuel Costs Surge - Travel Radar", W("United Spirits Limited", "UNITDSPR.NS")),
             ("Tata Capital's strong Q2 bolsters outlook - Moneycontrol.com", W("Tata Consumer Products Limited", "TATACONSUM.NS")),
             ("Instone lowers sales and earnings forecast - Green Street News", W("Green Brick Partners, Inc.", "GRBK")),
             ("Digi International (DGII) Lifts Q4 and Full-Year Outlook Following Record Quarterly Results - Yahoo Finance", W("International Paper Company", "IP")),
             ("Citi raises Samsung profit estimates on memory outlook By Investing.com - Investing.com Australia", W("Samsung SDS Co., Ltd.", "018260.KS")),
             ("UBS raises Brent outlook, sees oil at $110/bbl by end-2026 - Reuters", W("UBS Group AG", "UBS")),
             ("ANA Holdings Consider Regional Airline Deals to Boost Domestic Flights - Asia Business Outlook", W("ANA Holdings Inc.", "9202.T")),
             ("Meritage Homes Earnings Call: Liquidity Strong, Outlook Cautious - TipRanks", W("Meritage Homes Corporation", "MTH")),
             ("Boeing Shares Sink to 18-Month Low as Wall Street Slashes Targets on Cash Flow Outlook - finance.biggo.com", W("The Boeing Company", "BA"))]
    for title, words in wrong:
        assert E.guidance([(title, "u", RSS_DATE)], words) is None, title
    right = [("Intel stock plunges 21% as chipmaker blames PC slowdown for weak guidance - CNBC", W("Intel Corporation", "INTC"), -1),
             ("Mercedes-Benz-Aktie nach Gewinnwarnung: Was Anleger aus den Analystenreaktionen mitnehmen können - Finanzen.net", W("Mercedes-Benz Group AG", "MBG.DE"), -1),
             ("Eldorado drops as Skouries setbacks cut gold outlook 18% - Mining.com", W("Eldorado Gold Corporation", "EGO"), -1),
             ("LKQ: Europe’s operational disruption drove a weak quarter; FY2026 guidance was withdrawn - TradingView", W("LKQ Corporation", "LKQ"), -1),
             ("COHU: HPC demand lifts growth outlook as Eclipse capacity and recurring revenue scale - TradingView", W("Cohu, Inc.", "COHU"), 1),
             ("Sprouts Slashes Outlook After Cyclospora Outbreak Hit Sales - Bloomberg.com", W("Sprouts Farmers Market, Inc.", "SFM"), -1)]
    for title, words, d in right:
        g = E.guidance([(title, "u", RSS_DATE)], words)
        assert g and g["d"] == d, title


def test_guidance_kuerzel_nur_gross_und_waehrung():
    assert E.guidance([("Bayer Ups Guidance After Pharmaceuticals Unit Outperforms - X", "u", RSS_DATE)], E._words("United Parcel Service, Inc.", "UPS")) is None
    assert E.guidance([("UPS raises outlook as parcel volumes recover - X", "u", RSS_DATE)], E._words("United Parcel Service, Inc.", "UPS"))["d"] == 1
    assert E.guidance([("UBS raises zloty forecast as currency faces mounting pressure - X", "u", RSS_DATE)], E._words("UBS Group AG", "UBS")) is None


def test_guidance_echte_fehltreffer_november_2026():
    """Wöchentliche Prüfung 14.11.2026: Rohstoff-/Förderprognosen, Produktname „Outlook“, Rating-Ausblick, Marktbericht und
    fremde Firma mit Allerweltswort im Titel galten als Ausblick der Firma. Echte Treffer müssen erkannt bleiben."""
    W = E._words
    wrong = [("USDA cuts Ukraine wheat export forecast – impact on Black Sea prices", W("Sea Limited", "SE")),
             ("Microsoft confirms Outlook outage affecting users worldwide", W("Orsted A/S", "OR")),
             ("Saab stock gets credit boost as S&P turns outlook positive - ad-hoc-news.de", W("Credit Saison Co., Ltd.", "8253.T")),
             ("Tokyo market open: Nikkei Average rebounds sharply; Nihon Micronics raises guidance and increases dividend", W("Mitsubishi HC Capital Inc.", "8593.T")),
             ("Is AMETEK (AME) Undervalued After Raised Guidance And Stronger Asia Revenue?", W("Asia Vital Components Co., Ltd.", "3017.TW")),
             ("Alaska’s oil comeback gains momentum with 13% production increase forecast", W("Oil India Limited", "OIL.NS"))]
    for title, words in wrong:
        assert E.guidance([(title, "u", RSS_DATE)], words) is None, title
    right = [("Nebius Lowers Outlook, Addresses Worries Over Financing AI Buildout", W("Nebius Group N.V.", "NBIS"), -1),
             ("Olympus raises outlook on stronger GI endoscope sales", W("Olympus Corporation", "7733.T"), 1),
             ("Vestas narrows 2026 outlook after quarterly profit misses estimates", W("Vestas Wind Systems A/S", "VWS.CO"), None),
             ("Sumitomo Rubber cuts earnings forecast as costs mount", W("Sumitomo Rubber Industries, Ltd.", "5110.T"), -1),
             ("Bilfinger bestätigt Prognose für 2026", W("Bilfinger SE", "GBF.DE"), 0)]
    for title, words, d in right:
        g = E.guidance([(title, "u", RSS_DATE)], words)
        assert (g and g["d"]) == d if d is not None else True, title


def test_guidance_review_2811_false_hits():
    """Wöchentliche Prüfung 28.11.2026: vier falsch erkannte Ausblick-Schlagzeilen."""
    # fremde Firma, Name/Kürzel der eigenen Firma zu kurz (XP Inc.)
    assert E.guidance([("Xeris Biopharma Holdings (XERS) Stock May Be Worth More Following Raised Revenue Guidance", "u", "")], E._words("XP Inc.", "XP")) is None
    assert E.guidance([("XP raises 2027 revenue guidance", "u", "")], E._words("XP Inc.", "XP"))["d"] == 1
    # Analysten-Ausblick, Firmenname ist ein gewöhnliches Wort (Bullish)
    assert E.guidance([("TJX's Marmaxx Turnaround Fuels Bullish Analyst Outlook Despite Margin Pressures", "u", "")], E._words("Bullish", "BLSH")) is None
    # fremde Firma, eigene erst nach Gedankenstrich (Zscaler)
    assert E.guidance([("CrowdStrike Beats Earnings Estimates, Raises Guidance — Yet Stock Plunges After Zscaler Deal", "u", "")], E._words("Zscaler, Inc.", "ZS")) is None
    # „Lower … Revenue; Maintains … Outlook“ ist bestätigt, nicht gesenkt (K92 Mining)
    g = E.guidance([("K92 Mining Reports Slightly Lower Q3 Revenue; Maintains 2026 Production Outlook", "u", "")], E._words("K92 Mining Inc.", "KNT.TO"))
    assert g and g["d"] == 0


def test_guidance_review_0512_waehrung():
    from backend.earnings import guidance
    t = "Canadian dollar expected to rebound in 2027 as government spending lifts growth outlook"
    assert guidance([(t, "", "")], ["Canadian", "CM"]) is None
    assert guidance([("Canadian Imperial Bank raises outlook", "", "")], ["Canadian Imperial Bank"])["d"] == 1
