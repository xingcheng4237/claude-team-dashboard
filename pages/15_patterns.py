import streamlit as st
import pandas as pd
import plotly.graph_objects as go

from lib.sidebar import render_sidebar
from lib.data import fetch_usage
from lib.theme import inject_css, chart_layout

st.set_page_config(page_title="Usage Patterns", page_icon="🕐", layout="wide")
inject_css()
render_sidebar()

st.markdown("<h1>Usage Patterns</h1>", unsafe_allow_html=True)
st.caption("Hourly heatmap and peak-time analysis across your API usage history.")

admin_key = st.session_state.get("admin_key", "").strip()
start_date = st.session_state.get("start_date")
end_date = st.session_state.get("end_date")

if not admin_key:
    st.info("Enter your Admin API key in the sidebar to load data.")
    st.stop()

from datetime import datetime, timezone
_start = datetime.combine(start_date, datetime.min.time()).replace(tzinfo=timezone.utc)
_end = datetime.combine(end_date, datetime.min.time()).replace(tzinfo=timezone.utc)

with st.spinner("Loading usage data..."):
    usage_df = fetch_usage(admin_key, _start, _end)

if usage_df.empty or "timestamp" not in usage_df.columns:
    st.info("No usage data available for the selected date range.")
    st.stop()

df = usage_df.copy()
ts = df["timestamp"]
if ts.dt.tz is not None:
    ts = ts.dt.tz_convert("UTC").dt.tz_localize(None)

df["hour"] = ts.dt.hour
df["dow"] = ts.dt.dayofweek  # 0=Monday … 6=Sunday
_day_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# ── Heatmap: tokens by (day-of-week, hour) ──────────────────────────────────
st.subheader("Token volume — hour × day")
heat = df.groupby(["dow", "hour"])["total_tokens"].sum().reset_index()
pivot = heat.pivot(index="dow", columns="hour", values="total_tokens").reindex(
    index=range(7), columns=range(24)
).fillna(0)

fig_heat = go.Figure(go.Heatmap(
    z=pivot.values,
    x=[f"{h:02d}:00" for h in range(24)],
    y=_day_labels,
    colorscale="Blues",
    hoverongaps=False,
    hovertemplate="<b>%{y} %{x}</b><br>%{z:,.0f} tokens<extra></extra>",
    colorbar=dict(title="Tokens"),
))
fig_heat.update_layout(**chart_layout("", height=280))
fig_heat.update_layout(margin=dict(l=50, r=20, t=30, b=40))
st.plotly_chart(fig_heat, use_container_width=True)

# ── Heatmap: cost by (day-of-week, hour) ────────────────────────────────────
if "cost_usd" in df.columns and df["cost_usd"].sum() > 0:
    st.subheader("Cost (USD) — hour × day")
    heat_cost = df.groupby(["dow", "hour"])["cost_usd"].sum().reset_index()
    pivot_cost = heat_cost.pivot(index="dow", columns="hour", values="cost_usd").reindex(
        index=range(7), columns=range(24)
    ).fillna(0)
    fig_cost = go.Figure(go.Heatmap(
        z=pivot_cost.values,
        x=[f"{h:02d}:00" for h in range(24)],
        y=_day_labels,
        colorscale="Oranges",
        hoverongaps=False,
        hovertemplate="<b>%{y} %{x}</b><br>$%{z:,.4f}<extra></extra>",
        colorbar=dict(title="USD"),
    ))
    fig_cost.update_layout(**chart_layout("", height=280))
    fig_cost.update_layout(margin=dict(l=50, r=20, t=30, b=40))
    st.plotly_chart(fig_cost, use_container_width=True)

st.divider()

# ── Peak time stats ──────────────────────────────────────────────────────────
col1, col2, col3 = st.columns(3)
hourly = df.groupby("hour")["total_tokens"].sum()
daily_vol = df.groupby("dow")["total_tokens"].sum()

peak_hour = int(hourly.idxmax()) if not hourly.empty else 0
peak_day_idx = int(daily_vol.idxmax()) if not daily_vol.empty else 0
quiet_hour = int(hourly.idxmin()) if not hourly.empty else 0

with col1:
    st.metric("Peak hour (UTC)", f"{peak_hour:02d}:00–{peak_hour+1:02d}:00")
with col2:
    st.metric("Busiest day", _day_labels[peak_day_idx])
with col3:
    st.metric("Quietest hour (UTC)", f"{quiet_hour:02d}:00–{quiet_hour+1:02d}:00")

st.divider()

# ── Hourly bar by model ──────────────────────────────────────────────────────
if "model" in df.columns:
    st.subheader("Hourly token volume by model")
    model_hourly = df.groupby(["hour", "model"])["total_tokens"].sum().reset_index()
    top_models = df.groupby("model")["total_tokens"].sum().nlargest(5).index.tolist()
    model_hourly = model_hourly[model_hourly["model"].isin(top_models)]

    import plotly.express as px
    fig_model = px.bar(
        model_hourly, x="hour", y="total_tokens", color="model",
        labels={"hour": "Hour (UTC)", "total_tokens": "Tokens", "model": "Model"},
        barmode="stack",
    )
    fig_model.update_layout(**chart_layout("", height=320))
    fig_model.update_xaxes(tickvals=list(range(0, 24, 2)), ticktext=[f"{h:02d}" for h in range(0, 24, 2)])
    st.plotly_chart(fig_model, use_container_width=True)
