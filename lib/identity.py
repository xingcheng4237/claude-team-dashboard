"""Identity mapping: merge api_key_id, Claude Code email, and web CSV email into one person.

Maps are declared in identity_map.yaml at the project root. The file is optional;
if absent, the unified view falls back to showing unresolved identifiers.

YAML format (identity_map.yaml):
  - name: "Alice Smith"
    email: "alice@example.com"   # canonical email / display identity
    api_key_ids:                  # list of Anthropic Admin API key IDs
      - "key_01abc123"
    cc_email: "alice@example.com" # Claude Code API email (omit if same as email)
    web_email: "alice@example.com" # claude.ai CSV email (omit if same as email)
"""
from __future__ import annotations

import os
from typing import Any

import pandas as pd


def _safe_token_int(v) -> int:
    """Convert a potentially non-numeric or NaN token value to int safely."""
    try:
        num = pd.to_numeric(v, errors="coerce")
        return int(num) if pd.notna(num) else 0
    except (TypeError, ValueError):
        return 0


def _sum_token_rows(rows: list) -> int | None:
    """Sum tokens for a list of rows using only total_tokens to avoid double-counting."""
    if not rows:
        return None
    total_col = next(
        (c for r in rows for c in r.index if "total_token" in str(c).lower()),
        None,
    )
    if total_col:
        return sum(_safe_token_int(r.get(total_col, 0)) for r in rows)
    input_col = next(
        (c for r in rows for c in r.index
         if "input_token" in str(c).lower() and "cache" not in str(c).lower()),
        None,
    )
    output_col = next(
        (c for r in rows for c in r.index if "output_token" in str(c).lower()),
        None,
    )
    if input_col and output_col:
        return sum(
            _safe_token_int(r.get(input_col, 0)) + _safe_token_int(r.get(output_col, 0))
            for r in rows
        )
    return None


def load_identity_map(path: str | None = None) -> list[dict[str, Any]]:
    """Load identity_map.yaml from `path` (default: project root).

    Returns an empty list when the file does not exist or cannot be parsed.
    """
    if path is None:
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "identity_map.yaml")
    if not os.path.exists(path):
        return []
    try:
        import yaml
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return data if isinstance(data, list) else []
    except ImportError:
        return []
    except Exception:
        return []


def build_unified_view(
    by_key_df: pd.DataFrame,
    cc_df: pd.DataFrame,
    csv_df: pd.DataFrame,
    identity_map: list[dict[str, Any]],
) -> pd.DataFrame:
    """Join API-key, Claude Code, and web CSV data into one row per person.

    When `identity_map` is empty, each data source contributes rows as-is,
    identified by whatever unique key it has (api_key_id, email, etc.).
    When `identity_map` is supplied, rows are merged under canonical names.

    Returned columns (all optional — missing sources produce NaN):
      name, email, api_key_ids, api_input_tokens, api_output_tokens,
      api_total_tokens, api_cost_usd_est, cc_total_tokens, cc_active_days, web_total_tokens
    """
    if not isinstance(by_key_df, pd.DataFrame):
        by_key_df = pd.DataFrame()
    if not isinstance(cc_df, pd.DataFrame):
        cc_df = pd.DataFrame()
    if not isinstance(csv_df, pd.DataFrame):
        csv_df = pd.DataFrame()
    if identity_map:
        return _join_with_map(by_key_df, cc_df, csv_df, identity_map)
    return _join_without_map(by_key_df, cc_df, csv_df)


def _norm_email(s: Any) -> str:
    return str(s).strip().lower() if s else ""


def _join_with_map(by_key_df, cc_df, csv_df, identity_map) -> pd.DataFrame:
    # Build lookup maps for fast matching
    key_lookup: dict[str, pd.Series] = {}
    if not by_key_df.empty and "api_key_id" in by_key_df.columns:
        for _, r in by_key_df.iterrows():
            key_lookup[str(r["api_key_id"])] = r

    cc_email_col = _email_col(cc_df)
    cc_lookup: dict[str, list[pd.Series]] = {}
    if not cc_df.empty and cc_email_col:
        for _, r in cc_df.iterrows():
            cc_lookup.setdefault(_norm_email(r[cc_email_col]), []).append(r)

    web_email_col = _email_col(csv_df)
    web_lookup: dict[str, list[pd.Series]] = {}
    if not csv_df.empty and web_email_col:
        for _, r in csv_df.iterrows():
            web_lookup.setdefault(_norm_email(r[web_email_col]), []).append(r)

    rows = []
    for entry in identity_map:
        name = entry.get("name", "")
        email = entry.get("email", "")
        api_key_ids = entry.get("api_key_ids") or []
        cc_email = _norm_email(entry.get("cc_email") or email)
        web_email = _norm_email(entry.get("web_email") or email)

        api_input = api_output = api_total = 0
        api_cost: float | None = None
        for kid in api_key_ids:
            r = key_lookup.get(str(kid))
            if r is not None:
                api_input += int(r.get("input_tokens", 0) or 0)
                api_output += int(r.get("output_tokens", 0) or 0)
                api_total += int(r.get("total_tokens", 0) or 0)
                c = r.get("cost_usd_est")
                if c is not None and pd.notna(c):
                    api_cost = (api_cost or 0.0) + float(c)

        cc_tokens = cc_days = None
        if cc_email in cc_lookup:
            cc_rows = cc_lookup[cc_email]
            cc_tokens = _sum_token_rows(cc_rows)
            cc_days = sum(_get_days(r) for r in cc_rows)

        web_tokens = None
        if web_email in web_lookup:
            web_rows = web_lookup[web_email]
            web_tokens = _sum_token_rows(web_rows)

        rows.append({
            "name": name,
            "email": email,
            "team": entry.get("team") or None,
            "api_key_ids": ", ".join(api_key_ids),
            "api_input_tokens": api_input or None,
            "api_output_tokens": api_output or None,
            "api_total_tokens": api_total or None,
            "api_cost_usd_est": api_cost,
            "cc_total_tokens": cc_tokens,
            "cc_active_days": cc_days,
            "web_total_tokens": web_tokens,
        })

    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["total_tokens"] = df[["api_total_tokens", "cc_total_tokens", "web_total_tokens"]].sum(axis=1, skipna=True)
    return df.sort_values("total_tokens", ascending=False)


def _join_without_map(by_key_df, cc_df, csv_df) -> pd.DataFrame:
    """Without an identity map, return API key rows as the person universe."""
    if by_key_df.empty:
        return pd.DataFrame()
    df = by_key_df.rename(columns={
        "input_tokens": "api_input_tokens",
        "output_tokens": "api_output_tokens",
        "total_tokens": "api_total_tokens",
        "cost_usd_est": "api_cost_usd_est",
    }).copy()
    df["name"] = df["api_key_id"]
    df["total_tokens"] = df["api_total_tokens"]
    return df.sort_values("total_tokens", ascending=False, na_position="last")


def _email_col(df: pd.DataFrame) -> str | None:
    if df.empty:
        return None
    for c in df.columns:
        if "email" in c.lower() or "user" in c.lower():
            return c
    return None


def _get_days(row: pd.Series) -> int:
    for c in row.index:
        if "active" in str(c).lower() or "day" in str(c).lower():
            return int(row[c] or 0)
    return 0


IDENTITY_MAP_TEMPLATE = """\
# identity_map.yaml — Claude Team Dashboard identity mapping
# Each entry represents one person. Copy this file to the project root.
#
# Fields:
#   name        — display name shown in the People page
#   email       — canonical email (used for CC and web if cc_email/web_email omitted)
#   team        — optional team name; enables "Group by team" toggle on People page
#   api_key_ids — list of Anthropic Admin API key IDs owned by this person
#   cc_email    — Claude Code API email (omit if same as email)
#   web_email   — claude.ai CSV export email (omit if same as email)
#
# Find api_key_ids in Individual Usage → api_key_id column.

- name: "Alice Smith"
  email: "alice@example.com"
  team: "Engineering"
  api_key_ids:
    - "key_01abc123"

- name: "Bob Jones"
  email: "bob@example.com"
  team: "Product"
  api_key_ids:
    - "key_01xyz456"
    - "key_01xyz789"
  cc_email: "bob.jones@example.com"
"""
