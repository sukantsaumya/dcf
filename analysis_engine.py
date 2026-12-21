"""
Segment revenue forecaster: reads Microsoft's FY2024 annual report (Form 10-K), pulls revenue for
its three reporting segments and projects each one five years ahead with a linear trend.

This is the first step of a DCF model (revenue projections). The two earlier years come from
Microsoft's FY2023 10-K, so the parser expects the FY2024 filing and refuses any other year rather
than mixing years silently.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
from pypdf import PdfReader
from sklearn.linear_model import LinearRegression

SEGMENTS = {
    "productivity": ("Productivity and Business Processes", r"Productivity and Business Processes\s*\$\s*([\d,]+)"),
    "cloud": ("Intelligent Cloud", r"Intelligent Cloud\s+\$?\s*([\d,]+)"),
    "pc": ("More Personal Computing", r"More Personal Computing\s+\$?\s*([\d,]+)"),
}

# Segment revenue in $ millions, as reported in Microsoft's FY2023 10-K.
HISTORY = {
    2022: {"productivity": 63364, "cloud": 75251, "pc": 59655},
    2023: {"productivity": 69274, "cloud": 87907, "pc": 54734},
}
SUPPORTED_YEAR = 2024
YEARS_AHEAD = 5


class UnsupportedFiling(ValueError):
    """The PDF isn't a filing this tool can read (wrong year, or the segment table wasn't found)."""


def pdf_text(pdf_path: str) -> str:
    """All the text in the PDF on one line (the filing's tables wrap unpredictably)."""
    reader = PdfReader(pdf_path)
    return " ".join((page.extract_text() or "").replace("\n", " ") for page in reader.pages)


def fiscal_year(text: str) -> int | None:
    m = re.search(r"fiscal year ended\s+\w+\s+\d{1,2},\s*(\d{4})", text, re.IGNORECASE)
    return int(m.group(1)) if m else None


def parse_segments(text: str) -> dict[str, int]:
    """Latest-year revenue per segment, in $ millions (the first figure after each segment name)."""
    out = {}
    for key, (_, pattern) in SEGMENTS.items():
        m = re.search(pattern, text)
        if m:
            out[key] = int(m.group(1).replace(",", ""))
    return out


def forecast(latest: dict[str, int], year: int = SUPPORTED_YEAR, ahead: int = YEARS_AHEAD) -> dict:
    """Fit a straight line to each segment's last three years and extend it `ahead` years."""
    rows = [{"year": y, **v} for y, v in HISTORY.items()] + [{"year": year, **latest}]
    df = pd.DataFrame(rows)
    future = np.arange(year + 1, year + ahead + 1).reshape(-1, 1)
    out = {"base_year": year, "latest": latest, "years": future.ravel().tolist()}
    for key in SEGMENTS:
        model = LinearRegression().fit(df[["year"]].to_numpy(), df[key].to_numpy())
        out[key] = [round(float(v)) for v in model.predict(future)]
    return out


def run_analysis(pdf_path: str) -> dict:
    return analyze_text(pdf_text(pdf_path))


def analyze_text(text: str) -> dict:
    """Check the filing's year, read the segment revenue and forecast it."""
    year = fiscal_year(text)
    if year != SUPPORTED_YEAR:
        found = f"fiscal year {year}" if year else "no fiscal year"
        raise UnsupportedFiling(f"Expected Microsoft's FY{SUPPORTED_YEAR} 10-K, found {found}.")
    latest = parse_segments(text)
    missing = [SEGMENTS[k][0] for k in SEGMENTS if k not in latest]
    if missing:
        raise UnsupportedFiling(f"Couldn't find segment revenue for: {', '.join(missing)}.")
    return forecast(latest, year)
