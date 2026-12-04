"""Currency converter — combined fiat + crypto rates priced in USD.

A single GET endpoint returns the rates needed to convert any pair of
fiat currencies and/or cryptos. The math on the frontend is:

    amount_in_B = amount_in_A * (rate_of_A_in_usd / rate_of_B_in_usd)

where ``rate_of_X_in_usd`` is the USD value of 1 unit of currency X.
Both ``fiats`` and ``cryptos`` in the response are expressed this way so
the conversion is symmetric and works for any pair (BTC->LKR, LKR->ETH,
USD->IDR, etc.) with a single division.

Data sources:
- Fiat: the free, no-key `open.er-api.com <https://open.er-api.com>`_ FX
  API (returns "1 USD = X of currency"; we invert to "USD value per 1
  unit").
- Crypto: Binance ``/api/v3/ticker/price`` for USDT-quoted spot prices;
  USDT and USDC are treated as 1.0 USD (the small peg drift is acceptable
  for a converter UI).

Caching (both sources are shared by every user and browser tab):
- Fiat rates change once a day at the source and the free endpoint is
  rate limited, so they are kept for ``FX_TTL`` (6 h). If a refresh fails,
  the last good rates keep being served (flagged ``stale``) and the next
  attempt waits ``FX_RETRY`` (20 min) so a 429 is not made worse.
- Crypto prices are kept for ``CRYPTO_TTL`` (30 s); on failure the last good
  prices are served (flagged ``stale``) and retried after ``CRYPTO_RETRY``.
- The two sources are independent: a fiat outage never blocks
  crypto-to-crypto conversions and vice versa.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/converter", tags=["converter"])
logger = logging.getLogger(__name__)

# Fiat currencies supported. The user asked for LKR, IDR, QUR (typed
# intent is the Qatar Riyal, ISO `QAR`); we add a few common ones for
# convenience since the FX API returns them all in one call anyway.
SUPPORTED_FIATS: list[str] = [
    "USD",
    "LKR",
    "IDR",
    "QAR",
    "EUR",
    "GBP",
    "JPY",
    "INR",
    "CNY",
    "AUD",
    "CAD",
    "SGD",
    "AED",
    "SAR",
    "CHF",
    "HKD",
]

# Crypto symbols supported. All must be tradeable as <SYMBOL>USDT on
# Binance (handled as a special case — USDT and USDC are stablecoins
# assumed to equal 1 USD).
SUPPORTED_CRYPTOS: list[str] = [
    "BTC",
    "ETH",
    "BNB",
    "SOL",
    "XRP",
    "USDT",
    "USDC",
    "ADA",
    "DOGE",
]

FX_URL = "https://open.er-api.com/v6/latest/USD"
BINANCE_PRICE_URL = "https://api.binance.com/api/v3/ticker/price"

FX_TTL = 6 * 3600  # source updates once a day
FX_RETRY = 20 * 60  # after a failure (the free endpoint throttles for ~20 min)
CRYPTO_TTL = 30
CRYPTO_RETRY = 30

# The free endpoint's terms require a visible credit with a link.
ATTRIBUTION = {
    "text": "Rates By Exchange Rate API",
    "url": "https://www.exchangerate-api.com",
}


class _Cache:
    """Last good rates for one source, plus retry bookkeeping."""

    def __init__(self) -> None:
        self.rates: dict[str, float] | None = None
        self.fetched_at: float = 0.0  # when we last fetched successfully
        self.source_updated: int | None = None  # source's own timestamp
        self.next_try: float = 0.0  # don't call the source before this
        self.error: str | None = None  # last refresh error, if any
        self.lock = asyncio.Lock()


_fx = _Cache()
_crypto = _Cache()


async def _fetch_fx(client: httpx.AsyncClient) -> tuple[dict[str, float], int | None]:
    """USD value of 1 unit of each supported fiat, and the source's update time."""
    resp = await client.get(FX_URL)
    resp.raise_for_status()
    data = resp.json()
    if data.get("result") != "success":
        raise RuntimeError("FX API returned an error response")
    usd_rates = data.get("rates", {})
    fiats: dict[str, float] = {"USD": 1.0}
    for code in SUPPORTED_FIATS:
        if code == "USD":
            continue
        try:
            per_usd = float(usd_rates.get(code))
        except (TypeError, ValueError):
            continue
        if per_usd > 0:
            # FX API returns "1 USD = per_usd units of currency". Invert to
            # "USD value per 1 unit of this currency".
            fiats[code] = 1.0 / per_usd
    updated = data.get("time_last_update_unix")
    return fiats, int(updated) if isinstance(updated, (int, float)) else None


async def _fetch_crypto(client: httpx.AsyncClient) -> dict[str, float]:
    """USD (USDT) price of 1 unit of each supported crypto."""
    tradeable = [c for c in SUPPORTED_CRYPTOS if c not in ("USDT", "USDC")]
    symbols_param = "[" + ",".join(f'"{c}USDT"' for c in tradeable) + "]"
    resp = await client.get(BINANCE_PRICE_URL, params={"symbols": symbols_param})
    resp.raise_for_status()
    cryptos: dict[str, float] = {"USDT": 1.0, "USDC": 1.0}
    for entry in resp.json():
        symbol = entry.get("symbol", "")
        base = symbol[:-4] if symbol.endswith("USDT") else symbol
        if base in SUPPORTED_CRYPTOS and base not in cryptos:
            cryptos[base] = float(entry["price"])
    return cryptos


async def _refresh(cache: _Cache, ttl: float, retry: float, fetch, name: str) -> None:
    """Refresh ``cache`` if it is older than ``ttl`` and a retry is allowed."""
    now = time.time()
    if cache.rates is not None and now - cache.fetched_at < ttl:
        return
    if now < cache.next_try:
        return
    async with cache.lock:
        now = time.time()
        if cache.rates is not None and now - cache.fetched_at < ttl:
            return  # another request refreshed it while we waited
        if now < cache.next_try:
            return
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                result = await fetch(client)
        except Exception as exc:  # noqa: BLE001 - any failure keeps old rates
            cache.error = f"{name} unavailable: {exc}"
            cache.next_try = now + retry
            logger.warning("converter: %s", cache.error)
            return
        if isinstance(result, tuple):
            cache.rates, cache.source_updated = result
        else:
            cache.rates, cache.source_updated = result, int(now)
        cache.fetched_at = now
        cache.next_try = 0.0
        cache.error = None


def _status(cache: _Cache, ttl: float) -> dict[str, Any]:
    now = time.time()
    return {
        "available": cache.rates is not None,
        "updatedAt": cache.source_updated,  # when the SOURCE last changed
        "fetchedAt": int(cache.fetched_at) if cache.rates is not None else None,
        "stale": cache.rates is not None and now - cache.fetched_at >= ttl,
        "error": cache.error,
    }


@router.get("/rates")
async def get_rates() -> dict:
    """Return combined fiat + crypto rates priced in USD per 1 unit.

    Response shape::

        {
          "base": "USD",
          "fiats":   {"USD": 1.0, "LKR": 0.00335, ...},   # USD value of 1 unit
          "cryptos": {"BTC": 60000.5, "USDT": 1.0, ...},    # USD value of 1 unit
          "updatedAt": 1730000000,                         # response time
          "fiat":   {"available", "updatedAt", "fetchedAt", "stale", "error"},
          "crypto": {"available", "updatedAt", "fetchedAt", "stale", "error"},
          "attribution": {"text", "url"}
        }

    Each source is served from its cache (see module docstring). A source
    that has never loaded is reported with ``available: false`` and only its
    fixed entries (USD, or USDT/USDC) are returned. 502 only when neither
    source has ever loaded.
    """
    await asyncio.gather(
        _refresh(_fx, FX_TTL, FX_RETRY, _fetch_fx, "Currency rates"),
        _refresh(_crypto, CRYPTO_TTL, CRYPTO_RETRY, _fetch_crypto, "Binance prices"),
    )
    if _fx.rates is None and _crypto.rates is None:
        raise HTTPException(
            status_code=502,
            detail=f"{_fx.error or 'Currency rates unavailable'}; "
            f"{_crypto.error or 'Binance prices unavailable'}",
        )
    return {
        "base": "USD",
        "fiats": dict(_fx.rates) if _fx.rates is not None else {"USD": 1.0},
        "cryptos": dict(_crypto.rates)
        if _crypto.rates is not None
        else {"USDT": 1.0, "USDC": 1.0},
        "updatedAt": int(time.time()),
        "fiat": _status(_fx, FX_TTL),
        "crypto": _status(_crypto, CRYPTO_TTL),
        "attribution": ATTRIBUTION,
    }


# Supported-currency listing for the frontend to render dropdowns without
# hardcoding the same list twice.
@router.get("/currencies")
async def get_currencies() -> dict:
    """Return the supported currency codes grouped by type."""
    return {"fiats": SUPPORTED_FIATS, "cryptos": SUPPORTED_CRYPTOS}
