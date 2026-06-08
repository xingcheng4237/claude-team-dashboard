"""Per-key monthly budget quotas.

Budgets are stored in settings as key_budgets: {api_key_id_prefix: limit_usd}.
check_key_budgets() returns alert dicts for keys at 70%+ of their limit.
"""
from __future__ import annotations

from typing import Any

import pandas as pd


def load_key_budgets(settings: dict | None = None) -> dict[str, float]:
    """Return {api_key_id_prefix: limit_usd} from settings."""
    if settings is None:
        from lib.settings import load_settings
        settings = load_settings()
    raw = settings.get("key_budgets", {})
    return {str(k): float(v) for k, v in raw.items() if v}


def check_key_budgets(
    by_key_df: pd.DataFrame,
    budgets: dict[str, float],
    warn_pct: float = 70.0,
    critical_pct: float = 90.0,
) -> list[dict[str, Any]]:
    """Compare per-key spend against monthly limits.

    Returns alert dicts for keys that have crossed warn_pct%.
    Each dict: {key_id, limit_usd, spent_usd, pct, level}
    level is 'warn' (>=warn_pct, <critical_pct), 'critical' (>=critical_pct, <100), or 'over' (>=100).
    """
    if by_key_df.empty or not budgets:
        return []

    if "cost_usd_est" in by_key_df.columns:
        cost_col = "cost_usd_est"
    elif "cost_usd" in by_key_df.columns:
        cost_col = "cost_usd"
    else:
        return []

    alerts = []
    for key_prefix, limit in budgets.items():
        if limit <= 0:
            continue
        mask = by_key_df["api_key_id"].astype(str).str.startswith(str(key_prefix))
        matched = by_key_df[mask]
        if matched.empty:
            continue
        spent = float(matched[cost_col].dropna().sum())
        if spent <= 0:
            continue
        pct = (spent / limit) * 100.0
        if pct >= 100.0:
            level = "over"
        elif pct >= critical_pct:
            level = "critical"
        elif pct >= warn_pct:
            level = "warn"
        else:
            continue
        alerts.append({
            "key_id": key_prefix,
            "limit_usd": limit,
            "spent_usd": spent,
            "pct": pct,
            "level": level,
        })

    return sorted(alerts, key=lambda a: a["pct"], reverse=True)


def format_quota_alerts(alerts: list[dict]) -> str:
    """Plain-text summary of quota alerts for Slack or email."""
    if not alerts:
        return ""
    lines = ["Budget quota alerts:"]
    for a in alerts:
        if a["level"] == "over":
            icon = "🔴"
        elif a["level"] == "critical":
            icon = "🟠"
        else:
            icon = "🟡"
        lines.append(
            f"  {icon} {a['key_id']}: ${a['spent_usd']:,.2f} / ${a['limit_usd']:,.2f}"
            f" ({a['pct']:.0f}%)"
        )
    return "\n".join(lines)
