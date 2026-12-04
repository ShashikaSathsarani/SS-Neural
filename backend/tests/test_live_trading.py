"""The paper bot trades live signals only (no backfilling of old signals)."""
from __future__ import annotations

from app.services.trade_manager import LIVE_WINDOW_CANDLES, is_live_signal

HOUR = 3600.0
NOW = 1_800_000_000.0  # fixed "now" for the tests


def _sig(entry_seconds_ago: float, with_close_time: bool = True) -> dict:
    entry = NOW - entry_seconds_ago          # the signal candle's close
    sig = {"time": entry - HOUR}              # its open time
    if with_close_time:
        sig["closeTime"] = entry
    return sig


def test_signal_that_just_closed_is_live():
    assert is_live_signal(_sig(60), now=NOW)


def test_signal_within_the_live_window_is_live():
    assert is_live_signal(_sig(LIVE_WINDOW_CANDLES * HOUR - 1), now=NOW)


def test_older_signal_is_not_traded():
    assert not is_live_signal(_sig(LIVE_WINDOW_CANDLES * HOUR + 1), now=NOW)
    assert not is_live_signal(_sig(5 * 24 * HOUR), now=NOW)  # days old: backfill


def test_signal_from_a_candle_that_has_not_closed_is_not_traded():
    assert not is_live_signal(_sig(-600), now=NOW)


def test_missing_close_time_falls_back_to_open_time_plus_interval():
    assert is_live_signal(_sig(60, with_close_time=False), now=NOW)
    assert not is_live_signal(_sig(3 * HOUR, with_close_time=False), now=NOW)
