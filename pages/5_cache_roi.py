import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

from lib.sidebar import render_sidebar
from lib.data import fetch_usage, build_cache_roi, build_daily_cache_roi, build_cache_efficiency_gaps, fmt_tokens, df_to_csv_bytes
from lib.utils import date_range_caption, model_color
from lib.theme import chart_layout, CHART_COLORS, ACCENT, ACCENT3
from lib.pricing import PRICING_USD_PER_M_TOKENS

st.set_page_config(page_title="Cache Savings ROI", page_icon="💰", layout="wide")
render_sidebar()
st.markdown("<h1>Cache Savings ROI</h1>", unsafe_allow_html=True)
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
    with st.spinner("Fetching usage data..."):
        usage_df = fetch_usage(admin_key, start, end)
except Exception as e:
    st.error(f"API error: {e}")
    st.stop()

if usage_df.empty:
    st.info("No usage data found for the selected period.")
    st.stop()

roi_df = build_cache_roi(usage_df, PRICING_USD_PER_M_TOKENS)

if roi_df.empty:
    st.info(
        "No cache token data found. Prompt caching savings will appear here once your team "
        "uses the [Anthropic prompt caching](https://docs.anthropic.com/en/docs/build-with-claude/prompt-caching) feature."
    )
    st.stop()

total_read_savings = roi_df["read_savings_usd"].sum()
total_write_overhead = roi_df["write_overhead_usd"].sum()
total_net = roi_df["net_savings_usd"].sum()
total_read_tokens = int(roi_df["cache_read_tokens"].sum())
total_write_tokens = int(roi_df["cache_write_tokens"].sum())

# Cache efficiency: net savings / theoretical full-input cost of cached reads
theoretical_full_cost_of_reads = sum(
    r["cache_read_tokens"] * PRICING_USD_PER_M_TOKENS.get(r["model"], {}).get("input_tokens", 0.0) / 1_000_000.0
    for _, r in roi_df.iterrows()
)
efficiency_pct = (total_net / theoretical_full_cost_of_reads * 100.0) if theoretical_full_cost_of_reads > 0 else 0.0

# --- KPI cards ---
c1, c2, c3, c4 = st.columns(4)
c1.metric("Net Savings", f"${total_net:,.2f}", help="Read savings minus write overhead")
c2.metric("Read Savings", f"${total_read_savings:,.2f}", help="Savings from cache hits vs. full input pricing")
c3.metric("Write Overhead", f"${total_write_overhead:,.2f}", help="Extra cost to create cache entries (vs. plain input)")
c4.metric("Cache Reads", fmt_tokens(total_read_tokens), help="Total cache_read_input_tokens served")

st.divider()

col_left, col_right = st.columns(2)

# --- Net savings by model ---
with col_left:
    st.subheader("Net Savings by Model")
    color_map = {m: model_color(m) for m in roi_df["model"]}
    fig = px.bar(
        roi_df, x="net_savings_usd", y="model", orientation="h",
        labels={"net_savings_usd": "Net Savings (USD)", "model": "Model"},
        color="model", color_discrete_map=color_map,
    )
    fig.update_layout(**chart_layout(height=350), showlegend=False,
                      yaxis={"categoryorder": "total ascending"})
    st.plotly_chart(fig, use_container_width=True)

# --- Read savings vs write overhead stacked ---
with col_right:
    st.subheader("Savings vs Overhead Breakdown")
    fig2 = go.Figure()
    fig2.add_trace(go.Bar(
        name="Read Savings", y=roi_df["model"], x=roi_df["read_savings_usd"],
        orientation="h", marker_color=ACCENT,
    ))
    fig2.add_trace(go.Bar(
        name="Write Overhead", y=roi_df["model"], x=-roi_df["write_overhead_usd"],
        orientation="h", marker_color=ACCENT3, opacity=0.7,
    ))
    fig2.update_layout(
        **chart_layout(height=350, barmode="relative"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1,
                    bgcolor="rgba(0,0,0,0)", font=dict(color="#7A8899", size=11)),
        yaxis={"categoryorder": "total ascending"},
        xaxis_title="USD (positive = savings, negative = overhead)",
    )
    st.plotly_chart(fig2, use_container_width=True)

# --- Daily savings trend ---
daily_roi = build_daily_cache_roi(usage_df, PRICING_USD_PER_M_TOKENS)
if not daily_roi.empty and len(daily_roi) > 1:
    st.subheader("Daily Cache Savings Trend")
    fig3 = go.Figure()
    fig3.add_trace(go.Scatter(
        x=daily_roi["date"], y=daily_roi["net_savings_usd"],
        mode="lines+markers", fill="tozeroy",
        line=dict(color=ACCENT, width=2),
        marker=dict(size=5, color=ACCENT),
        fillcolor="rgba(232,50,122,0.12)",
        name="Net Savings",
    ))
    fig3.update_layout(**chart_layout(height=280), showlegend=False,
                       yaxis_title="Net Savings (USD)")
    st.plotly_chart(fig3, use_container_width=True)

# --- Full breakdown table ---
st.subheader("Full Breakdown")
st.dataframe(
    roi_df,
    column_config={
        "model":              st.column_config.TextColumn("Model"),
        "cache_write_tokens": st.column_config.NumberColumn("Cache Writes (tokens)", format="%d"),
        "cache_read_tokens":  st.column_config.NumberColumn("Cache Reads (tokens)", format="%d"),
        "read_savings_usd":   st.column_config.NumberColumn("Read Savings", format="$%.4f",
                                  help="cache_read_tokens × (input_rate − cache_read_rate)"),
        "write_overhead_usd": st.column_config.NumberColumn("Write Overhead", format="$%.4f",
                                  help="cache_write_tokens × max(0, cache_write_rate − input_rate)"),
        "net_savings_usd":    st.column_config.NumberColumn("Net Savings", format="$%.4f"),
    },
    use_container_width=True,
    hide_index=True,
)

st.caption(
    f"Efficiency: caching saved **{efficiency_pct:.1f}%** of what those {fmt_tokens(total_read_tokens)} "
    f"cache-read tokens would have cost at full input pricing. "
    "Rates: Anthropic public pricing; see lib/pricing.py."
)

# --- Missed savings (efficiency gap detector) ---
gaps_df = build_cache_efficiency_gaps(usage_df, PRICING_USD_PER_M_TOKENS)
if not gaps_df.empty:
    st.divider()
    st.subheader("Missed Savings Opportunities")
    st.caption(
        "Keys using cache-capable models with <10% cache-read adoption. "
        "Estimated savings assume a 50% cache hit rate on uncached input tokens."
    )
    st.dataframe(
        gaps_df,
        column_config={
            "api_key_id":                   st.column_config.TextColumn("API Key"),
            "model":                        st.column_config.TextColumn("Model"),
            "uncached_input_tokens":        st.column_config.NumberColumn("Uncached Input Tokens", format="%d"),
            "estimated_missed_savings_usd": st.column_config.NumberColumn("Est. Missed Savings", format="$%.4f"),
        },
        use_container_width=True,
        hide_index=True,
    )
    total_missed = gaps_df["estimated_missed_savings_usd"].sum()
    st.info(f"Total estimated missed savings: **${total_missed:,.4f}** — enable prompt caching to capture this.")

# --- Export ---
st.divider()
st.download_button(
    "⬇ Download breakdown (CSV)",
    data=df_to_csv_bytes(roi_df),
    file_name=f"cache-roi-{start.date()}-to-{end.date()}.csv",
    mime="text/csv",
)
