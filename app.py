"""Flask front end: DCF valuation for any US-listed company, plus the Microsoft 10-K segment reader."""

import os
import tempfile
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, url_for

import analysis_engine
import prices
import sec
import valuation
from analysis_engine import SEGMENTS, UnsupportedFiling

QUICK_PICKS = ["MSFT", "AAPL", "NVDA", "GOOGL", "KO", "COST", "NKE", "ADBE"]

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024  # 10-K PDFs are around 10 MB
SAMPLE = Path(__file__).parent / "samples" / "msft-fy2024-10k-excerpt.txt"


@app.route("/")
def index():
    return render_template("index.html", picks=QUICK_PICKS)


@app.route("/company")
def company_search():
    ticker = request.args.get("ticker", "").strip()
    if not ticker:
        return redirect(url_for("index"))
    return redirect(url_for("company", ticker=ticker.upper()))


def _company_or_error(ticker: str):
    try:
        return sec.company(ticker), None
    except sec.SecError as exc:
        return None, str(exc)


@app.route("/company/<ticker>")
def company(ticker: str):
    data, error = _company_or_error(ticker)
    if error:
        return render_template("index.html", picks=QUICK_PICKS, error=error, ticker=ticker), 404
    start = valuation.defaults(data["history"])
    price = prices.latest_price(data["ticker"])
    result = valuation.full(data["history"], data["balance"], start, _usd(price))
    return render_template(
        "company.html",
        company=data,
        defaults=valuation.asdict(start),
        result=result,
        methods=valuation.METHODS,
        price=price,
    )


@app.route("/api/value/<ticker>", methods=["POST"])
def api_value(ticker: str):
    data, error = _company_or_error(ticker)
    if error:
        return jsonify(error=error), 404
    try:
        a = valuation.Assumptions.from_dict(request.get_json(silent=True) or {})
    except (ValueError, TypeError) as exc:
        return jsonify(error=str(exc)), 400
    price = _usd(prices.latest_price(data["ticker"]))
    return jsonify(valuation.full(data["history"], data["balance"], a, price))


def _usd(price: dict | None) -> float | None:
    return price["price"] if price and price.get("currency") == "USD" else None


@app.route("/analyze", methods=["POST"])
def analyze():
    file = request.files.get("pdf_file")
    if not file or not file.filename:
        return render_template("index.html", picks=QUICK_PICKS, error="Choose a PDF file first."), 400
    head = file.stream.read(5)
    file.stream.seek(0)
    if head != b"%PDF-":
        return render_template("index.html", picks=QUICK_PICKS, error="That file isn't a PDF."), 400

    # Work on a temporary copy and delete it afterwards: uploads are never kept.
    fd, path = tempfile.mkstemp(suffix=".pdf")
    try:
        with os.fdopen(fd, "wb") as out:
            file.save(out)
        result = analysis_engine.run_analysis(path)
    except UnsupportedFiling as exc:
        return render_template("index.html", picks=QUICK_PICKS, error=str(exc)), 422
    finally:
        os.remove(path)
    return render_template("results.html", data=result, segments=SEGMENTS)


@app.route("/sample", methods=["POST"])
def sample():
    """The same analysis on text extracted from the real filing, for visitors without the PDF."""
    result = analysis_engine.analyze_text(SAMPLE.read_text(encoding="utf-8"))
    return render_template("results.html", data=result, segments=SEGMENTS, sample=True)


@app.errorhandler(413)
def too_large(_):
    return render_template("index.html", picks=QUICK_PICKS, error="That file is over 30 MB."), 413


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
