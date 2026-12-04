"""Portfolio page logic: the bot's paper account and live-vs-backtest
matching (backend/app/services/portfolio.py)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import portfolio as pf  # noqa: E402


def _t(time, status, r, symbol="BTCUSDT", exit_time=None, direction="BUY"):
    return {
        "signal": {"time": float(time), "closeTime": float(time) + 3600, "symbol": symbol,
                   "direction": direction, "entry": 100.0, "stop": 90.0, "target": 120.0,
                   "confidence": 70.0},
        "status": status,
        "exitTime": float(exit_time if exit_time is not None else time + 7200),
        "exitPrice": 100.0,
        "rMultiple": r,
    }


def test_account_books_closed_trades_in_exit_order():
    trades = [
        _t(0, "TARGET", 2.0, exit_time=50_000),
        _t(3600, "STOP", -1.0, exit_time=20_000),
        _t(7200, "OPEN", 0.7),
    ]
    a = pf.account(trades)
    assert a["startEquity"] == 10_000.0
    assert a["balance"] == 10_000.0 * 0.98 * 1.04  # stop first, then target
    assert [p["time"] for p in a["equity"]] == [0.0, 20_000.0, 50_000.0]
    s = a["summary"]
    assert s["open"] == 1 and s["closed"] == 2 and s["winRate"] == 50.0


def test_account_with_no_trades():
    a = pf.account([])
    assert a["balance"] == 10_000.0 and a["summary"]["trades"] == 0


def _flat(n, price=100.0):
    return [{"time": float(i * 3600), "closeTime": float(i * 3600 + 3600), "open": price,
             "high": price, "low": price, "close": price, "volume": 1.0} for i in range(n)]


def test_compare_matches_missed_extra_and_mismatch(monkeypatch):
    bt_trades = [_t(36_000, "TARGET", 2.0), _t(72_000, "STOP", -1.0),
                 _t(108_000, "TIMEOUT", 0.3), _t(5_000, "TARGET", 2.0)]  # last is before window
    monkeypatch.setattr(pf, "analyze", lambda k, s, p: [])
    monkeypatch.setattr(pf, "backtest", lambda k, s: {"trades": bt_trades})
    live = [_t(36_000, "TARGET", 2.0),   # matched, same
            _t(108_000, "STOP", -1.0),   # matched, different outcome
            _t(144_000, "OPEN", 0.0)]    # extra (not in backtest)
    r = pf.compare_symbol("BTCUSDT", live, _flat(10), window_start=30_000)
    assert r["matched"] == 2
    assert [m["time"] for m in r["missed"]] == [72_000.0]  # bot never opened it
    assert [e["time"] for e in r["extra"]] == [144_000.0]
    assert len(r["outcomeMismatches"]) == 1
    mm = r["outcomeMismatches"][0]
    assert mm["live"]["status"] == "STOP" and mm["backtest"]["status"] == "TIMEOUT"
    assert r["backtest"]["trades"] == 3 and r["backtest"]["closed"] == 3
    assert r["live"]["open"] == 1 and r["live"]["closed"] == 2
    assert r["live"]["totalR"] == 1.0


def test_compare_total_adds_rows():
    rows = [
        {"backtest": {"trades": 2, "open": 0, "closed": 2, "winRate": 50.0, "totalR": 1.0},
         "live": {"trades": 1, "open": 0, "closed": 1, "winRate": 100.0, "totalR": 2.0},
         "matched": 1, "missed": [1], "extra": [], "outcomeMismatches": []},
        {"backtest": {"trades": 2, "open": 1, "closed": 1, "winRate": 0.0, "totalR": -1.0},
         "live": {"trades": 0, "open": 0, "closed": 0, "winRate": None, "totalR": 0.0},
         "matched": 0, "missed": [1, 2], "extra": [3], "outcomeMismatches": [4]},
    ]
    t = pf.compare_total(rows)
    assert t["backtest"]["closed"] == 3 and round(t["backtest"]["winRate"], 6) == round(100 / 3, 6)
    assert t["live"]["winRate"] == 100.0 and t["live"]["totalR"] == 2.0
    assert (t["matched"], t["missed"], t["extra"], t["outcomeMismatches"]) == (1, 3, 1, 1)
