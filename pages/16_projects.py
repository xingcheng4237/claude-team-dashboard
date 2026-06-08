import streamlit as st
import plotly.express as px

from lib.sidebar import render_sidebar
from lib.data import fetch_usage
from lib.projects import build_by_project
from lib.theme import inject_css, chart_layout

st.set_page_config(page_title="Project Attribution", page_icon="🏷️", layout="wide")
inject_css()
render_sidebar()

st.markdown("<h1>Project Attribution</h1>", unsafe_allow_html=True)
st.caption(
    "Usage grouped by project label — derived from your API key annotations in Settings. "
    "Annotations like `Alice — prod-claims-ocr` are parsed to extract the project name."
)

admin_key = st.session_state.get("admin_key", "").strip()
start_date = st.session_state.get("start_date")
end_date = st.session_state.get("end_date")
annotations = st.session_state.get("key_annotations", {})

if not admin_key:
    st.info("Enter your Admin API key in the sidebar to load data.")
    st.stop()

if not annotations:
    st.info(
        "No key annotations configured. "
        "Go to **Settings → API Key Annotations** and add annotations like "
        "`sk-ant-api03-abcd: Alice — prod-claims-ocr` to enable project attribution."
    )
    st.stop()

from datetime import datetime, timezone
_start = datetime.combine(start_date, datetime.min.time()).replace(tzinfo=timezone.utc)
_end = datetime.combine(end_date, datetime.min.time()).replace(tzinfo=timezone.utc)

with st.spinner("Loading usage data..."):
    usage_df = fetch_usage(admin_key, _start, _end)

if usage_df.empty:
    st.info("No usage data available for the selected date range.")
    st.stop()

by_project = build_by_project(usage_df, annotations)

if by_project.empty:
    st.info("No usage data matched any annotated keys.")
    st.stop()

# ── KPI row ──────────────────────────────────────────────────────────────────
n_projects = by_project[by_project["project"] != "(untagged)"].shape[0]
total_tokens = int(by_project["total_tokens"].sum())
tagged_tokens = int(by_project[by_project["project"] != "(untagged)"]["total_tokens"].sum())
coverage = tagged_tokens / total_tokens * 100 if total_tokens > 0 else 0

c1, c2, c3 = st.columns(3)
c1.metric("Projects", n_projects)
c2.metric("Total tokens", f"{total_tokens:,}")
c3.metric("Tagged coverage", f"{coverage:.0f}%")

st.divider()

# ── Bar chart ────────────────────────────────────────────────────────────────
fig = px.bar(
    by_project, x="project", y="total_tokens",
    labels={"project": "Project", "total_tokens": "Tokens"},
    color="project",
    color_discrete_sequence=px.colors.qualitative.Pastel,
)
fig.update_layout(**chart_layout("Token volume by project", height=380))
fig.update_layout(showlegend=False)
st.plotly_chart(fig, use_container_width=True)

# ── Detail table ─────────────────────────────────────────────────────────────
st.subheader("Detail")
_display = by_project.copy()
_display.columns = [
    c.replace("_tokens", " tokens").replace("_", " ").title()
    for c in _display.columns
]
st.dataframe(_display, use_container_width=True, hide_index=True)

# ── Untagged warning ─────────────────────────────────────────────────────────
untagged = by_project[by_project["project"] == "(untagged)"]
if not untagged.empty:
    untagged_tokens = int(untagged["total_tokens"].sum())
    untagged_pct = untagged_tokens / total_tokens * 100 if total_tokens > 0 else 0
    if untagged_pct > 10:
        st.warning(
            f"{untagged_pct:.0f}% of tokens ({untagged_tokens:,}) are untagged. "
            "Add annotations in Settings to improve attribution coverage."
        )
