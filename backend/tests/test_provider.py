from datetime import date, datetime

import pandas as pd
import pytest

from app.providers import akshare_provider
from app.providers.akshare_provider import _normalize_codes, latest_reporting_period


def test_latest_complete_reporting_period_boundaries():
    assert latest_reporting_period(date(2026, 1, 1)) == "20250930"
    assert latest_reporting_period(date(2026, 4, 30)) == "20250930"
    assert latest_reporting_period(date(2026, 5, 1)) == "20260331"
    assert latest_reporting_period(date(2026, 8, 31)) == "20260331"
    assert latest_reporting_period(date(2026, 9, 1)) == "20260630"
    assert latest_reporting_period(date(2026, 10, 31)) == "20260630"
    assert latest_reporting_period(date(2026, 11, 1)) == "20260930"
    assert latest_reporting_period(date(2026, 12, 31)) == "20260930"


def test_codes_are_padded_trimmed_and_deduplicated():
    frame = pd.DataFrame(
        [
            {"code": "1", "value": 10},
            {"code": " 600000 ", "value": 20},
            {"code": "1", "value": 30},
        ]
    )

    result = _normalize_codes(frame)

    assert result["code"].tolist() == ["600000", "000001"]
    assert result.loc[result["code"] == "000001", "value"].item() == 30


def test_recent_sessions_skip_weekend_and_preopen(monkeypatch):
    dates = tuple(date(2026, 11, day) for day in (25, 26, 27, 30))
    monkeypatch.setattr(akshare_provider, "_trading_calendar", lambda _: dates)
    friday_window = ("2026-11-25", "2026-11-26", "2026-11-27")
    assert akshare_provider._recent_trading_days(datetime(2026, 11, 29, 12), 3) == friday_window
    assert akshare_provider._recent_trading_days(datetime(2026, 11, 30, 9, 29), 3) == friday_window
    assert akshare_provider._recent_trading_days(datetime(2026, 11, 30, 9, 30), 3) == (
        "2026-11-26", "2026-11-27", "2026-11-30"
    )


def test_recent_money_flow_requires_every_requested_session(monkeypatch):
    sessions = ("2026-11-26", "2026-11-27", "2026-11-30")
    monkeypatch.setattr(akshare_provider, "_recent_trading_days", lambda *_: sessions)
    histories = {
        "600001": {sessions[0]: 150_000_000, sessions[1]: 110_000_000},
        "600002": {"2026-11-25": 150_000_000, sessions[0]: 200_000_000, sessions[2]: 300_000_000},
        "600003": dict(zip(sessions, [150_000_000, float("nan"), 200_000_000])),
    }
    requested = []

    def fetch_daily(code):
        requested.append(code)
        if code == "002407":
            raise akshare_provider.DailyMoneyFlowUnavailable(code)
        return histories[code]

    monkeypatch.setattr(akshare_provider, "_fetch_daily_money_flow", fetch_daily)
    snapshot = pd.DataFrame([
        {"f12": "600001", "f62": 200_000_000, "f124": pd.Timestamp("2026-11-30T03:00Z").timestamp()},
        {"f12": "600002", "f62": 120_000_000, "f124": pd.Timestamp("2026-11-27T07:00Z").timestamp()},
        {"f12": "600003", "f62": 120_000_000, "f124": pd.Timestamp("2026-11-30T03:00Z").timestamp()},
        {"f12": "002407", "f62": 150_000_000, "f124": pd.Timestamp("2026-11-30T03:00Z").timestamp()},
        {"f12": "600004", "f62": 100_000_000, "f124": pd.Timestamp("2026-11-30T03:00Z").timestamp()},
    ])
    provider = akshare_provider.AkShareProvider()
    monkeypatch.setattr(provider, "_get_realtime_snapshot", lambda: snapshot)
    result = provider.get_recent_money_flow(["002407", *histories, "600004"], 3, 100_000_000)
    assert result.to_dict(orient="records") == [
        {"code": "600001", "net_inflow_cny": 200_000_000, "min_daily_inflow_cny": 110_000_000}
    ]
    assert set(requested) == {"002407", "600001", "600003"}
    with pytest.raises(akshare_provider.DailyMoneyFlowUnavailable, match="均请求失败"):
        provider.get_recent_money_flow(["002407"], 3, 100_000_000)
