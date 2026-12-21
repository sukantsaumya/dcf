"""
Annual financials for any US-listed company from SEC's free XBRL API (data.sec.gov).

SEC asks every client to identify itself with a contact in the User-Agent header and to stay under
10 requests a second. The contact comes from the SEC_USER_AGENT environment variable (or a local
.env file), never from the code. Responses are cached in memory, so a company is fetched at most
once every few hours per server.
"""

from __future__ import annotations

import gzip
import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
CACHE_SECONDS = 6 * 3600

# Each metric is read from the first of these XBRL concepts that has a value for that year:
# companies switch concepts over time (Microsoft moved from SalesRevenueNet to the ASC 606 tag).
FLOWS = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueGoodsNet",
    ],
    "operating_income": ["OperatingIncomeLoss"],
    "pretax_income": [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    ],
    "income_tax": ["IncomeTaxExpenseBenefit"],
    "net_income": ["NetIncomeLoss"],
    "operating_cash_flow": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ],
    "depreciation": [
        "DepreciationDepletionAndAmortization",
        "DepreciationAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "Depreciation",
    ],
}
# Balance-sheet items: (metric, alternatives); each alternative is a list of concepts to add up.
INSTANTS = {
    "cash": [
        ["CashAndCashEquivalentsAtCarryingValue", "ShortTermInvestments"],
        ["CashAndCashEquivalentsAtCarryingValue", "MarketableSecuritiesCurrent"],
        ["CashAndCashEquivalentsAtCarryingValue"],
        ["CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    ],
    "debt": [
        ["LongTermDebtNoncurrent", "LongTermDebtCurrent"],
        ["LongTermDebtNoncurrent", "DebtCurrent"],
        ["LongTermDebt"],
        ["LongTermDebtAndCapitalLeaseObligations", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
        ["LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"],
        ["LongTermDebtNoncurrent"],
    ],
}


class SecError(RuntimeError):
    """SEC data couldn't be fetched or doesn't cover what the model needs."""


def user_agent() -> str:
    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    if not ua:
        env = Path(__file__).parent / ".env"
        if env.exists():
            for line in env.read_text().splitlines():
                if line.startswith("SEC_USER_AGENT="):
                    ua = line.split("=", 1)[1].strip().strip("\"'")
    if not ua:
        raise SecError("SEC_USER_AGENT isn't set: SEC requires an app name and contact email.")
    return ua


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent(), "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise SecError("SEC has no financial data for this company.") from None
        raise SecError(f"SEC returned HTTP {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SecError(f"Couldn't reach SEC ({exc}).") from None


class _Cache:
    def __init__(self, seconds: int, size: int = 32):
        self.seconds, self.size, self.items, self.lock = seconds, size, {}, threading.Lock()

    def get(self, key, make):
        with self.lock:
            hit = self.items.get(key)
            if hit and time.time() - hit[0] < self.seconds:
                return hit[1]
        value = make()
        with self.lock:
            if len(self.items) >= self.size:
                self.items.pop(min(self.items, key=lambda k: self.items[k][0]))
            self.items[key] = (time.time(), value)
        return value


_cache = _Cache(CACHE_SECONDS)
fetch_json = _get_json  # tests replace this


def lookup(ticker: str) -> dict:
    """{'cik', 'ticker', 'name'} for a ticker, case-insensitive (BRK.B and BRK-B both work)."""
    want = ticker.strip().upper().replace(".", "-")
    table = _cache.get("tickers", lambda: fetch_json(TICKERS_URL))
    for row in table.values():
        if row["ticker"].upper().replace(".", "-") == want:
            return {"cik": int(row["cik_str"]), "ticker": row["ticker"].upper(), "name": row["title"]}
    raise SecError(f"No US-listed company with the ticker {ticker.strip().upper()!r}.")


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def annual_series(facts: dict, concept: str, taxonomy: str = "us-gaap", unit: str = "USD") -> dict[str, float]:
    """
    Full-year values from 10-K filings keyed by fiscal-year end date. When a later filing restates
    a year, the most recently filed value wins.
    """
    rows = facts.get("facts", {}).get(taxonomy, {}).get(concept, {}).get("units", {}).get(unit, [])
    best: dict[str, tuple[str, float]] = {}
    for r in rows:
        if not str(r.get("form", "")).startswith("10-K") or "start" not in r:
            continue
        if not 340 <= _days(r["start"], r["end"]) <= 390:
            continue
        if r["end"] not in best or r["filed"] > best[r["end"]][0]:
            best[r["end"]] = (r["filed"], float(r["val"]))
    return {end: v for end, (_, v) in best.items()}


def instant_series(facts: dict, concept: str, taxonomy: str = "us-gaap", unit: str = "USD") -> dict[str, float]:
    """Balance-sheet values reported in 10-K filings, keyed by date (latest filing wins)."""
    rows = facts.get("facts", {}).get(taxonomy, {}).get(concept, {}).get("units", {}).get(unit, [])
    best: dict[str, tuple[str, float]] = {}
    for r in rows:
        if not str(r.get("form", "")).startswith("10-K") or "start" in r:
            continue
        if r["end"] not in best or r["filed"] > best[r["end"]][0]:
            best[r["end"]] = (r["filed"], float(r["val"]))
    return {end: v for end, (_, v) in best.items()}


def shares_outstanding(facts: dict) -> tuple[float, str] | None:
    """Shares outstanding from the latest annual report's cover page, all share classes added up."""
    rows = facts.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {})
    rows = [r for r in rows.get("shares", []) if str(r.get("form", "")).startswith("10-K")]
    if rows:
        latest = max(rows, key=lambda r: (r["filed"], r["end"]))
        same = {(r["end"], r["val"]) for r in rows if r["accn"] == latest["accn"]}
        return sum(v for _, v in same), latest["end"]
    diluted = annual_series(facts, "WeightedAverageNumberOfDilutedSharesOutstanding", unit="shares")
    if diluted:
        end = max(diluted)
        return diluted[end], end
    return None


def company(ticker: str) -> dict:
    """Ticker → name, annual history and the latest balance sheet, cached for a few hours."""
    info = lookup(ticker)
    return _cache.get(("facts", info["cik"]), lambda: build(info, fetch_json(FACTS_URL.format(cik=info["cik"]))))


def build(info: dict, facts: dict, years: int = 6) -> dict:
    series = {}
    for metric, concepts in FLOWS.items():
        merged: dict[str, float] = {}
        for concept in concepts:
            for end, v in annual_series(facts, concept).items():
                merged.setdefault(end, v)
        series[metric] = merged
    ends = sorted(series["revenue"])[-years:]
    if len(ends) < 3:
        raise SecError(
            f"{info['name']} doesn't report revenue in a form this model can read "
            "(banks and insurers, for example, report differently)."
        )
    # Each fiscal year is named after the calendar year it ends in (the end date is kept too).
    history = [{"year": int(end[:4]), "end": end, **{m: series[m].get(end) for m in FLOWS}} for end in ends]
    latest = history[-1]
    if latest["operating_income"] is None and latest["capex"] is None:
        raise SecError(
            f"{info['name']} reports no operating income or capital spending, as is usual for banks and "
            "insurers, so a free-cash-flow model doesn't fit it."
        )
    # Some companies (Nike, for one) don't report operating income; pre-tax income stands in for it.
    for row in history:
        row["operating_income_estimated"] = row["operating_income"] is None and row["pretax_income"] is not None
        if row["operating_income_estimated"]:
            row["operating_income"] = row["pretax_income"]

    last_end = ends[-1]
    balance = {"as_of": last_end}
    for metric, options in INSTANTS.items():
        balance[metric] = None
        for concepts in options:
            parts = [instant_series(facts, c).get(last_end) for c in concepts]
            if all(p is not None for p in parts):
                balance[metric] = sum(parts)
                break
    shares = shares_outstanding(facts)
    balance["shares"], balance["shares_as_of"] = shares if shares else (None, None)
    return {**info, "history": history, "balance": balance}
