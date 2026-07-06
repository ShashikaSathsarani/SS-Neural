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
"""

from __future__ import annotations

import asyncio
import time

import httpx
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/converter", tags=["converter"])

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


@router.get("/rates")
async def get_rates() -> dict:
    """Return combined fiat + crypto rates priced in USD per 1 unit.

    Response shape::

        {
          "base": "USD",
          "fiats":   {"USD": 1.0, "LKR": 0.00335, ...},   # USD value of 1 unit
          "cryptos": {"BTC": 60000.5, "USDT": 1.0, ...},    # USD value of 1 unit
          "updatedAt": 1730000000
        }

    A failed FX or Binance call returns a 502 with a human-readable
    message; partial success (Binance down but FX ok, or vice versa) is
    NOT silently mixed — the endpoint is all-or-nothing so the converter
    UI never shows stale half-data.
    """
    tradeable = [c for c in SUPPORTED_CRYPTOS if c not in ("USDT", "USDC")]
    symbols_param = "[" + ",".join(f'"{c}USDT"' for c in tradeable) + "]"

    async with httpx.AsyncClient(timeout=10.0) as client:
        fiat_task = client.get(FX_URL)
        crypto_task = client.get(BINANCE_PRICE_URL, params={"symbols": symbols_param})
        fiat_resp, crypto_resp = await asyncio.gather(fiat_task, crypto_task)

    # ---- Fiat rates (open.er-api.com) ----
    try:
        fiat_resp.raise_for_status()
        fiat_data = fiat_resp.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"FX API error: {exc}")
    if fiat_data.get("result") != "success":
        raise HTTPException(status_code=502, detail="FX API returned an error response")

    usd_rates = fiat_data.get("rates", {})
    fiats: dict[str, float] = {"USD": 1.0}
    for code in SUPPORTED_FIATS:
        if code == "USD":
            continue
        per_usd = usd_rates.get(code)
        if per_usd is None:
            continue
        try:
            per_usd = float(per_usd)
        except (TypeError, ValueError):
            continue
        if per_usd > 0:
            # FX API returns "1 USD = per_usd units of currency". Invert to
            # "USD value per 1 unit of this currency".
            fiats[code] = 1.0 / per_usd

    # ---- Crypto rates (Binance spot prices) ----
    cryptos: dict[str, float] = {"USDT": 1.0, "USDC": 1.0}
    try:
        crypto_resp.raise_for_status()
        for entry in crypto_resp.json():
            symbol = entry.get("symbol", "")
            base = symbol.replace("USDT", "")
            if base in SUPPORTED_CRYPTOS and base not in cryptos:
                cryptos[base] = float(entry["price"])
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Binance error: {exc}")

    return {
        "base": "USD",
        "fiats": fiats,
        "cryptos": cryptos,
        "updatedAt": int(time.time()),
    }


# Supported-currency listing for the frontend to render dropdowns without
# hardcoding the same list twice.
@router.get("/currencies")
async def get_currencies() -> dict:
    """Return the supported currency codes grouped by type."""
    return {"fiats": SUPPORTED_FIATS, "cryptos": SUPPORTED_CRYPTOS}
