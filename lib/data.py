from __future__ import annotations

import pandas as pd
import streamlit as st
from datetime import datetime, timezone
from typing import Any

from lib.admin_api import get_usage, get_cost
from lib.claude_code_api import get_claude_code_usage


def _tz_to_naive_utc(series: pd.Series) -> pd.Series:
    """Convert a datetime Series to tz-naive UTC, handling both tz-aware and tz-naive input."""
    if series.dt.tz is not None:
        return series.dt.tz_convert("UTC").dt.tz_localize(None)
    return series


def fmt_tokens(n: int) -> str:
    """Format a token count as a compact human-readable string (e.g. 1.2M, 450K)."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


@st.cache_data(ttl=300, show_spinner=False)
def fetch_usage(admin_key: str, start: datetime, end: datetime) -> pd.DataFrame:
    raw = get_usage(admin_key, start, end)
    if not raw:
        return pd.DataFrame()
    df = pd.json_normalize(raw)
    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    for col in ["input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"]:
        if col not in df.columns:
            df[col] = 0
        else:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
    df["total_tokens"] = df["input_tokens"] + df["output_tokens"]
    return df


@st.cache_data(ttl=300, show_spinner=False)
def fetch_cost(admin_key: str, start: datetime, end: datetime) -> pd.DataFrame:
    raw = get_cost(admin_key, start, end)
    if not raw:
        return pd.DataFrame()
    df = pd.json_normalize(raw)
    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    if "cost" not in df.columns:
        df["cost"] = 0.0
    else:
        df["cost"] = pd.to_numeric(df["cost"], errors="coerce").fillna(0.0)
    # cost is returned in cents — convert to dollars
    df["cost_usd"] = df["cost"] / 100.0
    return df


@st.cache_data(ttl=300, show_spinner=False)
def fetch_claude_code(admin_key: str, start: datetime, end: datetime) -> pd.DataFrame:
    raw = get_claude_code_usage(admin_key, start, end)
    if not raw:
        return pd.DataFrame()
    df = pd.json_normalize(raw)
    # The API can return numeric fields as strings; coerce columns that
    # downstream pages sum via int(...) to avoid TypeError at render time.
    for col in df.columns:
        if any(kw in col.lower() for kw in ("token", "day", "count")):
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
    return df


def load_csv_export(uploaded_file: Any) -> pd.DataFrame:
    df = pd.read_csv(uploaded_file)
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    return df


def build_team_summary(usage_df: pd.DataFrame, cost_df: pd.DataFrame) -> dict[str, int | float]:
    if usage_df.empty:
        return {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "cost_usd": 0.0, "active_keys": 0}
    summary = {
        "input_tokens": int(usage_df["input_tokens"].sum()),
        "output_tokens": int(usage_df["output_tokens"].sum()),
        "total_tokens": int(usage_df["total_tokens"].sum()),
        "cost_usd": float(cost_df["cost_usd"].sum()) if not cost_df.empty else 0.0,
        "active_keys": int(usage_df["api_key_id"].nunique()) if "api_key_id" in usage_df.columns else 0,
    }
    return summary


def build_daily_trend(usage_df: pd.DataFrame, cost_df: pd.DataFrame) -> pd.DataFrame:
    if usage_df.empty:
        return pd.DataFrame()
    daily = usage_df.groupby(usage_df["timestamp"].dt.date)[["input_tokens", "output_tokens", "total_tokens"]].sum().reset_index()
    daily.columns = ["date", "input_tokens", "output_tokens", "total_tokens"]
    if not cost_df.empty and "timestamp" in cost_df.columns:
        daily_cost = cost_df.groupby(cost_df["timestamp"].dt.date)["cost_usd"].sum().reset_index()
        daily_cost.columns = ["date", "cost_usd"]
        daily = daily.merge(daily_cost, on="date", how="left").fillna(0)
    else:
        daily["cost_usd"] = 0.0
    return daily


def build_by_model(usage_df: pd.DataFrame) -> pd.DataFrame:
    if usage_df.empty or "model" not in usage_df.columns:
        return pd.DataFrame()
    return usage_df.groupby("model")[["input_tokens", "output_tokens", "total_tokens"]].sum().reset_index().sort_values("total_tokens", ascending=False)


def build_by_key(
    usage_df: pd.DataFrame,
    pricing: dict | None = None,
) -> pd.DataFrame:
    """Group usage by api_key_id; optionally impute per-key cost.

    When `pricing` is supplied, adds a `cost_usd_est` column computed from
    per-row (model, tokens) × per-model rates. If any row for a key has a
    model SKU absent from `pricing`, that key's total is None — surfaces the
    gap to the UI rather than under-counting silently.
    """
    if usage_df.empty or "api_key_id" not in usage_df.columns:
        return pd.DataFrame()

    token_cols = ["input_tokens", "output_tokens", "total_tokens"]
    for col in ("cache_creation_input_tokens", "cache_read_input_tokens"):
        if col in usage_df.columns:
            token_cols.append(col)

    by_key = usage_df.groupby("api_key_id")[token_cols].sum().reset_index()

    if pricing is not None and "model" in usage_df.columns:
        from lib.pricing import compute_row_cost
        cost_per_row = usage_df.apply(lambda r: compute_row_cost(r, pricing), axis=1)
        with_cost = usage_df.assign(_cost=cost_per_row)
        cost_by_key = (
            with_cost.groupby("api_key_id")["_cost"]
            .apply(lambda s: float(s.sum()) if s.notna().all() else None)
            .reset_index()
            .rename(columns={"_cost": "cost_usd_est"})
        )
        by_key = by_key.merge(cost_by_key, on="api_key_id", how="left")

    return by_key.sort_values("total_tokens", ascending=False)


def build_model_weekly_trend(usage_df: pd.DataFrame) -> pd.DataFrame:
    """Weekly model token share for stacked-area adoption chart.

    Returns columns: [week_start (date), model, total_tokens, pct_share].
    Returns empty DataFrame when data spans fewer than 2 distinct weeks.
    """
    if usage_df.empty or "model" not in usage_df.columns or "timestamp" not in usage_df.columns:
        return pd.DataFrame()
    df = usage_df.copy()
    ts_naive = _tz_to_naive_utc(df["timestamp"])
    df["week_start"] = (ts_naive - pd.to_timedelta(ts_naive.dt.dayofweek, unit="D")).dt.normalize().dt.date
    weekly = df.groupby(["week_start", "model"])["total_tokens"].sum().reset_index()
    if weekly["week_start"].nunique() < 2:
        return pd.DataFrame()
    week_totals = weekly.groupby("week_start")["total_tokens"].sum().rename("week_total").reset_index()
    weekly = weekly.merge(week_totals, on="week_start")
    weekly["pct_share"] = (weekly["total_tokens"] / weekly["week_total"] * 100).round(1)
    return weekly.sort_values(["week_start", "total_tokens"], ascending=[True, False])


def build_by_workspace(usage_df: pd.DataFrame) -> pd.DataFrame:
    if usage_df.empty or "workspace_id" not in usage_df.columns:
        return pd.DataFrame()
    return usage_df.groupby("workspace_id")[["input_tokens", "output_tokens", "total_tokens"]].sum().reset_index().sort_values("total_tokens", ascending=False)


def build_cache_roi(
    usage_df: pd.DataFrame,
    pricing: dict,
) -> pd.DataFrame:
    """Compute per-model cache savings vs. hypothetical full-input-price cost.

    For each model:
      read_savings  = cache_read_tokens  × (input_rate − cache_read_rate)  / 1M
      write_overhead = cache_write_tokens × max(0, cache_write_rate − input_rate) / 1M
      net_savings   = read_savings − write_overhead

    Returns empty DataFrame when cache token columns are absent or no rows
    match a known model.
    """
    from lib.pricing import resolve_model

    cache_cols = ("cache_creation_input_tokens", "cache_read_input_tokens")
    if usage_df.empty or "model" not in usage_df.columns:
        return pd.DataFrame()
    if not any(c in usage_df.columns for c in cache_cols):
        return pd.DataFrame()

    rows = []
    for model, grp in usage_df.groupby("model"):
        canonical = resolve_model(model)
        rates = pricing.get(canonical) if canonical else None
        if rates is None:
            continue

        input_rate = rates.get("input_tokens", 0.0)
        write_rate = rates.get("cache_creation_input_tokens", input_rate)
        read_rate = rates.get("cache_read_input_tokens", 0.0)

        write_tokens = int(grp["cache_creation_input_tokens"].sum()) if "cache_creation_input_tokens" in grp.columns else 0
        read_tokens = int(grp["cache_read_input_tokens"].sum()) if "cache_read_input_tokens" in grp.columns else 0

        if write_tokens == 0 and read_tokens == 0:
            continue

        read_savings = read_tokens * (input_rate - read_rate) / 1_000_000.0
        write_overhead = write_tokens * max(0.0, write_rate - input_rate) / 1_000_000.0

        rows.append({
            "model": model,
            "cache_write_tokens": write_tokens,
            "cache_read_tokens": read_tokens,
            "read_savings_usd": read_savings,
            "write_overhead_usd": write_overhead,
            "net_savings_usd": read_savings - write_overhead,
        })

    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values("net_savings_usd", ascending=False)


def build_daily_cache_roi(
    usage_df: pd.DataFrame,
    pricing: dict,
) -> pd.DataFrame:
    """Daily aggregate cache net_savings_usd for trend chart."""
    from lib.pricing import resolve_model, compute_row_cost

    if usage_df.empty or "timestamp" not in usage_df.columns:
        return pd.DataFrame()
    if not any(c in usage_df.columns for c in ("cache_creation_input_tokens", "cache_read_input_tokens")):
        return pd.DataFrame()

    def row_cache_net(r) -> float:
        canonical = resolve_model(r.get("model"))
        rates = pricing.get(canonical) if canonical else None
        if rates is None:
            return 0.0
        input_rate = rates.get("input_tokens", 0.0)
        write_rate = rates.get("cache_creation_input_tokens", input_rate)
        read_rate = rates.get("cache_read_input_tokens", 0.0)
        write_t = r.get("cache_creation_input_tokens", 0) or 0
        read_t = r.get("cache_read_input_tokens", 0) or 0
        return (read_t * (input_rate - read_rate) - write_t * max(0.0, write_rate - input_rate)) / 1_000_000.0

    df = usage_df.copy()
    df["_net"] = df.apply(row_cache_net, axis=1)
    daily = df.groupby(df["timestamp"].dt.date)["_net"].sum().reset_index()
    daily.columns = ["date", "net_savings_usd"]
    return daily


def build_cache_efficiency_gaps(usage_df: pd.DataFrame, pricing: dict) -> pd.DataFrame:
    """Find api_key_ids using cache-capable models but not using prompt caching.

    Returns columns: [api_key_id, model, uncached_input_tokens, estimated_missed_savings_usd]
    at an assumed 50% cache hit rate. Returns empty DataFrame when all active keys
    already use caching or cache token columns are absent.
    """
    from lib.pricing import resolve_model

    cache_capable = {m for m, r in pricing.items() if r.get("cache_read_input_tokens", 0) > 0}
    if usage_df.empty or "api_key_id" not in usage_df.columns or "model" not in usage_df.columns:
        return pd.DataFrame()

    has_reads = "cache_read_input_tokens" in usage_df.columns
    rows = []
    for (key_id, model), grp in usage_df.groupby(["api_key_id", "model"]):
        canonical = resolve_model(model)
        if canonical not in cache_capable:
            continue
        uncached = int(grp["input_tokens"].sum())
        if uncached < 1_000:
            continue
        reads = int(grp["cache_read_input_tokens"].sum()) if has_reads else 0
        if reads > uncached * 0.10:  # already using caching meaningfully
            continue
        rates = pricing.get(canonical, {})
        missed = uncached * 0.5 * (rates.get("input_tokens", 0.0) - rates.get("cache_read_input_tokens", 0.0)) / 1_000_000.0
        if missed <= 0:
            continue
        rows.append({
            "api_key_id": key_id,
            "model": model,
            "uncached_input_tokens": uncached,
            "estimated_missed_savings_usd": round(missed, 4),
        })
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values("estimated_missed_savings_usd", ascending=False)


def build_person_model_breakdown(usage_df: pd.DataFrame, identity_map: list) -> pd.DataFrame:
    """Per-person model token share for stacked bar chart.

    Returns columns: [name, model, total_tokens, pct_share, person_total].
    name resolved from identity_map when available; falls back to api_key_id.
    """
    if usage_df.empty or "model" not in usage_df.columns or "api_key_id" not in usage_df.columns:
        return pd.DataFrame()
    key_to_name: dict[str, str] = {}
    for entry in (identity_map or []):
        name = entry.get("name", "")
        for kid in (entry.get("api_key_ids") or []):
            key_to_name[str(kid)] = name
    df = usage_df.copy()
    df["name"] = df["api_key_id"].map(lambda k: key_to_name.get(str(k), str(k)))
    by_pm = df.groupby(["name", "model"])["total_tokens"].sum().reset_index()
    totals = by_pm.groupby("name")["total_tokens"].sum().rename("person_total").reset_index()
    by_pm = by_pm.merge(totals, on="name")
    by_pm["pct_share"] = (by_pm["total_tokens"] / by_pm["person_total"] * 100).round(1)
    return by_pm.sort_values(["person_total", "total_tokens"], ascending=[False, False])


def build_person_weekly_trend(usage_df: pd.DataFrame, identity_map: list, top_n: int = 5) -> pd.DataFrame:
    """Weekly token totals for top-N people, for trend line chart.

    Returns columns: [week_start (date), name, total_tokens].
    Returns empty DataFrame when data spans fewer than 2 distinct weeks.
    """
    if usage_df.empty or "api_key_id" not in usage_df.columns or "timestamp" not in usage_df.columns:
        return pd.DataFrame()
    key_to_name: dict[str, str] = {}
    for entry in (identity_map or []):
        name = entry.get("name", "")
        for kid in (entry.get("api_key_ids") or []):
            key_to_name[str(kid)] = name
    df = usage_df.copy()
    df["name"] = df["api_key_id"].map(lambda k: key_to_name.get(str(k), str(k)))
    ts_naive = _tz_to_naive_utc(df["timestamp"])
    df["week_start"] = (ts_naive - pd.to_timedelta(ts_naive.dt.dayofweek, unit="D")).dt.normalize().dt.date
    weekly = df.groupby(["name", "week_start"])["total_tokens"].sum().reset_index()
    if weekly["week_start"].nunique() < 2:
        return pd.DataFrame()
    top_names = df.groupby("name")["total_tokens"].sum().nlargest(top_n).index
    return weekly[weekly["name"].isin(top_names)].sort_values(["week_start", "name"]).reset_index(drop=True)


def _session_memo(cache_key: str, fn, *args) -> Any:
    """Session-state fast path on top of st.cache_data.

    First page to call fetch_*(key, start, end) in a session stores the result
    in session_state; every subsequent page navigating to the same params returns
    the stored copy without recomputing the st.cache_data hash or hitting the API.
    Falls back transparently when called outside a Streamlit context.
    """
    ts_key = cache_key + "_ts"
    try:
        now = datetime.now(tz=timezone.utc).timestamp()
        if cache_key in st.session_state and now - st.session_state.get(ts_key, 0) < 300:
            return st.session_state[cache_key]
        result = fn(*args)
        st.session_state[cache_key] = result
        st.session_state[ts_key] = now
        return result
    except Exception:
        # Not in a Streamlit session context (e.g. scripts/digest.py) — call directly
        return fn(*args)


def fetch_usage_shared(admin_key: str, start: datetime, end: datetime) -> pd.DataFrame:
    """fetch_usage with an explicit session-state memo for cross-page deduplication."""
    key = f"_su_{admin_key[-8:]}_{start.date()}_{end.date()}"
    return _session_memo(key, fetch_usage, admin_key, start, end)


def fetch_cost_shared(admin_key: str, start: datetime, end: datetime) -> pd.DataFrame:
    """fetch_cost with an explicit session-state memo for cross-page deduplication."""
    key = f"_sc_{admin_key[-8:]}_{start.date()}_{end.date()}"
    return _session_memo(key, fetch_cost, admin_key, start, end)


def df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    """Return a DataFrame serialised as UTF-8 CSV bytes for st.download_button."""
    return df.to_csv(index=False).encode("utf-8")


def build_monthly_trend(usage_df: pd.DataFrame, cost_df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate spend and tokens by calendar month.

    Returns columns: [month_str, total_tokens, input_tokens, output_tokens, cost_usd]
    sorted ascending. month_str is 'YYYY-MM'.
    """
    if usage_df.empty:
        return pd.DataFrame()
    df = usage_df.copy()
    df["month_str"] = _tz_to_naive_utc(df["timestamp"]).dt.to_period("M").astype(str)
    monthly = df.groupby("month_str")[["total_tokens", "input_tokens", "output_tokens"]].sum().reset_index()
    if not cost_df.empty and "timestamp" in cost_df.columns:
        cdf = cost_df.copy()
        cdf["month_str"] = _tz_to_naive_utc(cdf["timestamp"]).dt.to_period("M").astype(str)
        monthly_cost = cdf.groupby("month_str")["cost_usd"].sum().reset_index()
        monthly = monthly.merge(monthly_cost, on="month_str", how="left").fillna(0)
    else:
        monthly["cost_usd"] = 0.0
    return monthly.sort_values("month_str").reset_index(drop=True)
