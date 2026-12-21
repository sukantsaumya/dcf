import io
import os

import pytest

import analysis_engine as a
from app import app

# Text as pypdf extracts it from Microsoft's FY2024 10-K (cover page and the segment revenue table).
FILING = (
    "OF 1934     For the Fiscal Year Ended June 30, 2024     OR    ☐ TRANSIT ... "
    "          Productivity and Business Processes  $ 77,728   $ 69,274    12%   "
    "Intelligent Cloud   105,362    87,907    20%   More Personal Computing   62,032    54,734    13%   "
)


def test_reads_fiscal_year_and_latest_segment_revenue():
    assert a.fiscal_year(FILING) == 2024
    assert a.parse_segments(FILING) == {"productivity": 77728, "cloud": 105362, "pc": 62032}


def test_forecast_extends_a_straight_line():
    # Revenue rising by exactly 10 a year stays on that line.
    a_hist = {2022: {"productivity": 10, "cloud": 10, "pc": 10}, 2023: {"productivity": 20, "cloud": 20, "pc": 20}}
    original, a.HISTORY = a.HISTORY, a_hist
    try:
        out = a.forecast({"productivity": 30, "cloud": 30, "pc": 30}, 2024, ahead=2)
    finally:
        a.HISTORY = original
    assert out["years"] == [2025, 2026]
    assert out["productivity"] == [40, 50]


def test_forecast_on_the_real_figures():
    out = a.forecast(a.parse_segments(FILING))
    assert out["years"] == [2025, 2026, 2027, 2028, 2029]
    assert out["cloud"][0] == 119618  # 2024 + the 2022-24 slope of 15,055.5 a year


def test_refuses_other_years_and_missing_segments(monkeypatch):
    monkeypatch.setattr(a, "pdf_text", lambda _: FILING.replace("2024", "2025"))
    with pytest.raises(a.UnsupportedFiling, match="found fiscal year 2025"):
        a.run_analysis("x.pdf")
    monkeypatch.setattr(a, "pdf_text", lambda _: FILING.replace("Intelligent Cloud", "Cloud"))
    with pytest.raises(a.UnsupportedFiling, match="Intelligent Cloud"):
        a.run_analysis("x.pdf")


@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


def upload(client, data: bytes, name="report.pdf"):
    return client.post("/analyze", data={"pdf_file": (io.BytesIO(data), name)}, content_type="multipart/form-data")


def test_upload_page_and_results(client, monkeypatch, tmp_path):
    assert client.get("/").status_code == 200
    seen = []

    def fake_text(path):
        seen.append(path)
        return FILING

    monkeypatch.setattr(a, "pdf_text", fake_text)
    r = upload(client, b"%PDF-1.7 fake")
    assert r.status_code == 200
    assert b"105,362" in r.data and b"FY2029" in r.data
    # The upload was a temporary file, and it's gone.
    assert seen and not os.path.exists(seen[0])


def test_sample_runs_on_the_bundled_filing_text(client):
    r = client.post("/sample")
    assert r.status_code == 200
    assert b"77,728" in r.data and b"179,840" in r.data  # FY2024 actual and FY2029 Intelligent Cloud


def test_rejects_non_pdf_and_unsupported_filings(client, monkeypatch):
    assert upload(client, b"hello", "notes.pdf").status_code == 400
    assert client.post("/analyze", data={}).status_code == 400
    monkeypatch.setattr(a, "pdf_text", lambda _: "some other document")
    r = upload(client, b"%PDF-1.7 fake")
    assert r.status_code == 422 and b"no fiscal year" in r.data
