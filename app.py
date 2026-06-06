import streamlit as st
from lib.sidebar import render_sidebar
from lib.utils import check_localhost_exposure

st.set_page_config(
    page_title="Claude Team Dashboard",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)

check_localhost_exposure(st)
render_sidebar()
admin_key = st.session_state.get("admin_key", "")

# ── Home page ──────────────────────────────────────────────────────────────────
st.markdown(
    "<h1 style='margin-bottom:0.1rem'>Team Dashboard</h1>"
    "<p style='color:#6B7280;font-size:0.85rem;margin-top:0;margin-bottom:1.5rem'>"
    "Claude API usage &amp; cost monitor</p>",
    unsafe_allow_html=True,
)

if not admin_key:
    st.info("Enter your Anthropic Admin API key in the sidebar to get started.")
else:
    st.success("Connected — navigate using the sidebar.")

st.divider()

cols = st.columns(4)
pages = [
    ("Team Overview",    "Aggregate tokens, cost, daily trends, model & workspace breakdown"),
    ("Individual Usage", "Per-API-key token breakdown ranked by consumption"),
    ("Claude Code",      "Per-developer Claude Code CLI utilization"),
    ("Web Usage (CSV)",  "Claude.ai chat usage imported from a CSV export"),
]
for col, (title, desc) in zip(cols, pages):
    col.markdown(
        f"<div style='background:#FFFFFF;border:1px solid #E2E5E9;border-top:3px solid #E8327A;"
        f"border-radius:8px;padding:1rem 1.1rem;height:100%;box-shadow:0 1px 4px rgba(0,0,0,0.06)'>"
        f"<div style='font-size:0.68rem;text-transform:uppercase;letter-spacing:0.1em;"
        f"color:#6B7280;font-weight:600;margin-bottom:0.4rem'>{title}</div>"
        f"<div style='font-size:0.85rem;color:#1A1A2E;line-height:1.45'>{desc}</div>"
        f"</div>",
        unsafe_allow_html=True,
    )
