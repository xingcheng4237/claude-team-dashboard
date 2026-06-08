import calendar
import os

import streamlit as st
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
from datetime import datetime, timedelta, timezone

from lib.sidebar import render_sidebar
from lib.data import (
    fetch_usage, fetch_cost, fmt_tokens,
    build_team_summary, build_daily_trend, build_by_model, build_by_workspace,
    build_by_key, build_model_weekly_trend, df_to_csv_bytes,
)
from lib.forecast import forecast_daily_cost
from lib.utils import model_color
from lib.theme import chart_layout, INPUT_COLOR, OUTPUT_COLOR, COST_COLOR, CHART_COLORS
from lib.snapshot import generate_html_snapshot

st.set_page_config(page_title="Team Overview", page_icon="📊", layout="wide")
render_sidebar()
st.markdown("<h1>Team Overview</h1>", unsafe_allow_html=True)

if "admin_key" not in st.session_state or not st.session_state.admin_key:
    st.warning("Enter your Admin API key in the sidebar to load data.")
    st.stop()

admin_key = st.session_state.admin_key
start = st.session_state.start_date
end = st.session_state.end_date

try:
    with st.spinner("Fetching usage data..."):
        usage_df = fetch_usage(admin_key, start, end)
        cost_df = fetch_cost(admin_key, start, end)
    st.session_state["overview_fetched_at"] = datetime.now(tz=timezone.utc).strftime("%H:%M:%S UTC")
except Exception as e:
    st.error(f"API error: {e}")
    st.info("Check that your key is an **Admin** key (`sk-ant-admin...`), not a regular API key.")
    st.stop()

fetched_at = st.session_state.get("overview_fetched_at", "—")
st.caption(
    f"Last refreshed: {fetched_at} · Cache TTL: 5 min · "
    f"Showing {start.strftime('%b')} {start.day} – {end.strftime('%b')} {end.day}, {end.year}"
)

if usage_df.empty:
    st.info("No usage data found for the selected period.")
    st.stop()

summary = build_team_summary(usage_df, cost_df)
daily = build_daily_trend(usage_df, cost_df)

# Velocity: % change in 7-day rolling avg tokens vs prior 7 days (needs ≥14 days)
_velocity_pct: float | None = None
if not daily.empty and len(daily) >= 14:
    _sd = daily.sort_values("date")
    _cur_7d_tok = int(_sd.tail(7)["total_tokens"].sum())
    _pri_7d_tok = int(_sd.iloc[-14:-7]["total_tokens"].sum())
    if _pri_7d_tok > 0:
        _velocity_pct = round((_cur_7d_tok - _pri_7d_tok) / _pri_7d_tok * 100, 1)

# Cache efficiency score: net cache savings / total estimated cost × 100
_efficiency_pct: float | None = None
if not usage_df.empty:
    try:
        from lib.data import build_cache_roi
        from lib.pricing import PRICING_USD_PER_M_TOKENS
        _roi = build_cache_roi(usage_df, PRICING_USD_PER_M_TOKENS)
        _est_cost = summary.get("cost_usd", 0.0)
        if not _roi.empty and _est_cost > 0:
            _net_savings = float(_roi["net_savings_usd"].sum())
            _efficiency_pct = round(_net_savings / _est_cost * 100, 1)
    except Exception:
        pass

# --- KPI cards ---
c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
c1.metric("Total Tokens",    fmt_tokens(summary["total_tokens"]))
c2.metric("Input Tokens",    fmt_tokens(summary["input_tokens"]))
c3.metric("Output Tokens",   fmt_tokens(summary["output_tokens"]))
c4.metric("Est. Cost (USD)", f"${summary['cost_usd']:,.2f}")
c5.metric("Active API Keys", summary["active_keys"])
if _velocity_pct is not None:
    _v_arrow = "↑" if _velocity_pct >= 0 else "↓"
    c6.metric("7d Velocity", f"{_v_arrow} {abs(_velocity_pct):.1f}%",
              help="% change in 7-day rolling avg tokens vs prior 7 days.")
else:
    c6.metric("7d Velocity", "—", help="Need ≥14 days of data to compute.")
if _efficiency_pct is not None:
    c7.metric("Cache Efficiency", f"{_efficiency_pct:.1f}%",
              help="Net cache savings / estimated total cost. Higher = better prompt caching adoption.")
else:
    c7.metric("Cache Efficiency", "—", help="No cache data in period.")

st.divider()

# --- Live: today's spend + recent activity (last 2h) ---
_now_utc = datetime.now(tz=timezone.utc)
_today_start = _now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
_two_hours_ago = _now_utc - timedelta(hours=2)

_today_spend: float | None = None
if not cost_df.empty and "timestamp" in cost_df.columns:
    _today_cost = cost_df[cost_df["timestamp"] >= _today_start]
    _today_spend = float(_today_cost["cost_usd"].sum()) if not _today_cost.empty else 0.0

_recent_keys = None
if not usage_df.empty and "timestamp" in usage_df.columns and "api_key_id" in usage_df.columns:
    _recent = usage_df[usage_df["timestamp"] >= _two_hours_ago]
    if not _recent.empty:
        _recent_keys = (
            _recent.groupby("api_key_id")["total_tokens"]
            .sum()
            .sort_values(ascending=False)
            .head(5)
            .reset_index()
        )
        _recent_keys.columns = ["api_key_id", "tokens_2h"]

_live_col, _act_col = st.columns([1, 2])
with _live_col:
    if _today_spend is not None:
        st.metric("Today's Spend", f"${_today_spend:,.2f}",
                  help="Cost since 00:00 UTC today. Cost data may lag up to 24 h.")
    else:
        st.metric("Today's Spend", "—")

with _act_col:
    if _recent_keys is not None and not _recent_keys.empty:
        st.markdown("**Most active keys — last 2 h**")
        for _, _row in _recent_keys.iterrows():
            _kid = str(_row["api_key_id"])
            _toks = int(_row["tokens_2h"])
            st.caption(f"`{_kid[:12]}…`  ·  {fmt_tokens(_toks)}")
    else:
        st.caption("No usage recorded in the last 2 hours.")

st.divider()

# --- Budget alert (if configured) ---
_budget = st.session_state.get("monthly_budget_usd", 0.0)
if _budget > 0 and not cost_df.empty and "timestamp" in cost_df.columns and "cost_usd" in cost_df.columns:
    _now = datetime.now(tz=timezone.utc)
    _month_start = datetime(_now.year, _now.month, 1, tzinfo=timezone.utc)
    _mtd_spend = float(cost_df[cost_df["timestamp"] >= _month_start]["cost_usd"].sum())
    _pct_used = (_mtd_spend / _budget * 100) if _budget else 0.0

    _ba, _bb = st.columns(2)
    _ba.metric("MTD Spend", f"${_mtd_spend:,.2f}", f"Budget ${_budget:,.0f}")
    _bb.metric("Budget Used", f"{_pct_used:.1f}%")

    if _pct_used >= 100:
        st.error(f"🚨 Monthly budget exceeded: ${_mtd_spend:,.2f} / ${_budget:,.0f} ({_pct_used:.1f}%)")
    elif _pct_used >= 80:
        st.warning(f"⚠️ Approaching monthly budget: ${_mtd_spend:,.2f} / ${_budget:,.0f} ({_pct_used:.1f}%)")

    # Session-debounced Slack notification (only fires once per threshold per session)
    _alerted = st.session_state.get("_budget_alerted", set())
    for _thresh in [100, 80]:
        if _pct_used >= _thresh and _thresh not in _alerted:
            from lib.settings import get_slack_url
            from lib.alert_log import log_alert
            _alert_type = f"budget_{_thresh}"
            log_alert(_alert_type, {"mtd_spend": round(_mtd_spend, 2),
                                    "budget": _budget, "pct": round(_pct_used, 1)})
            _slack_url = get_slack_url(st.session_state)
            if _slack_url:
                try:
                    from lib.notify import send_slack
                    _flag = "🚨" if _thresh == 100 else "⚠️"
                    send_slack(
                        _slack_url,
                        f"{_flag} Claude spend alert: MTD ${_mtd_spend:,.2f} = "
                        f"{_pct_used:.0f}% of monthly budget ${_budget:,.0f}",
                    )
                except Exception:
                    pass
            _wh_url = st.session_state.get("webhook_url", "").strip()
            if _wh_url:
                try:
                    from lib.notify import send_webhook
                    send_webhook(_wh_url, {"type": _alert_type, "mtd_spend": round(_mtd_spend, 2),
                                           "budget": _budget, "pct": round(_pct_used, 1)})
                except Exception:
                    pass
            _alerted.add(_thresh)
            st.session_state["_budget_alerted"] = _alerted
            break

    st.divider()

# --- Month-end cost forecast ---
if not cost_df.empty and "timestamp" in cost_df.columns:
    _now_fc = datetime.now(tz=timezone.utc)
    _fc_month_start = datetime(_now_fc.year, _now_fc.month, 1, tzinfo=timezone.utc)
    _fc_mtd = float(cost_df[cost_df["timestamp"] >= _fc_month_start]["cost_usd"].sum())
    _fc_day = _now_fc.day
    _fc_days_in_month = calendar.monthrange(_now_fc.year, _now_fc.month)[1]
    if _fc_day >= 3 and _fc_mtd > 0:
        _forecast = _fc_mtd / _fc_day * _fc_days_in_month
        _fc1, _fc2 = st.columns(2)
        _fc1.metric("Projected Month-end", f"${_forecast:,.2f}",
                    help=f"MTD ${_fc_mtd:,.2f} ÷ {_fc_day}d × {_fc_days_in_month}d in month")
        if _budget > 0:
            _overage = _forecast - _budget
            _fc2.metric("Forecast vs Budget",
                        f"${abs(_overage):,.2f} {'over' if _overage > 0 else 'under'}",
                        delta=f"{_overage / _budget * 100:+.1f}%", delta_color="inverse")
        st.divider()

# --- Daily trend: dual Y-axis (tokens bars + cost line) ---
if not daily.empty:
    st.subheader("Daily Usage & Cost")
    has_cost = daily["cost_usd"].sum() > 0
    fig = make_subplots(specs=[[{"secondary_y": has_cost}]])
    fig.add_trace(go.Bar(
        name="Input Tokens", x=daily["date"], y=daily["input_tokens"],
        marker_color=INPUT_COLOR, offsetgroup=0,
    ), secondary_y=False)
    fig.add_trace(go.Bar(
        name="Output Tokens", x=daily["date"], y=daily["output_tokens"],
        marker_color=OUTPUT_COLOR, offsetgroup=0,
    ), secondary_y=False)
    if has_cost:
        fig.add_trace(go.Scatter(
            name="Cost (USD)", x=daily["date"], y=daily["cost_usd"],
            mode="lines+markers", line=dict(color=COST_COLOR, width=2),
            marker=dict(size=5),
        ), secondary_y=True)
    if has_cost and _budget > 0:
        _days_in_month = calendar.monthrange(datetime.now().year, datetime.now().month)[1]
        _daily_budget = _budget / _days_in_month
        fig.add_trace(go.Scatter(
            name=f"Daily target (${_daily_budget:.2f})",
            x=daily["date"], y=[_daily_budget] * len(daily),
            mode="lines", line=dict(color="#EF4444", dash="dash", width=1),
            showlegend=True,
        ), secondary_y=True)
    layout = chart_layout(height=380, barmode="stack",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1,
                    bgcolor="rgba(0,0,0,0)", font=dict(color="#7A8899", size=11)),
        margin=dict(t=40, b=40, l=60, r=20))
    fig.update_layout(**layout)
    fig.update_yaxes(title_text="Tokens", secondary_y=False, title_font_color="#7A8899")
    if has_cost:
        fig.update_yaxes(title_text="Cost (USD)", secondary_y=True, showgrid=False, title_font_color="#7A8899")
    st.plotly_chart(fig, use_container_width=True)

st.divider()

col_left, col_right = st.columns(2)

# --- By model with Claude color palette ---
with col_left:
    by_model = build_by_model(usage_df)
    if not by_model.empty:
        st.subheader("Tokens by Model")

        color_map = {m: model_color(m) for m in by_model["model"]}
        fig3 = px.bar(
            by_model, x="total_tokens", y="model", orientation="h",
            labels={"total_tokens": "Total Tokens", "model": "Model"},
            color="model", color_discrete_map=color_map,
        )
        fig3.update_layout(**chart_layout(height=350), showlegend=False,
                           yaxis={"categoryorder": "total ascending"})
        st.plotly_chart(fig3, use_container_width=True)

# --- By workspace ---
with col_right:
    by_ws = build_by_workspace(usage_df)
    if not by_ws.empty:
        st.subheader("Tokens by Workspace")
        fig4 = px.pie(by_ws, names="workspace_id", values="total_tokens", hole=0.4,
                      color_discrete_sequence=CHART_COLORS)
        fig4.update_layout(**chart_layout(height=350))
        st.plotly_chart(fig4, use_container_width=True)

# --- Model Adoption Trend ---
model_trend = build_model_weekly_trend(usage_df)
if not model_trend.empty:
    st.divider()
    st.subheader("Model Adoption Trend")
    color_map_trend = {m: model_color(m) for m in model_trend["model"].unique()}
    fig_trend = px.area(
        model_trend, x="week_start", y="pct_share", color="model",
        color_discrete_map=color_map_trend,
        labels={"week_start": "Week", "pct_share": "Token Share (%)", "model": "Model"},
    )
    fig_trend.update_layout(
        **chart_layout(height=300),
        yaxis=dict(title="Token Share (%)", range=[0, 100]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1,
                    bgcolor="rgba(0,0,0,0)", font=dict(color="#7A8899", size=11)),
    )
    st.plotly_chart(fig_trend, use_container_width=True)

# --- 30-day cost forecast ---
_fc_df = forecast_daily_cost(daily) if not daily.empty else None
if _fc_df is not None and not _fc_df.empty:
    st.divider()
    st.subheader("30-Day Cost Forecast")
    _hist = _fc_df[~_fc_df["is_forecast"]]
    _fcast = _fc_df[_fc_df["is_forecast"]]
    _fig_fc = go.Figure()
    _fig_fc.add_trace(go.Scatter(
        x=_hist["date"], y=_hist["cost_usd"],
        mode="lines+markers", name="Actual",
        line=dict(color=COST_COLOR, width=2), marker=dict(size=4),
    ))
    _fig_fc.add_trace(go.Scatter(
        x=_fcast["date"], y=_fcast["cost_usd"],
        mode="lines", name="Forecast",
        line=dict(color=COST_COLOR, width=2, dash="dot"),
    ))
    _fig_fc.add_trace(go.Scatter(
        x=list(_fcast["date"]) + list(reversed(list(_fcast["date"]))),
        y=list(_fcast["ci_upper"]) + list(reversed(list(_fcast["ci_lower"]))),
        fill="toself", fillcolor="rgba(232,50,122,0.10)",
        line=dict(color="rgba(0,0,0,0)"), name="±1.5σ CI", showlegend=True,
    ))
    _fig_fc.update_layout(
        **chart_layout(height=300),
        yaxis_title="Cost (USD)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1,
                    bgcolor="rgba(0,0,0,0)", font=dict(color="#7A8899", size=11)),
    )
    st.plotly_chart(_fig_fc, use_container_width=True)
    _fc_30d = float(_fcast["cost_usd"].sum()) if not _fcast.empty else 0
    st.caption(f"Projected spend next 30 days: **${_fc_30d:,.2f}** (linear regression on {len(_hist)} days of history, ±1.5σ band).")

# --- Budget scenario modeler ---
_budget_sm = st.session_state.get("monthly_budget_usd", 0.0)
if not usage_df.empty and "api_key_id" in usage_df.columns:
    st.divider()
    with st.expander("Budget Scenario Modeler"):
        _n_keys = int(usage_df["api_key_id"].nunique())
        _period_days = max(1, int((end - start).total_seconds() // 86400))
        _daily_cost = summary.get("cost_usd", 0.0) / _period_days
        _per_key_daily = _daily_cost / max(1, _n_keys)
        st.caption(f"Current: {_n_keys} active API keys · avg ${_per_key_daily:.3f}/key/day")
        _add_keys = st.slider("Additional developers (API keys)", min_value=0, max_value=50, value=0,
                              key="_scenario_keys")
        _scenario_cost_mo = (_n_keys + _add_keys) * _per_key_daily * 30
        _col1, _col2 = st.columns(2)
        _col1.metric("Projected Monthly Cost", f"${_scenario_cost_mo:,.2f}",
                     delta=f"+${_add_keys * _per_key_daily * 30:,.2f}" if _add_keys else None)
        if _budget_sm > 0:
            _col2.metric("vs Budget", f"{_scenario_cost_mo / _budget_sm * 100:.0f}%",
                         delta=f"${_scenario_cost_mo - _budget_sm:+,.2f}", delta_color="inverse")

# --- Export ---
by_key = build_by_key(usage_df)
if not daily.empty or not by_key.empty:
    st.divider()
    st.subheader("Export")
    col_a, col_b = st.columns(2)
    if not daily.empty:
        with col_a:
            st.download_button(
                "⬇ Daily trend (CSV)",
                data=df_to_csv_bytes(daily),
                file_name=f"team-daily-{start.date()}-to-{end.date()}.csv",
                mime="text/csv",
            )
    if not by_key.empty:
        with col_b:
            st.download_button(
                "⬇ By API key (CSV)",
                data=df_to_csv_bytes(by_key),
                file_name=f"team-by-key-{start.date()}-to-{end.date()}.csv",
                mime="text/csv",
            )
    # Stakeholder snapshot (S24)
    from lib.anomaly import detect_anomalies, anomalies_to_df
    from lib.settings import load_settings as _ls
    _snap_settings = _ls()
    _snap_budget = float(_snap_settings.get("monthly_budget_usd", st.session_state.get("monthly_budget_usd", 0) or 0))
    _snap_anomalies = anomalies_to_df(detect_anomalies(daily)) if not daily.empty else __import__("pandas").DataFrame()
    _snap_html = generate_html_snapshot(
        daily, build_by_model(usage_df), by_key, _snap_anomalies,
        start.date(), end.date(), budget_usd=_snap_budget,
    )
    st.download_button(
        "⬇ Stakeholder snapshot (HTML)",
        data=_snap_html.encode(),
        file_name=f"claude-snapshot-{start.date()}-to-{end.date()}.html",
        mime="text/html",
    )
