"""Spend anomaly detection using rolling z-score on daily cost_usd.

Algorithm
---------
For each calendar day D that has at least `window` preceding days of data:
  1. Compute the trailing `window`-day mean and std of cost_usd (excluding D).
  2. Flag D as anomalous if:
       cost_usd[D] > mean + sigma * std   AND
       cost_usd[D] > threshold_usd

When std == 0 (all prior days identical), we fall back to requiring
cost_usd[D] > mean (i.e. any increase triggers).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import date
from typing import Sequence
import pandas as pd


@dataclass
class AnomalyEvent:
    date: date
    cost_usd: float
    rolling_mean: float
    rolling_std: float
    z_score: float       # (cost_usd - mean) / std; inf when std == 0
    threshold_usd: float


def detect_anomalies(
    daily_df: pd.DataFrame,
    window: int = 7,
    sigma: float = 2.0,
    threshold_usd: float = 0.0,
) -> list[AnomalyEvent]:
    """Return anomaly events from a daily_df with columns [date, cost_usd].

    Requires at least `window + 1` rows to produce any results.
    """
    if daily_df.empty or "cost_usd" not in daily_df.columns or "date" not in daily_df.columns:
        return []

    df = daily_df.sort_values("date").reset_index(drop=True)
    events: list[AnomalyEvent] = []

    for i in range(window, len(df)):
        window_costs = df.loc[i - window : i - 1, "cost_usd"]
        mean = float(window_costs.mean())
        std = float(window_costs.std(ddof=1)) if len(window_costs) > 1 else 0.0
        cost = float(df.loc[i, "cost_usd"])

        if std > 0:
            z = (cost - mean) / std
            flagged = z > sigma
        else:
            z = 99.0 if cost > mean else 0.0
            flagged = cost > mean

        if flagged and cost > threshold_usd:
            events.append(AnomalyEvent(
                date=df.loc[i, "date"],
                cost_usd=cost,
                rolling_mean=mean,
                rolling_std=std,
                z_score=z,
                threshold_usd=threshold_usd,
            ))

    return events


def detect_anomalies_by_group(
    usage_df: pd.DataFrame,
    pricing: dict,
    window: int = 7,
    sigma: float = 2.0,
    threshold_usd: float = 0.0,
) -> pd.DataFrame:
    """Run rolling z-score anomaly detection per api_key_id using imputed cost.

    Returns columns: [api_key_id, date, cost_usd_est, rolling_mean, rolling_std, z_score].
    Only keys with at least window+1 days of data produce results.
    """
    from lib.pricing import compute_row_cost

    if usage_df.empty or "api_key_id" not in usage_df.columns or "timestamp" not in usage_df.columns:
        return pd.DataFrame()

    df = usage_df.copy()
    if not pd.api.types.is_datetime64_any_dtype(df["timestamp"]):
        df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df["_cost"] = df.apply(lambda r: compute_row_cost(r, pricing) or 0.0, axis=1)
    daily_by_key = (
        df.groupby(["api_key_id", df["timestamp"].dt.date])["_cost"]
        .sum()
        .reset_index()
    )
    daily_by_key.columns = ["api_key_id", "date", "cost_usd_est"]

    rows = []
    for key_id, group in daily_by_key.groupby("api_key_id"):
        key_daily = group[["date", "cost_usd_est"]].rename(columns={"cost_usd_est": "cost_usd"})
        for event in detect_anomalies(key_daily, window=window, sigma=sigma, threshold_usd=threshold_usd):
            rows.append({
                "api_key_id":   key_id,
                "date":         event.date,
                "cost_usd_est": event.cost_usd,
                "rolling_mean": event.rolling_mean,
                "rolling_std":  event.rolling_std,
                "z_score":      event.z_score,
            })

    if not rows:
        return pd.DataFrame(columns=["api_key_id", "date", "cost_usd_est", "rolling_mean", "rolling_std", "z_score"])
    return pd.DataFrame(rows).sort_values(["date", "api_key_id"]).reset_index(drop=True)


def anomalies_to_df(events: Sequence[AnomalyEvent]) -> pd.DataFrame:
    """Convert a list of AnomalyEvent to a DataFrame for display/export."""
    if not events:
        return pd.DataFrame(columns=["date", "cost_usd", "rolling_mean", "rolling_std", "z_score", "threshold_usd"])
    return pd.DataFrame([asdict(e) for e in events])
