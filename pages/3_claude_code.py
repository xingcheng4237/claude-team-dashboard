import streamlit as st
import plotly.express as px

from lib.sidebar import render_sidebar
from lib.data import fetch_claude_code, fmt_tokens
from lib.utils import resolve_column, date_range_caption
from lib.theme import chart_layout, CHART_COLORS, ACCENT

st.set_page_config(page_title="Claude Code Usage", page_icon="💻", layout="wide")
render_sidebar()
st.markdown("<h1>Claude Code</h1>", unsafe_allow_html=True)
st.caption(
    date_range_caption(
        st.session_state.get("start_date"),
        st.session_state.get("end_date"),
    )
    + " · The Claude Code API does not support end-date filtering — the end date set in the sidebar is not sent to the API."
)

if "admin_key" not in st.session_state or not st.session_state.admin_key:
    st.warning("Enter your Admin API key in the sidebar to load data.")
    st.stop()

admin_key = st.session_state.admin_key
start = st.session_state.start_date
end = st.session_state.end_date

with st.spinner("Fetching Claude Code data..."):
    try:
        cc_df = fetch_claude_code(admin_key, start, end)
    except Exception as e:
        st.error(f"Could not fetch Claude Code data: {e}")
        st.info("The Claude Code Analytics API may require a Claude Code seat or a specific plan. Check that your team has Claude Code enabled.")
        st.stop()

if cc_df.empty:
    st.info("No Claude Code usage data found for the selected period. Make sure your team has Claude Code seats enabled.")
    st.stop()

st.subheader("Developer Activity")

# Normalize common column names — the API may vary
user_col = resolve_column(cc_df, ["user", "email"])
tokens_col = resolve_column(cc_df, ["token"])
days_col = resolve_column(cc_df, ["active", "day"])

if user_col is None:
    st.warning("Unexpected response shape — showing raw data.")
    st.dataframe(cc_df, use_container_width=True)
    st.stop()

# Sort by tokens descending if available
sort_col = tokens_col or days_col or user_col
cc_sorted = cc_df.sort_values(sort_col, ascending=False) if sort_col in cc_df.columns else cc_df

# KPI row
c1, c2, c3 = st.columns(3)
c1.metric("Total Developers", len(cc_df))
if tokens_col:
    c2.metric("Total Tokens", fmt_tokens(int(cc_df[tokens_col].sum())))
if days_col:
    c3.metric("Total Active Days", f"{int(cc_df[days_col].sum()):,}")

st.divider()

if tokens_col:
    st.subheader("Tokens per Developer")
    fig = px.bar(
        cc_sorted.head(20), x=tokens_col, y=user_col, orientation="h",
        labels={tokens_col: "Tokens", user_col: "Developer"},
        color_discrete_sequence=[CHART_COLORS[0]],
    )
    fig.update_layout(**chart_layout(height=max(300, len(cc_sorted.head(20)) * 30)),
                      showlegend=False, yaxis={"categoryorder": "total ascending"})
    st.plotly_chart(fig, use_container_width=True)

if days_col:
    st.subheader("Active Days per Developer")
    fig2 = px.bar(
        cc_sorted.head(20), x=days_col, y=user_col, orientation="h",
        labels={days_col: "Active Days", user_col: "Developer"},
        color_discrete_sequence=[ACCENT],
    )
    fig2.update_layout(**chart_layout(height=max(300, len(cc_sorted.head(20)) * 30)),
                      showlegend=False, yaxis={"categoryorder": "total ascending"})
    st.plotly_chart(fig2, use_container_width=True)

st.subheader("Full Data")
st.dataframe(cc_sorted, use_container_width=True, hide_index=True)
