# Segment Revenue Forecaster

[![tests](https://github.com/sukantsaumya/dcf/actions/workflows/tests.yml/badge.svg)](https://github.com/sukantsaumya/dcf/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

**Live demo: [segment-revenue-forecaster.onrender.com](https://segment-revenue-forecaster.onrender.com/)** (free server: the first visit after a quiet spell takes about a minute to wake up)

A small Flask app that reads Microsoft's FY2024 annual report (Form 10-K) as a PDF, pulls the
revenue of each business segment out of it and projects each one five years ahead. Revenue
projections are the first step of a discounted-cash-flow (DCF) valuation; the numbers sit in a
138-page filing, and this does the reading for you.

![Forecast table for Microsoft's three segments, FY2024 actual to FY2029](docs/results.png)

## How it works

1. **Read the PDF.** `pypdf` extracts the text of every page.
2. **Check the filing.** The fiscal year is read from the cover page ("For the Fiscal Year Ended
   June 30, 2024"). Any other year is refused with a clear message, because the two earlier years
   the model uses are fixed (below), and mixing years would give a wrong answer silently.
3. **Find the segment revenue.** Regular expressions find the segment table and take the latest
   figure for Productivity and Business Processes ($77,728M), Intelligent Cloud ($105,362M) and More
   Personal Computing ($62,032M).
4. **Project it.** For each segment, a linear regression is fitted to FY2022–FY2024 (FY2022 and
   FY2023 as reported in Microsoft's FY2023 10-K) and extended to FY2029.

Uploaded files are processed in a temporary file and deleted straight away. No PDF to hand? The
**Try the sample** button runs the same analysis on text extracted from the real filing
([samples/](samples/msft-fy2024-10k-excerpt.txt)).

## Run it

```bash
pip install -r requirements.txt
python app.py            # http://127.0.0.1:5000
```

Download the filing from SEC EDGAR ([Microsoft's FY2024 10-K](https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000789019&type=10-K)),
save it as a PDF and upload it. Set `FLASK_DEBUG=1` for debug mode while developing.

## Deploy

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/sukantsaumya/dcf)

`render.yaml` describes a free Render web service (gunicorn, one worker). The free plan sleeps
when idle, so the first visit after a while takes about a minute, and reading a full 10-K
takes 1–2 minutes.

## Tests

```bash
pip install pytest
pytest -q
```

The tests cover the fiscal-year and segment parsing (on text extracted from the real filing), the
regression, refusing other years or missing segments, the sample, and the upload flow (non-PDF files are
rejected and uploads aren't kept). They run on every push with GitHub Actions.

## Limits and next steps

- It reads one company's filing for one year. Other companies name their segments differently.
- Three points and a straight line is a starting assumption, not a forecast to rely on.
- Next: margins and capital spending to turn revenue into free cash flow, then discount it to a
  valuation (the rest of the DCF).

## License

MIT, see [LICENSE](LICENSE).
