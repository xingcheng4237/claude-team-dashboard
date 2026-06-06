import streamlit as st
import pandas as pd

from lib.sidebar import render_sidebar
from lib.data import fetch_usage, fmt_tokens, df_to_csv_bytes
from lib.pricing import PRICING_USD_PER_M_TOKENS
from lib.recommendations import generate_recommendations

st.set_page_config(page_title="Recommendations", page_icon="💡", layout="wide")
render_sidebar()
st.markdown("<h1>Recommendations</h1>", unsafe_allow_html=True)
st.caption("Cost optimisation opportunities based on usage patterns in the selected period.")

if "admin_key" not in st.session_state or not st.session_state.admin_key:
    st.warning("Enter your Admin API key in the sidebar to load data.")
    st.stop()

admin_key = st.session_state.admin_key
start = st.session_state.start_date
end = st.session_state.end_date

try:
    with st.spinner("Analysing usage patterns..."):
        usage_df = fetch_usage(admin_key, start, end)
except Exception as e:
    st.error(f"API error: {e}")
    st.stop()

if usage_df.empty:
    st.info("No usage data for the selected period.")
    st.stop()

recs = generate_recommendations(usage_df, PRICING_USD_PER_M_TOKENS)

# ── Summary KPIs ───────────────────────────────────────────────────────────────
total_savings = sum(r["estimated_savings_usd"] for r in recs)
n_downgrade = sum(1 for r in recs if r["type"] == "model_downgrade")
n_cache = sum(1 for r in recs if r["type"] == "cache_adoption")
n_inactive = sum(1 for r in recs if r["type"] == "inactive_key")

kpi_cols = st.columns(4)
with kpi_cols[0]:
    st.metric("Total recommendations", len(recs))
with kpi_cols[1]:
    st.metric("Est. monthly savings", f"${total_savings:,.2f}")
with kpi_cols[2]:
    st.metric("Model downgrade", n_downgrade)
with kpi_cols[3]:
    st.metric("Cache / Inactive", f"{n_cache} / {n_inactive}")

if not recs:
    st.success("No recommendations — usage looks well-optimised for the selected period.")
    st.stop()

st.divider()

# ── Model downgrade ────────────────────────────────────────────────────────────
downgrade_recs = [r for r in recs if r["type"] == "model_downgrade"]
if downgrade_recs:
    st.subheader("💰 Model Downgrade")
    st.caption("Keys using Sonnet/Opus for short-output tasks (<200 avg tokens) where Haiku would likely suffice.")
    df_d = pd.DataFrame(downgrade_recs)[["key_id", "model", "detail", "estimated_savings_usd"]]
    df_d.columns = ["Key ID", "Current Model", "Detail", "Est. Savings (USD)"]
    st.dataframe(df_d, use_container_width=True, hide_index=True)

# ── Cache adoption ─────────────────────────────────────────────────────────────
cache_recs = [r for r in recs if r["type"] == "cache_adoption"]
if cache_recs:
    st.subheader("⚡ Enable Prompt Caching")
    st.caption("Keys using cache-capable models with <10% cache read rate.")
    df_c = pd.DataFrame(cache_recs)[["key_id", "model", "detail", "estimated_savings_usd"]]
    df_c.columns = ["Key ID", "Model", "Detail", "Est. Savings (USD)"]
    st.dataframe(df_c, use_container_width=True, hide_index=True)

# ── Inactive keys ──────────────────────────────────────────────────────────────
inactive_recs = [r for r in recs if r["type"] == "inactive_key"]
if inactive_recs:
    st.subheader("🔑 Inactive Keys")
    st.caption("Keys with no activity in the last 14 days of the selected period.")
    df_i = pd.DataFrame(inactive_recs)[["key_id", "detail"]]
    df_i.columns = ["Key ID", "Note"]
    st.dataframe(df_i, use_container_width=True, hide_index=True)

st.divider()

if recs:
    st.download_button(
        "⬇ Export recommendations (CSV)",
        data=df_to_csv_bytes(pd.DataFrame(recs)),
        file_name=f"recommendations-{start.strftime('%Y%m%d')}-to-{end.strftime('%Y%m%d')}.csv",
        mime="text/csv",
    )
