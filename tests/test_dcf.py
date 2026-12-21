import pytest

import app as webapp
import prices
import sec
import valuation as v


def fact(start, end, val, filed, form="10-K", accn=None):
    row = {"end": end, "val": val, "filed": filed, "form": form, "accn": accn or f"a-{filed}"}
    if start:
        row["start"] = start
    return row


def facts(us_gaap=None, dei=None):
    return {
        "facts": {
            "us-gaap": {k: {"units": {u: rows}} for k, (u, rows) in (us_gaap or {}).items()},
            "dei": {k: {"units": {u: rows}} for k, (u, rows) in (dei or {}).items()},
        }
    }


def year(y, val, filed=None, **kw):
    return fact(f"{y - 1}-07-01", f"{y}-06-30", val, filed or f"{y}-07-30", **kw)


# --- SEC parsing --------------------------------------------------------------------------------


def test_annual_series_keeps_full_years_from_10k_and_latest_restatement():
    f = facts(
        {
            "Revenues": (
                "USD",
                [
                    year(2022, 100),
                    year(2022, 105, filed="2023-07-30"),  # restated in the next 10-K: wins
                    fact("2023-01-01", "2023-03-31", 30, "2023-04-30", form="10-Q"),  # a quarter: ignored
                    fact("2022-07-01", "2023-06-30", 120, "2023-05-01", form="10-Q"),  # full-year length, but a 10-Q
                    year(2023, 120),
                ],
            )
        }
    )
    assert sec.annual_series(f, "Revenues") == {"2022-06-30": 105.0, "2023-06-30": 120.0}


def test_build_merges_concepts_when_a_company_switches_tags():
    f = facts(
        {
            "SalesRevenueNet": ("USD", [year(2019, 90), year(2020, 95)]),
            "RevenueFromContractWithCustomerExcludingAssessedTax": (
                "USD",
                [year(2020, 96), year(2021, 100), year(2022, 110)],
            ),
            "OperatingIncomeLoss": ("USD", [year(2022, 30)]),
            "CashAndCashEquivalentsAtCarryingValue": ("USD", [fact(None, "2022-06-30", 12, "2022-07-30")]),
            "ShortTermInvestments": ("USD", [fact(None, "2022-06-30", 8, "2022-07-30")]),
            "LongTermDebt": ("USD", [fact(None, "2022-06-30", 40, "2022-07-30")]),
        },
        dei={
            "EntityCommonStockSharesOutstanding": (
                "shares",
                [
                    fact(None, "2022-07-20", 6, "2022-07-30", accn="k22"),  # two share classes on one cover page
                    fact(None, "2022-07-20", 4, "2022-07-30", accn="k22"),
                    fact(None, "2021-07-20", 99, "2021-07-30", accn="k21"),
                ],
            )
        },
    )
    out = sec.build({"cik": 1, "ticker": "TEST", "name": "Test Co"}, f)
    assert [(h["year"], h["revenue"]) for h in out["history"]] == [(2019, 90), (2020, 96), (2021, 100), (2022, 110)]
    assert out["history"][-1]["operating_income"] == 30
    assert out["balance"] == {"as_of": "2022-06-30", "cash": 20, "debt": 40, "shares": 10, "shares_as_of": "2022-07-20"}


def test_build_refuses_companies_without_revenue():
    with pytest.raises(sec.SecError, match="banks and insurers"):
        sec.build({"cik": 1, "ticker": "BANK", "name": "Bank"}, facts({"Revenues": ("USD", [year(2023, 1)])}))


def test_build_refuses_banks_and_estimates_missing_operating_income():
    bank = facts({"Revenues": ("USD", [year(y, 100) for y in (2021, 2022, 2023)])})
    with pytest.raises(sec.SecError, match="banks and"):
        sec.build({"cik": 1, "ticker": "BANK", "name": "Bank"}, bank)
    shoes = facts(
        {
            "Revenues": ("USD", [year(y, 100) for y in (2021, 2022, 2023)]),
            "PaymentsToAcquirePropertyPlantAndEquipment": ("USD", [year(2023, 5)]),
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": (
                "USD",
                [year(2023, 12)],
            ),
            "LongTermDebtAndCapitalLeaseObligations": ("USD", [fact(None, "2023-06-30", 30, "2023-07-30")]),
            "LongTermDebtAndCapitalLeaseObligationsCurrent": ("USD", [fact(None, "2023-06-30", 3, "2023-07-30")]),
        }
    )
    out = sec.build({"cik": 2, "ticker": "SHOE", "name": "Shoe Co"}, shoes)
    assert out["history"][-1]["operating_income"] == 12 and out["history"][-1]["operating_income_estimated"]
    assert out["balance"]["debt"] == 33


def test_lookup_handles_case_and_class_suffixes(monkeypatch):
    table = {
        "0": {"cik_str": 1067983, "ticker": "BRK-B", "title": "Berkshire"},
        "1": {"cik_str": 789019, "ticker": "MSFT", "title": "Microsoft"},
    }
    monkeypatch.setattr(sec, "fetch_json", lambda url: table)
    monkeypatch.setattr(sec, "_cache", sec._Cache(60))
    assert sec.lookup("msft")["cik"] == 789019
    assert sec.lookup("brk.b")["ticker"] == "BRK-B"
    with pytest.raises(sec.SecError, match="No US-listed company"):
        sec.lookup("ZZZZ")


# --- valuation ----------------------------------------------------------------------------------

HIST = [{"year": 2021 + i, "revenue": r} for i, r in enumerate([80, 90, 100])]
FLAT = v.Assumptions(
    method="cagr",
    years=3,
    growth=0.0,
    margin=0.2,
    tax_rate=0.0,
    da_pct=0.0,
    capex_pct=0.0,
    wacc=0.10,
    terminal_growth=0.0,
)


def test_dcf_by_hand():
    # Free cash flow of 20 a year forever at 10% is worth 200, whatever the forecast length.
    r = v.value(HIST, {"cash": 10, "debt": 30, "shares": 10}, FLAT)
    assert [round(f["fcf"], 6) for f in r["forecast"]] == [20, 20, 20]
    assert r["enterprise_value"] == pytest.approx(200)
    assert r["pv_fcf"] == pytest.approx(20 / 1.1 + 20 / 1.1**2 + 20 / 1.1**3)
    assert r["equity_value"] == pytest.approx(180)
    assert r["per_share"] == pytest.approx(18)


def test_free_cash_flow_components():
    a = v.Assumptions(
        method="cagr", years=3, growth=0.10, margin=0.30, tax_rate=0.25, da_pct=0.05, capex_pct=0.08, nwc_pct=0.10
    )
    f = v.value(HIST, {"shares": 1}, a)["forecast"][0]
    assert f["revenue"] == pytest.approx(110)
    assert f["fcf"] == pytest.approx(110 * 0.30 * 0.75 + 110 * 0.05 - 110 * 0.08 - 10 * 0.10)


def test_methods():
    a = v.Assumptions(years=4, growth=0.10, terminal_growth=0.02)
    fade = v.project_revenue(HIST, a, "fade")
    growth = [fade[0] / 100 - 1] + [fade[i] / fade[i - 1] - 1 for i in range(1, 4)]
    assert growth[0] == pytest.approx(0.10) and growth[-1] == pytest.approx(0.02)
    assert v.project_revenue(HIST, a, "cagr")[1] == pytest.approx(121)
    assert v.project_revenue(HIST, a, "linear")[:2] == pytest.approx([110, 120])  # +10 a year, from the last actual
    assert v.cagr(HIST) == pytest.approx((100 / 80) ** 0.5 - 1)


def test_sensitivity_and_scenarios():
    bal = {"shares": 10}
    r = v.full(HIST, bal, FLAT)
    s = r["sensitivity"]
    assert s["per_share"][2][2] == pytest.approx(r["per_share"])
    assert s["wacc"][0] == pytest.approx(0.08) and s["growth"][-1] == pytest.approx(0.01)
    tight = v.sensitivity(HIST, bal, v.Assumptions(wacc=0.06, terminal_growth=0.04))
    assert tight["per_share"][0][4] is None  # 4% WACC vs 5% growth: no finite value
    sc = r["scenarios"]
    assert sc["bear"]["per_share"] < sc["base"]["per_share"] < sc["bull"]["per_share"]


def test_reverse_dcf_finds_the_rate_the_price_implies():
    bal = {"shares": 10}
    target = v.value(HIST, bal, v.Assumptions(wacc=0.11))["per_share"]
    assert v.implied_return(HIST, bal, v.Assumptions(wacc=0.08), target) == pytest.approx(0.11, abs=1e-4)
    assert v.implied_return(HIST, bal, v.Assumptions(), target * 1000) is None  # even 2.5%+ can't justify it
    assert v.implied_return(HIST, {"shares": None}, v.Assumptions(), 10) is None


def test_assumption_checks_and_defaults():
    with pytest.raises(v.ValuationError, match="above the long-run growth"):
        v.Assumptions.from_dict({"wacc": 0.03, "terminal_growth": 0.03})
    with pytest.raises(v.ValuationError):
        v.Assumptions.from_dict({"method": "magic"})
    assert v.Assumptions.from_dict({"years": "7", "wacc": "0.1"}).years == 7
    hist = [
        {
            "year": 2020 + i,
            "revenue": 100.0 * 1.5**i,
            "operating_income": 90.0 * 1.5**i,
            "capex": 1.0,
            "depreciation": None,
            "income_tax": 5.0,
            "pretax_income": 10.0,
        }
        for i in range(4)
    ]
    d = v.defaults(hist)
    assert d.growth == 0.30 and d.margin == 0.60  # clipped to the slider ranges
    assert d.tax_rate == 0.35 and d.da_pct == 0.03  # 50% clipped; no depreciation data → fallback


# --- web ----------------------------------------------------------------------------------------

COMPANY = {
    "cik": 1,
    "ticker": "TEST",
    "name": "Test Co",
    "history": [
        {
            "year": 2019 + i,
            "end": f"{2019 + i}-12-31",
            "revenue": 1e9 * (1 + i / 10),
            "operating_income": 2e8,
            "net_income": 1e8,
            "operating_cash_flow": 2.5e8,
            "capex": 5e7,
            "depreciation": 4e7,
            "income_tax": 4e7,
            "pretax_income": 2e8,
        }
        for i in range(5)
    ],
    "balance": {"as_of": "2023-12-31", "cash": 1e8, "debt": 2e8, "shares": 1e8, "shares_as_of": "2024-02-01"},
}


@pytest.fixture
def client(monkeypatch):
    def fake_company(ticker):
        if ticker.upper() != "TEST":
            raise sec.SecError("No US-listed company with the ticker 'NOPE'.")
        return COMPANY

    monkeypatch.setattr(sec, "company", fake_company)
    monkeypatch.setattr(prices, "latest_price", lambda t: {"price": 12.5, "currency": "USD", "time": 0})
    webapp.app.config["TESTING"] = True
    return webapp.app.test_client()


def test_company_page_and_api(client):
    assert client.get("/company?ticker=test").headers["location"].endswith("/company/TEST")
    page = client.get("/company/TEST")
    assert page.status_code == 200 and b"Test Co" in page.data and b'"price": 12.5' in page.data
    r = client.post("/api/value/TEST", json={"method": "linear", "wacc": 0.1})
    assert r.status_code == 200
    body = r.get_json()
    assert body["assumptions"]["method"] == "linear" and body["per_share"] > 0
    assert set(body) >= {"forecast", "sensitivity", "scenarios", "methods", "enterprise_value", "implied_return"}


def test_company_errors(client):
    r = client.get("/company/NOPE")
    assert r.status_code == 404 and b"No US-listed company" in r.data
    assert client.post("/api/value/NOPE", json={}).status_code == 404
    bad = client.post("/api/value/TEST", json={"wacc": 0.02})
    assert bad.status_code == 400 and "above the long-run growth" in bad.get_json()["error"]
    assert client.get("/").status_code == 200
