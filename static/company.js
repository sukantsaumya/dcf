// Company page: sliders post assumptions to /api/value/<ticker> and redraw the tables and charts.
(() => {
  const D = window.DCF;
  const $ = (id) => document.getElementById(id);
  const B = 1e9;
  const money = (x) => (x == null || !isFinite(x) ? '–' : Math.abs(x) >= B ? `$${(x / B).toLocaleString('en-US', { maximumFractionDigits: 1, minimumFractionDigits: 1 })}B` : `$${(x / 1e6).toLocaleString('en-US', { maximumFractionDigits: 0 })}M`);
  const bn = (x) => (x == null || !isFinite(x) ? '–' : (x / B).toLocaleString('en-US', { maximumFractionDigits: 1, minimumFractionDigits: 1 }));
  const pct = (x, d = 1) => (x == null || !isFinite(x) ? '–' : `${(x * 100).toFixed(d)}%`);
  const usd = (x) => (x == null || !isFinite(x) ? '–' : `$${x.toLocaleString('en-US', { maximumFractionDigits: 2, minimumFractionDigits: 2 })}`);

  const FIELDS = [
    ['growth', 'Revenue growth, year 1', -0.1, 0.3, 0.005],
    ['margin', 'Operating margin', -0.1, 0.6, 0.005],
    ['tax_rate', 'Tax rate', 0, 0.35, 0.005],
    ['da_pct', 'Depreciation, % of revenue', 0, 0.2, 0.0025],
    ['capex_pct', 'Capital spending, % of revenue', 0, 0.3, 0.0025],
    ['nwc_pct', 'Working capital, % of revenue increase', 0, 0.3, 0.01],
    ['wacc', 'Discount rate (WACC)', 0.05, 0.15, 0.0025],
    ['terminal_growth', 'Long-run growth', 0, 0.04, 0.0025],
    ['years', 'Years forecast', 3, 10, 1],
  ];

  const sliders = $('sliders');
  for (const [key, label, min, max, step] of FIELDS) {
    const id = `f-${key}`;
    sliders.insertAdjacentHTML('beforeend', `<div class="field"><label for="${id}">${label} <output id="${id}-out"></output></label>
      <input type="range" id="${id}" min="${min}" max="${max}" step="${step}"></div>`);
  }
  const show = (key) => {
    const v = Number($(`f-${key}`).value);
    $(`f-${key}-out`).textContent = key === 'years' ? `${v}` : pct(v, key === 'growth' || key === 'margin' ? 1 : 2);
  };
  const setInputs = (a) => {
    $('method').value = a.method;
    for (const [key] of FIELDS) { $(`f-${key}`).value = a[key]; show(key); }
    $('f-growth').disabled = a.method === 'linear';
  };
  const readInputs = () => {
    const a = { method: $('method').value };
    for (const [key] of FIELDS) a[key] = Number($(`f-${key}`).value);
    return a;
  };

  const hist = D.company.history;
  const price = D.price && D.price.currency === 'USD' ? D.price.price : null;
  let revChart, fcfChart;

  function render(r) {
    const a = r.assumptions;
    const up = price && r.per_share ? r.per_share / price - 1 : null;
    $('kpis').innerHTML = [
      ['Value per share', usd(r.per_share), ''],
      ['Share price', price ? usd(price) : 'n/a', price ? 'latest close' : 'price unavailable'],
      ['Upside / downside', up == null ? '–' : `<span class="${up >= 0 ? 'up' : 'down'}">${up >= 0 ? '+' : ''}${pct(up)}</span>`, 'value vs price'],
      ['Return the price implies', r.implied_return == null ? '–' : pct(r.implied_return), r.implied_return == null ? (price ? 'below the long-run growth rate' : 'needs a share price') : `discount rate that matches the price (yours: ${pct(a.wacc, 2)})`],
      ['Equity value', money(r.equity_value), `EV ${money(r.enterprise_value)}`],
    ].map(([l, v, s]) => `<div class="kpi"><div class="label">${l}</div><div class="big">${v}</div><div class="hint">${s}</div></div>`).join('');

    const warn = [];
    if (r.terminal_share > 0.8) warn.push(`${pct(r.terminal_share, 0)} of the value comes from after year ${a.years}: the answer leans heavily on the long-run assumptions.`);
    if (!D.company.balance.shares) warn.push('Shares outstanding weren\'t found in the filings, so there is no per-share value.');
    if (r.forecast.some((f) => f.fcf < 0)) warn.push('Free cash flow is negative in some forecast years.');
    if (hist.some((h) => h.operating_income_estimated)) warn.push('This company doesn\'t report operating income, so pre-tax income stands in for it (marked * in the history).');
    if (D.company.balance.debt == null) warn.push('Debt wasn\'t found in the filings and is counted as zero.');
    $('warn').hidden = !warn.length;
    $('warn').textContent = warn.join(' ');

    $('bridge').innerHTML = [
      [`PV of ${a.years} years of free cash flow`, money(r.pv_fcf)],
      [`PV of value after year ${a.years}`, money(r.pv_terminal)],
      ['Enterprise value', money(r.enterprise_value), 'total'],
      ['+ cash and short-term investments', money(r.cash)],
      ['− debt', money(r.debt)],
      ['Equity value', money(r.equity_value), 'total'],
      ['÷ shares outstanding', r.shares ? `${(r.shares / 1e9).toFixed(3)}B` : '–'],
      ['Value per share', usd(r.per_share), 'total'],
    ].map(([l, v, c]) => `<tr class="${c || ''}"><td>${l}</td><td>${v}</td></tr>`).join('');

    $('scen').innerHTML = '<tr><th>Case</th><th>Growth</th><th>Margin</th><th>Per share</th></tr>' +
      ['bear', 'base', 'bull'].map((k) => {
        const s = r.scenarios[k];
        return `<tr><td>${k[0].toUpperCase() + k.slice(1)}</td><td>${a.method === 'linear' ? 'trend' : pct(s.growth)}</td><td>${pct(s.margin)}</td><td>${usd(s.per_share)}</td></tr>`;
      }).join('');

    const rows = [['Revenue', 'revenue'], ['Operating profit', 'ebit'], ['After tax', 'nopat'], ['+ depreciation', 'depreciation'], ['− capital spending', 'capex'], ['− working capital', 'nwc'], ['Free cash flow', 'fcf'], ['Present value', 'pv']];
    $('detail').innerHTML = `<tr><th></th>${r.forecast.map((f) => `<th>FY${f.year}</th>`).join('')}</tr>` +
      rows.map(([l, k]) => `<tr${k === 'fcf' ? ' class="actual"' : ''}><td>${l}</td>${r.forecast.map((f) => `<td>${bn(f[k])}</td>`).join('')}</tr>`).join('');

    const s = r.sensitivity;
    $('sens').innerHTML = `<tr><th>WACC \\ growth</th>${s.growth.map((g) => `<th>${pct(g, 2)}</th>`).join('')}</tr>` +
      s.wacc.map((w, i) => `<tr><td><b>${pct(w, 2)}</b></td>${s.per_share[i].map((v, j) => {
        const base = i === 2 && j === 2 ? ' base' : '';
        const tone = price && v != null ? (v >= price ? 'background:#e6f4ea' : 'background:#fce8e6') : '';
        return `<td class="${base}" style="${tone}">${usd(v)}</td>`;
      }).join('')}</tr>`).join('');

    drawCharts(r);
  }

  function drawCharts(r) {
    if (!window.Chart) return;
    const years = [...hist.map((h) => h.year), ...r.forecast.map((f) => f.year)];
    const pad = (arr) => [...hist.slice(0, -1).map(() => null), hist[hist.length - 1].revenue / B, ...arr.map((v) => v / B)];
    const colors = { linear: '#8e6bd1', cagr: '#e08a00', fade: '#1f8a70' };
    const datasets = [{ label: 'Reported', data: [...hist.map((h) => h.revenue / B), ...r.forecast.map(() => null)], borderColor: '#1d2433', backgroundColor: '#1d2433', borderWidth: 3, tension: 0.2 }];
    for (const [m, label] of Object.entries(D.methods)) {
      const chosen = m === r.assumptions.method;
      datasets.push({ label: label + (chosen ? ' (used)' : ''), data: pad(r.methods[m]), borderColor: colors[m], backgroundColor: colors[m], borderDash: chosen ? [] : [5, 4], borderWidth: chosen ? 3 : 1.5, pointRadius: chosen ? 3 : 0, tension: 0.2 });
    }
    const opts = { responsive: true, animation: false, interaction: { mode: 'index', intersect: false }, scales: { y: { ticks: { callback: (v) => `$${v}B` } } }, plugins: { tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${c.parsed.y == null ? '–' : '$' + c.parsed.y.toFixed(1) + 'B'}` } } } };
    if (revChart) { revChart.data.labels = years.map((y) => `FY${y}`); revChart.data.datasets = datasets; revChart.update(); }
    else revChart = new Chart($('revChart'), { type: 'line', data: { labels: years.map((y) => `FY${y}`), datasets }, options: opts });

    const histFcf = hist.map((h) => (h.operating_cash_flow != null && h.capex != null ? (h.operating_cash_flow - h.capex) / B : null));
    const fcfData = { labels: years.map((y) => `FY${y}`), datasets: [
      { label: 'Reported (operating cash flow − capex)', data: [...histFcf, ...r.forecast.map(() => null)], backgroundColor: '#5f6b7a' },
      { label: 'Forecast free cash flow', data: [...hist.map(() => null), ...r.forecast.map((f) => f.fcf / B)], backgroundColor: '#1f5fbf' },
    ] };
    const fopts = { ...opts, interaction: { mode: 'index', intersect: false }, scales: { x: { stacked: true }, y: { stacked: true, ticks: { callback: (v) => `$${v}B` } } } };
    if (fcfChart) { fcfChart.data = fcfData; fcfChart.update(); }
    else fcfChart = new Chart($('fcfChart'), { type: 'bar', data: fcfData, options: fopts });
  }

  function renderHistory() {
    const rows = [
      ['Revenue', (h) => bn(h.revenue)],
      ['Growth', (h, i) => (i ? pct(h.revenue / hist[i - 1].revenue - 1) : '–')],
      ['Operating income', (h) => bn(h.operating_income) + (h.operating_income_estimated ? '*' : '')],
      ['Operating margin', (h) => (h.operating_income != null ? pct(h.operating_income / h.revenue) : '–')],
      ['Net income', (h) => bn(h.net_income)],
      ['Operating cash flow', (h) => bn(h.operating_cash_flow)],
      ['Capital spending', (h) => bn(h.capex)],
      ['Depreciation', (h) => bn(h.depreciation)],
      ['Tax rate', (h) => (h.income_tax != null && h.pretax_income ? pct(h.income_tax / h.pretax_income) : '–')],
    ];
    $('history').innerHTML = `<tr><th></th>${hist.map((h) => `<th title="year ended ${h.end}">FY${h.year}</th>`).join('')}</tr>` +
      rows.map(([l, f]) => `<tr><td>${l}</td>${hist.map((h, i) => `<td>${f(h, i)}</td>`).join('')}</tr>`).join('');
  }

  let timer, seq = 0;
  async function update() {
    const mine = ++seq;
    const r = await fetch(`/api/value/${encodeURIComponent(D.ticker)}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(readInputs()) });
    const body = await r.json();
    if (mine !== seq) return; // a newer request is on its way
    if (!r.ok) { $('warn').hidden = false; $('warn').textContent = body.error || 'Something went wrong.'; return; }
    render(body);
  }
  const onChange = () => {
    for (const [key] of FIELDS) show(key);
    $('f-growth').disabled = $('method').value === 'linear';
    clearTimeout(timer);
    timer = setTimeout(update, 200);
  };
  sliders.addEventListener('input', onChange);
  $('method').addEventListener('change', onChange);
  $('reset').addEventListener('click', () => { setInputs(D.defaults); update(); });

  setInputs(D.defaults);
  renderHistory();
  render(D.result);
})();
