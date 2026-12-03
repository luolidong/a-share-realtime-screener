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
    sessions = ("2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27")
    monkeypatch.setattr(akshare_provider, "_recent_trading_days", lambda *_: sessions)
    histories = {
        "600001": dict(zip(sessions[1:], [150_000_000, 110_000_000, 200_000_000])),
        "600002": {sessions[0]: 150_000_000, sessions[1]: 200_000_000, sessions[3]: 300_000_000},
        "600003": dict(zip(sessions[1:], [150_000_000, float("nan"), 200_000_000])),
    }

    def fetch_daily(code, limit):
        assert limit == 4
        if code == "002407":
            raise akshare_provider.DailyMoneyFlowUnavailable(code)
        return histories[code]

    monkeypatch.setattr(akshare_provider, "_fetch_daily_money_flow", fetch_daily)
    provider = akshare_provider.AkShareProvider()
    result = provider.get_recent_money_flow(["002407", *histories], 3, 100_000_000)
    assert result.to_dict(orient="records") == [
        {"code": "600001", "net_inflow_cny": 200_000_000, "min_daily_inflow_cny": 110_000_000,
         "net_inflow_date": "2026-11-27", "daily_net_inflows": [
             {"date": "2026-11-25", "net_inflow_cny": 150_000_000},
             {"date": "2026-11-26", "net_inflow_cny": 110_000_000},
             {"date": "2026-11-27", "net_inflow_cny": 200_000_000},
         ]}
    ]
    with pytest.raises(akshare_provider.DailyMoneyFlowUnavailable, match="请求失败"):
        provider.get_recent_money_flow(["002407"], 3, 100_000_000)


def test_recent_money_flow_waits_for_latest_sina_publication(monkeypatch):
    today = datetime.now(akshare_provider.SHANGHAI).date().isoformat()
    prior = ("2020-05-06", "2020-05-07", "2020-05-08")
    monkeypatch.setattr(akshare_provider, "_recent_trading_days", lambda *_: (*prior, today))
    monkeypatch.setattr(akshare_provider, "_fetch_daily_money_flow", lambda *_: dict.fromkeys(prior, 150_000_000))
    result = akshare_provider.AkShareProvider().get_recent_money_flow(["600001"], 3, 100_000_000)
    assert result["net_inflow_date"].tolist() == [prior[-1]]


def test_realtime_money_flow_uses_snapshot_date_in_shanghai(monkeypatch):
    provider = akshare_provider.AkShareProvider()
    snapshot = pd.DataFrame([
        {"f12": "000001", "f62": 120_000_000, "f124": pd.Timestamp("2026-11-26T17:00Z").timestamp()},
        {"f12": "000002", "f62": 150_000_000, "f124": None},
    ])
    monkeypatch.setattr(provider, "_get_realtime_snapshot", lambda: snapshot)
    assert provider.get_realtime_money_flow()["net_inflow_date"].tolist() == ["2026-11-27", None]
