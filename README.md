# DCF Lab

[![tests](https://github.com/sukantsaumya/dcf/actions/workflows/tests.yml/badge.svg)](https://github.com/sukantsaumya/dcf/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

**Live demo: [segment-revenue-forecaster.onrender.com](https://segment-revenue-forecaster.onrender.com/)**
(free server: the first visit after a quiet spell takes about a minute to wake up)

Type a US ticker and get a discounted-cash-flow valuation built from the company's own 10-K filings:
six years of reported figures, three ways to project revenue, free cash flow, a value per share
compared with the market price, the return that price implies, scenarios and a sensitivity grid.
Every assumption is a slider.

![Apple's valuation page: value per share vs price, assumptions, revenue methods and the cash-flow bridge](docs/company.png)

## What it does

1. **Pulls the filings.** SEC's XBRL API gives every figure companies tag in their 10-Ks. The app
   reads six fiscal years of revenue, operating income, pre-tax income, tax, net income, operating
   cash flow, capital spending and depreciation, plus cash, debt and shares outstanding from the
   latest balance sheet and cover page. Restated years use the most recent filing; companies that
   switch tags over time (Microsoft moved from `SalesRevenueNet` to the ASC 606 revenue tag) are
   stitched together. Banks and insurers, which report no operating income or capital spending,
   are refused with an explanation.
2. **Sets starting assumptions from history.** Growth starts at the six-year revenue CAGR; margin,
   tax rate, depreciation and capital spending are three-year averages (clipped to sensible
   ranges). The discount rate (9%) and long-run growth (2.5%) are standard starting points.
3. **Projects revenue three ways**, shown side by side: a linear trend (scikit-learn), constant
   growth at the CAGR, and growth that fades to the long-run rate by the final year.
4. **Values the cash flows.** Free cash flow to the firm = operating profit × (1 − tax) +
   depreciation − capital spending − extra working capital. Each year is discounted at the WACC,
   plus a Gordon-growth terminal value. Enterprise value + cash − debt = equity value, divided by
   shares outstanding.
5. **Puts it in context.**
   - **Value vs price**, with the latest share price from Yahoo Finance.
   - **The return the price implies** (a reverse DCF): the discount rate at which the model's value
     equals the market price. "Apple at $338 returns 5.3% a year if this forecast comes true" is
     easier to judge than "the model says $146".
   - **Bear / base / bull** scenarios (growth ∓3 points, margin ∓2 points).
   - **Sensitivity grid** of value per share over WACC × long-run growth, coloured against the price.
   - Warnings when most of the value sits beyond the forecast, free cash flow turns negative, or a
     figure had to be estimated.

The original version of the project is still on the home page: a **segment reader** that parses
Microsoft's FY2024 10-K PDF with `pypdf` and regular expressions, pulls revenue for its three
business segments and projects each one ahead (with a sample button for visitors without the PDF).

## Run it

```bash
pip install -r requirements.txt
echo 'SEC_USER_AGENT=your-app-name you@example.com' > .env   # SEC requires a contact
python app.py                                                # http://127.0.0.1:5000
```

SEC asks every client to identify itself in the User-Agent and to stay under 10 requests a second;
the app caches each company for six hours. `FLASK_DEBUG=1` turns on debug mode.

## Deploy

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/sukantsaumya/dcf)

`render.yaml` describes a free Render web service (gunicorn, one worker). Set `SEC_USER_AGENT` in
the service's environment.

## Code

| File | What it does |
| --- | --- |
| `sec.py` | Ticker lookup and annual figures from SEC's XBRL API, with caching |
| `valuation.py` | Revenue methods, free cash flow, DCF, scenarios, sensitivity, reverse DCF |
| `prices.py` | Latest share price (optional; the page works without it) |
| `analysis_engine.py` | The Microsoft 10-K PDF segment reader |
| `app.py`, `templates/`, `static/` | Flask app; the company page redraws with Chart.js as sliders move |

## Tests

```bash
pip install pytest
pytest -q
```

20 tests, run on every push: the SEC parsing (full years only, restatements, tag switches, share
classes, debt fallbacks, refusing banks), the DCF worked by hand (20 a year forever at 10% is
200), each revenue method, scenarios and sensitivity, the reverse DCF, the API routes and errors,
and the PDF reader and upload flow. No test needs the network.

## Limits

- It's a teaching model: one discount rate for every company unless you change it, no
  share-based-compensation or lease adjustments, and debt is long-term debt including its current
  portion.
- XBRL tags vary between companies; when a figure is missing, the page says what it assumed.
- Not investment advice.

## License

MIT, see [LICENSE](LICENSE).
