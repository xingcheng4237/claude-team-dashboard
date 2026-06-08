"""Custom threshold-based alert rules evaluated on each digest run."""
from __future__ import annotations

from typing import Any

import pandas as pd


_OPS = {
    "gt": lambda v, t: v > t,
    "gte": lambda v, t: v >= t,
    "lt": lambda v, t: v < t,
    "lte": lambda v, t: v <= t,
}


def _metric_value(metric: str, daily: pd.DataFrame, by_key: pd.DataFrame) -> float | None:
    if metric == "daily_spend":
        if daily.empty or "cost_usd" not in daily.columns:
            return None
        return float(daily["cost_usd"].iloc[-1])
    if metric == "key_spend":
        if by_key.empty:
            return None
        col = "cost_usd_est" if "cost_usd_est" in by_key.columns else "cost_usd" if "cost_usd" in by_key.columns else None
        if col is None:
            return None
        return float(by_key[col].dropna().max())
    if metric == "total_tokens":
        if daily.empty or "total_tokens" not in daily.columns:
            return None
        return float(daily["total_tokens"].sum())
    return None


def evaluate_rules(
    daily: pd.DataFrame,
    by_key: pd.DataFrame,
    rules: list[dict],
) -> list[dict[str, Any]]:
    """Evaluate custom alert rules; return triggered alerts.

    Each triggered alert: {description, metric, value, threshold, op}
    """
    triggered = []
    for rule in rules:
        metric = rule.get("metric", "")
        op = rule.get("op", "gt")
        threshold = float(rule.get("threshold", 0))
        description = rule.get("description") or metric

        value = _metric_value(metric, daily, by_key)
        if value is None:
            continue

        compare = _OPS.get(op)
        if compare and compare(value, threshold):
            triggered.append({
                "description": description,
                "metric": metric,
                "value": value,
                "threshold": threshold,
                "op": op,
            })

    return triggered


def format_rule_alerts(alerts: list[dict]) -> str:
    """Plain-text summary for Slack or email."""
    if not alerts:
        return ""
    lines = ["Custom alert rules triggered:"]
    for a in alerts:
        lines.append(
            f"  ⚠️ {a['description']}"
            f" ({a['metric']} {a['op']} {a['threshold']:g}, actual: {a['value']:,.2f})"
        )
    return "\n".join(lines)
