"""
Discounted-cash-flow valuation from a company's annual history.

Revenue is projected with one of three methods, turned into free cash flow to the firm with
margin, tax and reinvestment assumptions, and discounted at the WACC, with a Gordon-growth terminal
value. Every number is in the filing's currency (US dollars); per-share values divide equity by
the shares outstanding on the latest annual report's cover page.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

__all__ = ["METHODS", "Assumptions", "ValuationError", "asdict", "defaults", "full", "value"]

import numpy as np
from sklearn.linear_model import LinearRegression

METHODS = {
    "linear": "Linear trend",
    "cagr": "Constant growth (CAGR)",
    "fade": "Growth fading to the long-run rate",
}
SCENARIOS = {"bear": (-0.03, -0.02), "base": (0.0, 0.0), "bull": (0.03, 0.02)}  # (growth, margin) shifts


class ValuationError(ValueError):
    pass


@dataclass(frozen=True)
class Assumptions:
    method: str = "fade"
    years: int = 5
    growth: float = 0.08  # first-year growth for cagr/fade
    margin: float = 0.25  # operating (EBIT) margin
    tax_rate: float = 0.21
    da_pct: float = 0.04  # depreciation and amortisation, % of revenue
    capex_pct: float = 0.05  # capital spending, % of revenue
    nwc_pct: float = 0.0  # extra working capital, % of each year's revenue increase
    wacc: float = 0.09
    terminal_growth: float = 0.025

    @classmethod
    def from_dict(cls, d: dict) -> Assumptions:
        base = cls()
        kw = {}
        for k, v in d.items():
            if k in cls.__dataclass_fields__:
                kw[k] = str(v) if k == "method" else int(v) if k == "years" else float(v)
        a = replace(base, **kw)
        if a.method not in METHODS:
            raise ValuationError(f"Unknown method {a.method!r}.")
        if not 3 <= a.years <= 10:
            raise ValuationError("Forecast between 3 and 10 years.")
        if a.wacc <= a.terminal_growth + 0.005:
            raise ValuationError("The discount rate (WACC) must be above the long-run growth rate.")
        return a


def _mean(values) -> float | None:
    vals = [v for v in values if v is not None and np.isfinite(v)]
    return float(np.mean(vals)) if vals else None


def _ratio(rows, num: str, den: str = "revenue") -> float | None:
    return _mean(r[num] / r[den] for r in rows if r.get(num) is not None and r.get(den))


def cagr(history: list[dict]) -> float:
    first, last = history[0]["revenue"], history[-1]["revenue"]
    n = len(history) - 1
    if first <= 0 or last <= 0 or n < 1:
        return 0.0
    return (last / first) ** (1 / n) - 1


def defaults(history: list[dict]) -> Assumptions:
    """Starting assumptions read off the last three years (averages, clipped to sensible ranges)."""
    recent = history[-3:]
    tax = _mean(
        r["income_tax"] / r["pretax_income"]
        for r in recent
        if r.get("income_tax") is not None and r.get("pretax_income")
    )
    clip = lambda v, lo, hi, fallback: fallback if v is None else round(float(min(max(v, lo), hi)), 4)
    return Assumptions(
        growth=clip(cagr(history), -0.10, 0.30, 0.05),
        margin=clip(_ratio(recent, "operating_income"), -0.20, 0.60, 0.15),
        tax_rate=clip(tax, 0.0, 0.35, 0.21),
        da_pct=clip(_ratio(recent, "depreciation"), 0.0, 0.30, 0.03),
        capex_pct=clip(_ratio(recent, "capex"), 0.0, 0.40, 0.04),
    )


def project_revenue(history: list[dict], a: Assumptions, method: str | None = None) -> list[float]:
    method = method or a.method
    last = history[-1]["revenue"]
    if method == "linear":
        x = np.array([[r["year"]] for r in history])
        y = np.array([r["revenue"] for r in history])
        model = LinearRegression().fit(x, y)
        future = np.array([[history[-1]["year"] + t] for t in range(1, a.years + 1)])
        # Keep the line's slope but start it from the last actual year, so year 1 doesn't jump.
        offset = last - float(model.predict(x[-1:])[0])
        return [max(float(v) + offset, 0.0) for v in model.predict(future)]
    out, rev = [], last
    for t in range(1, a.years + 1):
        if method == "cagr":
            g = a.growth
        else:  # fade: straight line from this year's growth to the long-run rate by the final year
            g = a.growth + (a.terminal_growth - a.growth) * (t - 1) / max(a.years - 1, 1)
        rev *= 1 + g
        out.append(rev)
    return out


def value(history: list[dict], balance: dict, a: Assumptions) -> dict:
    """Full DCF: yearly free cash flow, enterprise and equity value, value per share."""
    revenue = project_revenue(history, a)
    prev, rows, pv_sum = history[-1]["revenue"], [], 0.0
    for t, rev in enumerate(revenue, start=1):
        ebit = rev * a.margin
        nopat = ebit * (1 - a.tax_rate)
        da, capex = rev * a.da_pct, rev * a.capex_pct
        nwc = (rev - prev) * a.nwc_pct
        fcf = nopat + da - capex - nwc
        discount = (1 + a.wacc) ** -t
        pv_sum += fcf * discount
        rows.append(
            {
                "year": history[-1]["year"] + t,
                "revenue": rev,
                "ebit": ebit,
                "nopat": nopat,
                "depreciation": da,
                "capex": capex,
                "nwc": nwc,
                "fcf": fcf,
                "discount": discount,
                "pv": fcf * discount,
            }
        )
        prev = rev
    terminal = rows[-1]["fcf"] * (1 + a.terminal_growth) / (a.wacc - a.terminal_growth)
    pv_terminal = terminal * (1 + a.wacc) ** -a.years
    ev = pv_sum + pv_terminal
    cash, debt, shares = balance.get("cash") or 0.0, balance.get("debt") or 0.0, balance.get("shares")
    equity = ev + cash - debt
    return {
        "assumptions": asdict(a),
        "forecast": rows,
        "pv_fcf": pv_sum,
        "terminal_value": terminal,
        "pv_terminal": pv_terminal,
        "terminal_share": pv_terminal / ev if ev else None,
        "enterprise_value": ev,
        "cash": cash,
        "debt": debt,
        "equity_value": equity,
        "shares": shares,
        "per_share": equity / shares if shares else None,
    }


def sensitivity(history, balance, a: Assumptions, wacc_step=0.01, growth_step=0.005) -> dict:
    """Value per share for WACC ± 2 steps × long-run growth ± 2 steps (None where WACC ≤ growth)."""
    waccs = [round(a.wacc + i * wacc_step, 4) for i in range(-2, 3)]
    growths = [round(a.terminal_growth + j * growth_step, 4) for j in range(-2, 3)]
    grid = []
    for w in waccs:
        row = []
        for g in growths:
            row.append(
                None if w <= g + 0.005 else value(history, balance, replace(a, wacc=w, terminal_growth=g))["per_share"]
            )
        grid.append(row)
    return {"wacc": waccs, "growth": growths, "per_share": grid}


def scenarios(history, balance, a: Assumptions) -> dict:
    """Bear / base / bull: growth and margin shifted down or up, everything else the same."""
    out = {}
    for name, (dg, dm) in SCENARIOS.items():
        s = replace(a, growth=a.growth + dg, margin=a.margin + dm)
        if a.method == "linear":  # a trend line has no growth input: shift the margin only
            s = replace(a, margin=a.margin + dm)
        r = value(history, balance, s)
        out[name] = {
            "per_share": r["per_share"],
            "equity_value": r["equity_value"],
            "growth": s.growth,
            "margin": s.margin,
        }
    return out


def method_paths(history, a: Assumptions) -> dict:
    """Revenue under each method, for comparing them on one chart."""
    return {m: project_revenue(history, a, m) for m in METHODS}


def implied_return(history, balance, a: Assumptions, price: float | None) -> float | None:
    """
    Reverse DCF: the discount rate at which the model's value per share equals the market price,
    everything else unchanged. Read it as the yearly return the price offers if the forecast comes
    true. None if no rate up to 40% gets there (or there's no price or share count).
    """
    if not price or not balance.get("shares"):
        return None

    def gap(w):
        return value(history, balance, replace(a, wacc=w))["per_share"] - price

    lo, hi = a.terminal_growth + 0.006, 0.40
    if gap(lo) < 0 or gap(hi) > 0:
        return None
    for _ in range(50):  # value falls as the rate rises, so bisect
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if gap(mid) > 0 else (lo, mid)
    return round((lo + hi) / 2, 4)


def full(history: list[dict], balance: dict, a: Assumptions, price: float | None = None) -> dict:
    result = value(history, balance, a)
    result["implied_return"] = implied_return(history, balance, a, price)
    result["sensitivity"] = sensitivity(history, balance, a)
    result["scenarios"] = scenarios(history, balance, a)
    result["methods"] = method_paths(history, a)
    return result
