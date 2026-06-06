"""Per-model Anthropic API pricing for cost imputation.

Source: https://platform.claude.com/docs/en/about-claude/pricing
Field names mirror the Admin usage report columns so the dict composes
directly with fetch_usage() output.

Maintenance: update PRICING_USD_PER_M_TOKENS when Anthropic publishes new
pricing. Trigger: pricing page changes OR the reconciliation banner drift
exceeds 1.5% for 3 consecutive days.

Cache notes
-----------
- The Admin usage report does not distinguish 5-minute vs 1-hour cache
  writes. We default cache_creation_input_tokens to the 5-minute rate
  (1.25x base input). If a team uses 1-hour caching heavily, drift will
  trend negative (we will under-estimate). Surfaced via the reconciliation
  banner; threshold for action documented in the per-key cost PRD.
- Cache read rate = 0.1x base input across all current SKUs.
"""
from __future__ import annotations

from typing import Mapping

# Token-type columns we know how to price. Matches the column names produced
# by lib/data.fetch_usage() so the dict composes without re-keying.
PRICED_TOKEN_COLS: tuple[str, ...] = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)


PRICING_USD_PER_M_TOKENS: dict[str, dict[str, float]] = {
    # ----- Claude 4.x (current) -----
    "claude-opus-4-7": {
        "input_tokens": 5.00,
        "output_tokens": 25.00,
        "cache_creation_input_tokens": 6.25,
        "cache_read_input_tokens": 0.50,
    },
    "claude-opus-4-6": {
        "input_tokens": 5.00,
        "output_tokens": 25.00,
        "cache_creation_input_tokens": 6.25,
        "cache_read_input_tokens": 0.50,
    },
    "claude-opus-4-5": {
        "input_tokens": 5.00,
        "output_tokens": 25.00,
        "cache_creation_input_tokens": 6.25,
        "cache_read_input_tokens": 0.50,
    },
    "claude-opus-4-1": {
        "input_tokens": 15.00,
        "output_tokens": 75.00,
        "cache_creation_input_tokens": 18.75,
        "cache_read_input_tokens": 1.50,
    },
    "claude-opus-4": {
        "input_tokens": 15.00,
        "output_tokens": 75.00,
        "cache_creation_input_tokens": 18.75,
        "cache_read_input_tokens": 1.50,
    },
    "claude-sonnet-4-6": {
        "input_tokens": 3.00,
        "output_tokens": 15.00,
        "cache_creation_input_tokens": 3.75,
        "cache_read_input_tokens": 0.30,
    },
    "claude-sonnet-4-5": {
        "input_tokens": 3.00,
        "output_tokens": 15.00,
        "cache_creation_input_tokens": 3.75,
        "cache_read_input_tokens": 0.30,
    },
    "claude-sonnet-4": {
        "input_tokens": 3.00,
        "output_tokens": 15.00,
        "cache_creation_input_tokens": 3.75,
        "cache_read_input_tokens": 0.30,
    },
    "claude-haiku-4-5": {
        "input_tokens": 1.00,
        "output_tokens": 5.00,
        "cache_creation_input_tokens": 1.25,
        "cache_read_input_tokens": 0.10,
    },
    # ----- Claude 3.x (retired on first-party API; kept for historical
    #       usage data and Bedrock/Vertex routes) -----
    "claude-3-7-sonnet": {
        "input_tokens": 3.00,
        "output_tokens": 15.00,
        "cache_creation_input_tokens": 3.75,
        "cache_read_input_tokens": 0.30,
    },
    "claude-3-5-sonnet": {
        "input_tokens": 3.00,
        "output_tokens": 15.00,
        "cache_creation_input_tokens": 3.75,
        "cache_read_input_tokens": 0.30,
    },
    "claude-3-5-haiku": {
        "input_tokens": 0.80,
        "output_tokens": 4.00,
        "cache_creation_input_tokens": 1.00,
        "cache_read_input_tokens": 0.08,
    },
    "claude-3-opus": {
        "input_tokens": 15.00,
        "output_tokens": 75.00,
        "cache_creation_input_tokens": 18.75,
        "cache_read_input_tokens": 1.50,
    },
    "claude-3-sonnet": {
        "input_tokens": 3.00,
        "output_tokens": 15.00,
    },
    "claude-3-haiku": {
        "input_tokens": 0.25,
        "output_tokens": 1.25,
        "cache_creation_input_tokens": 0.30,
        "cache_read_input_tokens": 0.03,
    },
}


# Dated SKUs returned by the Admin usage report → canonical key in PRICING.
MODEL_ALIASES: dict[str, str] = {
    "claude-opus-4-5-20251101":    "claude-opus-4-5",
    "claude-opus-4-1-20250805":    "claude-opus-4-1",
    "claude-opus-4-20250514":      "claude-opus-4",
    "claude-sonnet-4-5-20250929":  "claude-sonnet-4-5",
    "claude-sonnet-4-20250514":    "claude-sonnet-4",
    "claude-haiku-4-5-20251001":   "claude-haiku-4-5",
    "claude-3-7-sonnet-20250219":  "claude-3-7-sonnet",
    "claude-3-5-sonnet-20241022":  "claude-3-5-sonnet",
    "claude-3-5-sonnet-20240620":  "claude-3-5-sonnet",
    "claude-3-5-haiku-20241022":   "claude-3-5-haiku",
    "claude-3-opus-20240229":      "claude-3-opus",
    "claude-3-sonnet-20240229":    "claude-3-sonnet",
    "claude-3-haiku-20240307":     "claude-3-haiku",
}


def resolve_model(model_sku: str | None) -> str | None:
    """Map a (possibly dated) SKU string to its canonical pricing key."""
    if not model_sku:
        return None
    return MODEL_ALIASES.get(model_sku, model_sku)


def compute_row_cost(
    row: Mapping,
    pricing: Mapping[str, Mapping[str, float]] = PRICING_USD_PER_M_TOKENS,
) -> float | None:
    """Compute USD cost for a single usage row using its model's rates.

    Returns None when the row's model SKU is absent from `pricing` — callers
    should surface this as "unknown" rather than $0 to avoid silent
    undercounting.

    The row is expected to be dict-like with keys: `model`, and any subset of
    PRICED_TOKEN_COLS. Missing token columns are treated as zero.
    """
    canonical = resolve_model(row.get("model"))
    if canonical is None:
        return None
    rates = pricing.get(canonical)
    if rates is None:
        return None
    cost = 0.0
    for col in PRICED_TOKEN_COLS:
        tokens = row.get(col, 0) or 0
        rate = rates.get(col, 0.0)
        cost += float(tokens) * rate / 1_000_000.0
    return cost
