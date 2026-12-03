from __future__ import annotations

import pandas as pd

from .models import ScreeningRules
from .providers.base import StockDataProvider


REQUIRED_COLUMNS = {
    "code",
    "name",
    "price",
    "pct_change",
    "turnover_rate",
    "net_profit_yoy",
    "revenue_yoy",
}


def screen_stocks(provider: StockDataProvider, rules: ScreeningRules) -> pd.DataFrame:
    quotes = provider.get_realtime_quotes()
    financials = provider.get_financial_growth()

    df = quotes.merge(financials, on="code", how="inner")

    missing = REQUIRED_COLUMNS.difference(df.columns)
    if missing:
        raise ValueError(f"provider data missing columns: {sorted(missing)}")

    numeric_cols = [
        "price",
        "pct_change",
        "turnover_rate",
        "net_profit_yoy",
        "revenue_yoy",
    ]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    matched = df[
        df["turnover_rate"].between(rules.turnover_min, rules.turnover_max, inclusive="both")
        & (df["net_profit_yoy"] >= rules.net_profit_yoy_min)
        & (df["revenue_yoy"] >= rules.revenue_yoy_min)
    ].copy()

    if matched.empty:
        return matched.assign(net_inflow_cny=pd.Series(dtype=float)).reset_index(drop=True)

    if rules.net_inflow_days == 1:
        flows = provider.get_realtime_money_flow()
        threshold_column = "net_inflow_cny"
    else:
        flows = provider.get_recent_money_flow(matched["code"].tolist(), rules.net_inflow_days, rules.net_inflow_min_cny)
        threshold_column = "min_daily_inflow_cny"

    flows = flows.copy()
    flows["net_inflow_cny"] = pd.to_numeric(flows["net_inflow_cny"], errors="coerce")
    result_columns = ["code", "net_inflow_cny"]
    result_columns.extend(column for column in ("net_inflow_date", "daily_net_inflows") if column in flows)
    eligible = flows.loc[flows[threshold_column] > rules.net_inflow_min_cny, result_columns]
    matched = matched.merge(eligible, on="code", how="inner")
    return matched.sort_values(["net_inflow_cny", "turnover_rate"], ascending=[False, False]).reset_index(drop=True)
