"""Flask front end: upload a 10-K PDF, get the segment revenue forecast."""

import os
import tempfile

from flask import Flask, render_template, request

import analysis_engine
from analysis_engine import SEGMENTS, UnsupportedFiling

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024  # 10-K PDFs are around 10 MB


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/analyze", methods=["POST"])
def analyze():
    file = request.files.get("pdf_file")
    if not file or not file.filename:
        return render_template("index.html", error="Choose a PDF file first."), 400
    head = file.stream.read(5)
    file.stream.seek(0)
    if head != b"%PDF-":
        return render_template("index.html", error="That file isn't a PDF."), 400

    # Work on a temporary copy and delete it afterwards: uploads are never kept.
    fd, path = tempfile.mkstemp(suffix=".pdf")
    try:
        with os.fdopen(fd, "wb") as out:
            file.save(out)
        result = analysis_engine.run_analysis(path)
    except UnsupportedFiling as exc:
        return render_template("index.html", error=str(exc)), 422
    finally:
        os.remove(path)
    return render_template("results.html", data=result, segments=SEGMENTS)


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
