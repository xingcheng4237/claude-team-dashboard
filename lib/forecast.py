"""Cost forecasting using linear regression on daily spend history."""
from __future__ import annotations

from datetime import timedelta

import numpy as np
import pandas as pd


def forecast_daily_cost(daily_df: pd.DataFrame, horizon_days: int = 30) -> pd.DataFrame:
    """Linear-regression forecast on daily cost.

    Returns a combined DataFrame with columns:
      date, cost_usd, is_forecast, ci_lower, ci_upper

    Historical rows have is_forecast=False and ci_lower==ci_upper==cost_usd.
    Returns empty DataFrame when there is insufficient data (< 3 points).
    """
    if daily_df.empty or "cost_usd" not in daily_df.columns or len(daily_df) < 3:
        return pd.DataFrame()

    df = daily_df[["date", "cost_usd"]].dropna().sort_values("date").copy()
    if len(df) < 3:
        return pd.DataFrame()

    df["_x"] = np.arange(len(df), dtype=float)
    slope, intercept = np.polyfit(df["_x"], df["cost_usd"], 1)

    # Residual std for ±1.5σ confidence interval
    fitted = slope * df["_x"] + intercept
    residual_std = float((df["cost_usd"] - fitted).std(ddof=2))

    last_x = float(df["_x"].max())
    last_date = df["date"].max()
    if hasattr(last_date, "date"):
        last_date = last_date.date()

    future_xs = np.arange(last_x + 1, last_x + 1 + horizon_days)
    future_costs = np.maximum(0, slope * future_xs + intercept)

    forecast_df = pd.DataFrame({
        "date": [last_date + timedelta(days=int(i + 1)) for i in range(horizon_days)],
        "cost_usd": future_costs,
        "is_forecast": True,
        "ci_lower": np.maximum(0, future_costs - 1.5 * residual_std),
        "ci_upper": future_costs + 1.5 * residual_std,
    })

    hist_df = df[["date", "cost_usd"]].copy()
    hist_df["date"] = hist_df["date"].apply(lambda d: d.date() if hasattr(d, "date") else d)
    hist_df["is_forecast"] = False
    hist_df["ci_lower"] = hist_df["cost_usd"]
    hist_df["ci_upper"] = hist_df["cost_usd"]

    return pd.concat([hist_df, forecast_df], ignore_index=True)
