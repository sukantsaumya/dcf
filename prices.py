"""Latest share price, to compare with the DCF value. Optional: the page works without it."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=1d"
_cache: dict[str, tuple[float, dict | None]] = {}


def latest_price(ticker: str, ttl: int = 900) -> dict | None:
    """{'price', 'currency', 'time'} from Yahoo Finance's public chart data, or None if unavailable."""
    symbol = ticker.upper().replace(".", "-")
    hit = _cache.get(symbol)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    out = None
    try:
        req = urllib.request.Request(
            URL.format(symbol=urllib.parse.quote(symbol)), headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            meta = json.loads(resp.read())["chart"]["result"][0]["meta"]
        if meta.get("regularMarketPrice"):
            out = {
                "price": float(meta["regularMarketPrice"]),
                "currency": meta.get("currency", "USD"),
                "time": meta.get("regularMarketTime"),
            }
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, TypeError, ValueError):
        out = None
    _cache[symbol] = (time.time(), out)
    return out
