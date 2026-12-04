"""FastAPI application entrypoint for the SS Neural backend.

Wires up CORS (Vite dev/preview origins), REST routers and the WebSocket relay,
opens the PostgreSQL connection pool on startup, requires a signed-in user on
every data route (see app/services/auth.py), and tears down the pool, the
shared Binance HTTP client + upstream sockets on shutdown.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import analytics, auth as auth_api, bot, converter, market, ml, outcomes, portfolio, signals, trades
from .config import settings
from .db import close_pool, open_pool
from .services import auth, user_store
from .services import ml as ml_service
from .services import ml_evaluator
from .services.binance import binance
from .services.trade_manager import start_trade_manager, stop_trade_manager
from .ws.broadcaster import hub
from .ws.broadcaster import router as ws_router

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Connect to PostgreSQL first: both background jobs create their tables
    # on start. Fails fast with a clear message if the database is down or
    # DATABASE_URL in backend/.env is wrong.
    open_pool()
    # Refuse to start without a proper JWT_SECRET, then make sure the users
    # table exists.
    auth.check_config()
    user_store.init_db()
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
        close_pool()


# In production the interactive API docs (/docs, /redoc, /openapi.json) are
# turned off: they would list every endpoint to anyone on the internet.
_docs = not settings.production
app = FastAPI(
    title="SS Neural Backend",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Sign-up / login / logout / me — open (they are how you get a session).
app.include_router(auth_api.router)

# Every data route requires a signed-in user. All users see the same data;
# accounts only control access.
_signed_in = [Depends(auth.require_user)]
app.include_router(market.router, dependencies=_signed_in)
app.include_router(signals.router, dependencies=_signed_in)
app.include_router(analytics.router, dependencies=_signed_in)
app.include_router(outcomes.router, dependencies=_signed_in)
app.include_router(converter.router, dependencies=_signed_in)
app.include_router(trades.router, dependencies=_signed_in)
app.include_router(portfolio.router, dependencies=_signed_in)
app.include_router(bot.router, dependencies=_signed_in)
app.include_router(ml.router, dependencies=_signed_in)
# The WebSocket checks the session cookie itself (see ws/broadcaster.py).
app.include_router(ws_router)


@app.get("/")
async def root():
    return {"name": "SS Neural Backend", "status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
