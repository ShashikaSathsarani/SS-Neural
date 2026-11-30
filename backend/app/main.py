"""FastAPI application entrypoint for the SS Neural backend.

Wires up CORS (Vite dev/preview origins), REST routers and the WebSocket relay,
and tears down the shared Binance HTTP client + upstream sockets on shutdown.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import analytics, converter, market, ml, outcomes, signals, trades
from .config import settings
from .services import ml as ml_service
from .services import ml_evaluator
from .services.binance import binance
from .services.trade_manager import start_trade_manager, stop_trade_manager
from .ws.broadcaster import hub
from .ws.broadcaster import router as ws_router

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Start the paper-trading background bot
    start_trade_manager()
    # Log ML predictions, check them against the next candle, trim old logs
    ml_evaluator.start()
    try:
        yield
    finally:
        await stop_trade_manager()
        await ml_evaluator.stop()
        await binance.close()
        await ml_service.close()
        for up in list(hub.upstreams.values()):
            await up.stop()
        hub.upstreams.clear()


app = FastAPI(title="SS Neural Backend", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(market.router)
app.include_router(signals.router)
app.include_router(analytics.router)
app.include_router(outcomes.router)
app.include_router(converter.router)
app.include_router(trades.router)
app.include_router(ml.router)
app.include_router(ws_router)


@app.get("/")
async def root():
    return {"name": "SS Neural Backend", "status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
