"""Executive Summary — 6 KPIs + 7-day sparkline. Designed for screenshots / Slack drops."""
from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

import plotly.graph_objects as go
import streamlit as st

from lib.anomaly import detect_anomalies
from lib.data import (
    build_cache_roi,
    build_by_key,
    build_daily_trend,
    build_team_summary,
    fetch_cost_shared,
    fetch_usage_shared,
    fmt_tokens,
)
from lib.forecast import forecast_daily_cost
from lib.pricing import PRICING_USD_PER_M_TOKENS
from lib.settings import load_settings
from lib.sidebar import render_sidebar
from lib.theme import ACCENT, COST_COLOR, TEXT, TEXT_MUTED, chart_layout

st.set_page_config(page_title="Executive Summary", page_icon="📋", layout="wide")
render_sidebar()
st.markdown("<h1>Executive Summary</h1>", unsafe_allow_html=True)

if "admin_key" not in st.session_state or not st.session_state.admin_key:
    st.warning("Enter your Admin API key in the sidebar to load data.")
    st.stop()

admin_key = st.session_state.admin_key
start: datetime = st.session_state.start_date
end: datetime = st.session_state.end_date

try:
    with st.spinner("Loading…"):
        usage_df = fetch_usage_shared(admin_key, start, end)
        cost_df = fetch_cost_shared(admin_key, start, end)
except Exception as e:
    st.error(f"API error: {e}")
    st.stop()

st.caption(
    f"{start.strftime('%b %d')} – {end.strftime('%b %d, %Y')}  ·  "
    f"Last updated {datetime.now(tz=timezone.utc).strftime('%H:%M UTC')}"
)

if usage_df.empty:
    st.info("No usage data for the selected period.")
    st.stop()

# ── Core aggregations ──────────────────────────────────────────────────────────
summary = build_team_summary(usage_df, cost_df)
daily = build_daily_trend(usage_df, cost_df)
settings = load_settings()

# ── KPI 1: Period spend ────────────────────────────────────────────────────────
period_spend = summary["cost_usd"]

# ── KPI 2: EOM forecast (sum of daily forecast for remaining days in end month) ─
eom_forecast: float | None = None
if not daily.empty:
    fc = forecast_daily_cost(daily, horizon_days=31)
    if not fc.empty:
        eom_year, eom_month = end.year, end.month
        days_in_month = monthrange(eom_year, eom_month)[1]
        eom_last = date(eom_year, eom_month, days_in_month)
        fc["date"] = fc["date"].apply(lambda d: d.date() if hasattr(d, "date") else d)
        month_rows = fc[
            (fc["date"] >= date(eom_year, eom_month, 1)) &
            (fc["date"] <= eom_last)
        ]
        if not month_rows.empty:
            eom_forecast = float(month_rows["cost_usd"].sum())

# ── KPI 3: Cache savings ───────────────────────────────────────────────────────
cache_savings: float = 0.0
try:
    roi = build_cache_roi(usage_df, PRICING_USD_PER_M_TOKENS)
    if not roi.empty and "net_savings_usd" in roi.columns:
        cache_savings = float(roi["net_savings_usd"].sum())
except Exception:
    pass

# ── KPI 4: Top spender (team if identity map available, else key prefix) ───────
top_spender_label = "—"
try:
    identity_map = settings.get("identity_map", [])
    by_key = build_by_key(usage_df, pricing=PRICING_USD_PER_M_TOKENS)
    if not by_key.empty and "cost_usd_est" in by_key.columns:
        key_cost = by_key.dropna(subset=["cost_usd_est"])
        if not key_cost.empty:
            top_key_id = str(key_cost.iloc[0]["api_key_id"])
            resolved = top_key_id[:8] + "…"
            for entry in identity_map:
                for kid in entry.get("api_key_ids", []):
                    if top_key_id.startswith(kid[:8]) or kid.startswith(top_key_id[:8]):
                        resolved = entry.get("team") or entry.get("name") or resolved
                        break
            top_spender_label = resolved
except Exception:
    pass

# ── KPI 5: Anomaly count (last 30 days) ───────────────────────────────────────
anomaly_count = 0
if not daily.empty:
    cutoff = date.today() - timedelta(days=30)
    recent_daily = daily[daily["date"] >= cutoff]
    if len(recent_daily) >= 3:
        events = detect_anomalies(
            recent_daily,
            sigma=float(settings.get("anomaly_sigma", 2.0)),
            threshold_usd=float(settings.get("anomaly_threshold_usd", 0.0)),
        )
        anomaly_count = len(events)

# ── KPI 6: Active keys ─────────────────────────────────────────────────────────
active_keys = summary.get("active_keys", 0)

# ── Render KPI grid ───────────────────────────────────────────────────────────
c1, c2, c3, c4, c5, c6 = st.columns(6)

with c1:
    st.metric("Period Spend", f"${period_spend:,.2f}")
with c2:
    st.metric("EOM Forecast", f"${eom_forecast:,.2f}" if eom_forecast is not None else "—")
with c3:
    st.metric("Cache Savings", f"${cache_savings:,.2f}")
with c4:
    st.metric("Top Spender", top_spender_label)
with c5:
    anomaly_str = "None" if anomaly_count == 0 else f"⚠ {anomaly_count}"
    st.metric("Anomalies (30d)", anomaly_str)
with c6:
    st.metric("Active Keys", str(active_keys))

st.divider()

# ── 7-day sparkline ───────────────────────────────────────────────────────────
if not daily.empty:
    spark_df = daily.sort_values("date").tail(7)
    if len(spark_df) >= 2:
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=spark_df["date"],
            y=spark_df["cost_usd"],
            mode="lines+markers",
            line=dict(color=ACCENT, width=2.5),
            marker=dict(size=5, color=ACCENT),
            fill="tozeroy",
            fillcolor="rgba(232,50,122,0.07)",
            hovertemplate="%{x|%b %d}: $%{y:,.2f}<extra></extra>",
        ))
        layout = chart_layout(height=160)
        layout["xaxis"] = {**layout.get("xaxis", {}), "showgrid": False, "tickformat": "%b %d"}
        layout["yaxis"] = {**layout.get("yaxis", {}), "tickprefix": "$", "tickformat": ",.2f"}
        layout["margin"] = dict(t=8, b=28, l=52, r=12)
        layout["showlegend"] = False
        fig.update_layout(**layout)
        st.markdown("**7-day daily spend**")
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

# ── Footer totals ──────────────────────────────────────────────────────────────
st.caption(
    f"**{fmt_tokens(summary['total_tokens'])}** tokens  ·  "
    f"**{active_keys}** active keys  ·  "
    f"**${period_spend:,.2f}** total spend"
)
