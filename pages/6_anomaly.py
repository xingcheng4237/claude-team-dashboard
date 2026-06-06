import logging
import os

import streamlit as st
import plotly.graph_objects as go

from lib.sidebar import render_sidebar
from lib.data import fetch_usage_shared, fetch_cost_shared, build_daily_trend, df_to_csv_bytes
from lib.anomaly import detect_anomalies, anomalies_to_df, detect_anomalies_by_group
from lib.notify import send_slack, format_digest
from lib.pricing import PRICING_USD_PER_M_TOKENS, compute_row_cost
from lib.utils import date_range_caption
from lib.theme import chart_layout, ACCENT, COST_COLOR

logger = logging.getLogger(__name__)

st.set_page_config(page_title="Spend Anomalies", page_icon="🔔", layout="wide")
render_sidebar()
st.markdown("<h1>Spend Anomalies</h1>", unsafe_allow_html=True)
st.caption(date_range_caption(
    st.session_state.get("start_date"),
    st.session_state.get("end_date"),
))

if "admin_key" not in st.session_state or not st.session_state.admin_key:
    st.warning("Enter your Admin API key in the sidebar to load data.")
    st.stop()

admin_key = st.session_state.admin_key
start = st.session_state.start_date
end = st.session_state.end_date

try:
    with st.spinner("Fetching usage and cost data..."):
        usage_df = fetch_usage_shared(admin_key, start, end)
        cost_df = fetch_cost_shared(admin_key, start, end)
except Exception as e:
    st.error(f"API error: {e}")
    st.stop()

if usage_df.empty:
    st.info("No usage data found for the selected period.")
    st.stop()

daily = build_daily_trend(usage_df, cost_df)

if daily.empty or daily["cost_usd"].sum() == 0:
    st.info(
        "No cost data available for anomaly detection. "
        "Cost data may lag up to 24 hours — try a date range ending yesterday or earlier."
    )
    st.stop()

# --- Controls ---
with st.expander("Detection settings", expanded=False):
    col_a, col_b = st.columns(2)
    with col_a:
        sigma = st.slider("Sigma threshold (σ)", min_value=1.0, max_value=4.0,
                          value=st.session_state.get("anomaly_sigma", 2.0), step=0.5,
                          key="anomaly_sigma",
                          help="Flag days more than this many standard deviations above the 7-day rolling mean.")
        window = st.slider("Rolling window (days)", min_value=3, max_value=14,
                           value=st.session_state.get("anomaly_window", 7),
                           key="anomaly_window",
                           help="Number of preceding days used to compute the baseline mean and std.")
    with col_b:
        threshold_usd = st.number_input(
            "Minimum anomaly cost (USD)",
            min_value=0.0,
            value=st.session_state.get("anomaly_threshold_usd", float(os.environ.get("ANOMALY_THRESHOLD_USD", "0"))),
            step=1.0,
            key="anomaly_threshold_usd",
            help="Days below this absolute cost are not flagged, even if statistically unusual.",
        )

events = detect_anomalies(daily, window=window, sigma=sigma, threshold_usd=threshold_usd)
anomaly_df = anomalies_to_df(events)

# --- KPI ---
c1, c2, c3 = st.columns(3)
c1.metric("Anomalous Days", len(events))
c2.metric("Total Spend (period)", f"${daily['cost_usd'].sum():,.2f}")
if events:
    peak = max(events, key=lambda e: e.cost_usd)
    c3.metric("Peak Anomaly", f"${peak.cost_usd:,.2f}", delta=f"{peak.z_score:+.1f}σ")
else:
    c3.metric("Peak Anomaly", "—")

st.divider()

# --- Chart: daily spend with anomaly markers ---
st.subheader("Daily Spend with Anomaly Markers")
fig = go.Figure()
fig.add_trace(go.Bar(
    x=daily["date"], y=daily["cost_usd"],
    marker_color=COST_COLOR, name="Daily Cost (USD)", opacity=0.7,
))
if not anomaly_df.empty:
    fig.add_trace(go.Scatter(
        x=anomaly_df["date"], y=anomaly_df["cost_usd"],
        mode="markers", marker=dict(color=ACCENT, size=14, symbol="circle-open", line=dict(width=3)),
        name="Anomaly",
    ))
fig.update_layout(
    **chart_layout(height=360),
    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1,
                bgcolor="rgba(0,0,0,0)", font=dict(color="#7A8899", size=11)),
    yaxis_title="Cost (USD)",
)
st.plotly_chart(fig, use_container_width=True)

# --- Anomaly table ---
st.subheader("Flagged Days")
if anomaly_df.empty:
    st.info(
        f"No anomalies detected with σ={sigma:.1f} and window={window}d. "
        "Try reducing the threshold or extending the date range."
    )
else:
    st.dataframe(
        anomaly_df,
        column_config={
            "date":          st.column_config.DateColumn("Date"),
            "cost_usd":      st.column_config.NumberColumn("Actual Cost", format="$%.2f"),
            "rolling_mean":  st.column_config.NumberColumn(f"{window}d Mean", format="$%.2f"),
            "rolling_std":   st.column_config.NumberColumn("Std Dev", format="$%.2f"),
            "z_score":       st.column_config.NumberColumn("Z-score", format="%.2f"),
            "threshold_usd": st.column_config.NumberColumn("Min Threshold", format="$%.2f"),
        },
        use_container_width=True,
        hide_index=True,
    )

    st.divider()

    # --- Spike breakdown per anomaly day ---
    st.subheader("Spike Breakdown")
    st.caption("Top-3 (key, model) contributors by estimated cost for each flagged day.")
    for _, _arow in anomaly_df.iterrows():
        _adate = _arow["date"]
        with st.expander(f"{_adate}  —  ${_arow['cost_usd']:.2f}  ({_arow['z_score']:.1f}σ)"):
            if not usage_df.empty and "timestamp" in usage_df.columns:
                _day_df = usage_df[usage_df["timestamp"].dt.date == _adate].copy()
                if _day_df.empty:
                    st.info("No per-key usage data found for this date (usage and cost APIs may differ by ~24h).")
                else:
                    _day_df["_cost"] = _day_df.apply(lambda r: compute_row_cost(r, PRICING_USD_PER_M_TOKENS) or 0.0, axis=1)
                    _day_total = _day_df["_cost"].sum()
                    _breakdown = (
                        _day_df.groupby(["api_key_id", "model"])["_cost"]
                        .sum().reset_index()
                        .sort_values("_cost", ascending=False)
                        .head(3)
                    )
                    _breakdown["pct_of_day"] = (_breakdown["_cost"] / _day_total * 100).round(1) if _day_total else 0.0
                    st.dataframe(
                        _breakdown.rename(columns={"_cost": "est_cost_usd"}),
                        column_config={
                            "api_key_id":   st.column_config.TextColumn("API Key"),
                            "model":        st.column_config.TextColumn("Model"),
                            "est_cost_usd": st.column_config.NumberColumn("Est. Cost", format="$%.4f"),
                            "pct_of_day":   st.column_config.NumberColumn("% of Day",  format="%.1f%%"),
                        },
                        use_container_width=True, hide_index=True,
                    )
            else:
                st.info("No usage data available for breakdown.")

    st.divider()

    # --- Notification ---
    st.subheader("Send Digest")
    slack_url = st.text_input(
        "Slack webhook URL",
        value=os.environ.get("SLACK_WEBHOOK_URL", ""),
        type="password",
        placeholder="https://hooks.slack.com/services/...",
        help="Set SLACK_WEBHOOK_URL in .env to pre-fill this.",
    )
    digest_text = format_digest(anomaly_df, start.date(), end.date())
    st.code(digest_text, language=None)

    if st.button("Send to Slack", disabled=not slack_url):
        try:
            send_slack(slack_url, digest_text)
            st.success("Digest sent to Slack.")
            logger.info("anomaly_digest_sent to_slack n_events=%d", len(events))
        except Exception as exc:
            st.error(f"Slack send failed: {exc}")

    st.divider()
    st.download_button(
        "⬇ Download anomaly report (CSV)",
        data=df_to_csv_bytes(anomaly_df),
        file_name=f"anomalies-{start.date()}-to-{end.date()}.csv",
        mime="text/csv",
    )

# --- Per-key anomaly detection ---
st.divider()
with st.expander("Per-key anomaly detection", expanded=False):
    per_key_df = detect_anomalies_by_group(
        usage_df, PRICING_USD_PER_M_TOKENS,
        window=window, sigma=sigma, threshold_usd=threshold_usd,
    )
    if per_key_df.empty:
        st.info(
            "No per-key anomalies detected with current settings. "
            "Each key needs at least window+1 days of estimated spend to produce results."
        )
    else:
        st.caption(f"{len(per_key_df)} anomalous (key, day) pair(s) detected")
        st.dataframe(
            per_key_df,
            column_config={
                "api_key_id":   st.column_config.TextColumn("API Key"),
                "date":         st.column_config.DateColumn("Date"),
                "cost_usd_est": st.column_config.NumberColumn("Est. Cost", format="$%.4f"),
                "rolling_mean": st.column_config.NumberColumn("Rolling Mean", format="$%.4f"),
                "rolling_std":  st.column_config.NumberColumn("Std Dev", format="$%.4f"),
                "z_score":      st.column_config.NumberColumn("Z-score", format="%.2f"),
            },
            use_container_width=True,
            hide_index=True,
        )
        st.download_button(
            "⬇ Download per-key anomalies (CSV)",
            data=df_to_csv_bytes(per_key_df),
            file_name=f"per-key-anomalies-{start.date()}-to-{end.date()}.csv",
            mime="text/csv",
        )
