"""Model efficiency recommendations from usage patterns.

Three heuristics:
  model_downgrade  — Sonnet/Opus key with avg output <200 tokens → Haiku likely sufficient
  cache_adoption   — cache-capable model with <10% cache reads → missed savings
  inactive_key     — no activity in last 14 days of the period → consider revoking
"""
from __future__ import annotations

from typing import Any

import pandas as pd

_DOWNGRADE_OUTPUT_THRESHOLD = 200  # avg output tokens; below this Haiku is usually fine
_HAIKU_TARGET = "claude-haiku-4-5"
_MIN_SAVINGS = 0.10              # skip recs with <$0.10 estimated savings
_INACTIVE_DAYS = 14


def generate_recommendations(
    usage_df: pd.DataFrame,
    pricing: dict,
) -> list[dict[str, Any]]:
    """Return list of recommendation dicts with keys:
    {type, key_id, model, title, detail, estimated_savings_usd}.
    Sorted by estimated_savings_usd descending within each type.
    """
    if usage_df.empty:
        return []
    recs: list[dict] = []
    recs.extend(_check_model_downgrade(usage_df, pricing))
    recs.extend(_check_cache_adoption(usage_df, pricing))
    recs.extend(_check_inactive_keys(usage_df))
    return recs


def _check_model_downgrade(usage_df: pd.DataFrame, pricing: dict) -> list[dict]:
    from lib.pricing import resolve_model

    if "model" not in usage_df.columns or "api_key_id" not in usage_df.columns:
        return []

    haiku_rates = pricing.get(_HAIKU_TARGET, {})
    if not haiku_rates:
        return []

    recs = []
    for (key_id, model), grp in usage_df.groupby(["api_key_id", "model"]):
        canonical = resolve_model(model) or ""
        if not any(s in canonical for s in ("sonnet", "opus")):
            continue
        n_rows = len(grp)
        total_output = int(grp["output_tokens"].sum()) if "output_tokens" in grp.columns else 0
        avg_output = total_output / n_rows if n_rows > 0 else 0
        if avg_output >= _DOWNGRADE_OUTPUT_THRESHOLD:
            continue

        current_rates = pricing.get(canonical, {})
        if not current_rates:
            continue
        total_input = int(grp["input_tokens"].sum()) if "input_tokens" in grp.columns else 0
        current_cost = (
            total_input * current_rates.get("input_tokens", 0) +
            total_output * current_rates.get("output_tokens", 0)
        ) / 1_000_000
        haiku_cost = (
            total_input * haiku_rates.get("input_tokens", 0) +
            total_output * haiku_rates.get("output_tokens", 0)
        ) / 1_000_000
        savings = current_cost - haiku_cost
        if savings < _MIN_SAVINGS:
            continue

        recs.append({
            "type": "model_downgrade",
            "key_id": str(key_id),
            "model": model,
            "title": f"Downgrade {str(key_id)[:24]} from {canonical} → {_HAIKU_TARGET}",
            "detail": (
                f"Avg output is {avg_output:.0f} tokens — short responses rarely "
                f"need Sonnet/Opus capability."
            ),
            "estimated_savings_usd": round(savings, 2),
        })
    return sorted(recs, key=lambda r: r["estimated_savings_usd"], reverse=True)


def _check_cache_adoption(usage_df: pd.DataFrame, pricing: dict) -> list[dict]:
    from lib.pricing import resolve_model

    cache_capable = {m for m, r in pricing.items() if r.get("cache_read_input_tokens", 0) > 0}
    if "api_key_id" not in usage_df.columns or "model" not in usage_df.columns:
        return []
    has_reads = "cache_read_input_tokens" in usage_df.columns

    recs = []
    for (key_id, model), grp in usage_df.groupby(["api_key_id", "model"]):
        canonical = resolve_model(model)
        if canonical not in cache_capable:
            continue
        input_tokens = int(grp["input_tokens"].sum()) if "input_tokens" in grp.columns else 0
        if input_tokens < 10_000:
            continue
        reads = int(grp["cache_read_input_tokens"].sum()) if has_reads else 0
        if reads > input_tokens * 0.10:
            continue
        rates = pricing.get(canonical, {})
        missed = (
            input_tokens * 0.5 *
            (rates.get("input_tokens", 0) - rates.get("cache_read_input_tokens", 0))
        ) / 1_000_000
        if missed < _MIN_SAVINGS:
            continue
        recs.append({
            "type": "cache_adoption",
            "key_id": str(key_id),
            "model": model,
            "title": f"Enable prompt caching for {str(key_id)[:24]}",
            "detail": (
                f"Using {canonical} with <10% cache reads. "
                f"At 50% hit rate, saves ~${missed:.2f}."
            ),
            "estimated_savings_usd": round(missed, 2),
        })
    return sorted(recs, key=lambda r: r["estimated_savings_usd"], reverse=True)


def _check_inactive_keys(usage_df: pd.DataFrame) -> list[dict]:
    if "api_key_id" not in usage_df.columns or "timestamp" not in usage_df.columns:
        return []
    period_end = usage_df["timestamp"].max()
    if pd.isna(period_end):
        return []
    cutoff = period_end - pd.Timedelta(days=_INACTIVE_DAYS)
    recent_keys = set(usage_df[usage_df["timestamp"] >= cutoff]["api_key_id"].unique())
    all_keys = usage_df["api_key_id"].unique()
    return [
        {
            "type": "inactive_key",
            "key_id": str(k),
            "model": "",
            "title": f"Key {str(k)[:24]} inactive {_INACTIVE_DAYS}+ days",
            "detail": (
                f"No API calls in the last {_INACTIVE_DAYS} days — "
                f"consider revoking to reduce attack surface."
            ),
            "estimated_savings_usd": 0.0,
        }
        for k in all_keys if k not in recent_keys
    ]
