"""WebSocket relay: multiplexed Binance combined-stream -> frontend clients.

Endpoint: ``/ws?streams=kline:btcusdt:1h,ticker:btcusdt,depth:btcusdt:20``

The frontend stream spec is mapped to Binance combined-stream names:
  - ``kline:<sym>:<interval>``  -> ``<sym>@kline_<interval>``
  - ``ticker:<sym>``            -> ``<sym>@ticker``
  - ``depth:<sym>:<limit>``     -> ``<sym>@depth<limit>@100ms``

A single upstream Binance socket is opened per distinct ``streams`` query and
shared (refcounted) by every frontend client using that same query. Each
upstream message is relayed to all connected clients as::

    {"stream": "kline"|"ticker"|"depth", "symbol": "BTCUSDT", "data": {...}}

The Binance ``data`` payload is passed through unchanged. Reconnection uses an
exponential-ish backoff (1s, 2s, 5s, 15s cap).
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Dict, Set, Tuple

import websockets
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..config import settings
from ..services import auth

logger = logging.getLogger("ss-neural.ws")

router = APIRouter()

BACKOFF_STEPS = [1, 2, 5, 15]


def parse_streams(streams_param: str) -> tuple[list[str], dict[str, tuple[str, str]]]:
    """Parse the frontend ``streams`` query into Binance stream names + a mapping.

    Returns ``(binance_names, mapping)`` where ``mapping[binance_name] =
    (kind, symbol_upper)`` is used to relabel upstream messages for clients.
    """
    specs = [s.strip() for s in streams_param.split(",") if s.strip()]
    binance_names: list[str] = []
    mapping: dict[str, tuple[str, str]] = {}
    for spec in specs:
        parts = spec.split(":")
        kind = parts[0].lower()
        symbol = parts[1].lower() if len(parts) > 1 else ""
        if kind == "kline":
            interval = parts[2] if len(parts) > 2 else "1h"
            name = f"{symbol}@kline_{interval}"
        elif kind == "ticker":
            name = f"{symbol}@ticker"
        elif kind == "depth":
            depth = parts[2] if len(parts) > 2 else "20"
            name = f"{symbol}@depth{depth}@100ms"
        else:
            continue
        if not symbol:
            continue
        binance_names.append(name)
        mapping[name] = (kind, symbol.upper())
    return binance_names, mapping


class Upstream:
    """One upstream Binance combined-stream connection shared by N clients."""

    def __init__(self, streams_param: str) -> None:
        self.streams_param = streams_param
        self.binance_names, self.mapping = parse_streams(streams_param)
        joined = "/".join(self.binance_names)
        self.url = f"{settings.binance_ws_base}?streams={joined}"
        self.clients: Set[WebSocket] = set()
        self._task: asyncio.Task | None = None
        self._stopped = False

    async def start(self) -> None:
        if self._task is None or self._task.done():
            self._stopped = False
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self._stopped = True
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
        self._task = None

    async def _run(self) -> None:
        backoff_idx = 0
        while not self._stopped:
            try:
                async with websockets.connect(
                    self.url, ping_interval=20, close_timeout=10
                ) as ws:
                    backoff_idx = 0
                    async for raw in ws:
                        await self._relay(raw)
            except asyncio.CancelledError:
                break
            except Exception as exc:  # network drop / Binance close
                logger.warning("upstream disconnected: %s", exc)
            if self._stopped:
                break
            delay = BACKOFF_STEPS[min(backoff_idx, len(BACKOFF_STEPS) - 1)]
            backoff_idx += 1
            await asyncio.sleep(delay)

    async def _relay(self, raw: str) -> None:
        try:
            msg = json.loads(raw)
        except Exception:
            return
        upstream_stream = msg.get("stream")
        data = msg.get("data")
        kind, symbol = self.mapping.get(upstream_stream, (None, None))
        if kind is None:
            return
        payload = json.dumps({"stream": kind, "symbol": symbol, "data": data})
        dead: list[WebSocket] = []
        for client in list(self.clients):
            try:
                await client.send_text(payload)
            except Exception:
                dead.append(client)
        for d in dead:
            self.clients.discard(d)


class Hub:
    """Manages one :class:`Upstream` per distinct ``streams`` query (refcounted)."""

    def __init__(self) -> None:
        self.upstreams: Dict[str, Upstream] = {}

    async def join(self, streams_param: str, client: WebSocket) -> Upstream:
        up = self.upstreams.get(streams_param)
        if up is None:
            up = Upstream(streams_param)
            self.upstreams[streams_param] = up
        up.clients.add(client)
        await up.start()
        return up

    async def leave(self, streams_param: str, client: WebSocket) -> None:
        up = self.upstreams.get(streams_param)
        if up is None:
            return
        up.clients.discard(client)
        if not up.clients:
            await up.stop()
            self.upstreams.pop(streams_param, None)


hub = Hub()


@router.websocket("/ws")
async def ws_endpoint(websocket: WebSocket) -> None:
    # Same login as the REST API: the browser sends the ssn_session cookie
    # with the WebSocket handshake. 1008 = policy violation (not signed in).
    if auth.websocket_user(websocket) is None:
        await websocket.close(code=1008)
        return
    streams_param = websocket.query_params.get("streams", "")
    if not streams_param:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    await hub.join(streams_param, websocket)
    try:
        # Keep the socket open; client -> server traffic is ignored (we only
        # relay upstream). Reading lets us detect client disconnect cleanly.
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await hub.leave(streams_param, websocket)
