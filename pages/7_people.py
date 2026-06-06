import calendar
import pandas as pd
import streamlit as st
import plotly.express as px
from datetime import datetime, timedelta, timezone

from lib.sidebar import render_sidebar
from lib.data import (
    fetch_usage_shared, fetch_claude_code, build_by_key, fmt_tokens, df_to_csv_bytes,
    build_person_model_breakdown, build_person_weekly_trend,
)
from lib.identity import load_identity_map, build_unified_view, IDENTITY_MAP_TEMPLATE
from lib.utils import date_range_caption, model_color
from lib.theme import chart_layout, CHART_COLORS
from lib.pricing import PRICING_USD_PER_M_TOKENS

st.set_page_config(page_title="People", page_icon="👥", layout="wide")
render_sidebar()
st.markdown("<h1>People</h1>", unsafe_allow_html=True)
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

# --- Identity map ---
identity_map = load_identity_map()
has_map = bool(identity_map)

if not has_map:
    st.info(
        "No `identity_map.yaml` found at the project root. "
        "Without it, this page shows API keys as the person unit — "
        "Claude Code and web CSV usage cannot be joined to the same person. "
        "Download the template below to get started."
    )
    st.download_button(
        "⬇ Download identity_map.yaml template",
        data=IDENTITY_MAP_TEMPLATE.encode(),
        file_name="identity_map.yaml",
        mime="text/yaml",
    )

# --- Fetch data ---
try:
    with st.spinner("Fetching usage data..."):
        usage_df = fetch_usage_shared(admin_key, start, end)
except Exception as e:
    st.error(f"API error: {e}")
    st.stop()

by_key_df = build_by_key(usage_df, pricing=PRICING_USD_PER_M_TOKENS) if not usage_df.empty else pd.DataFrame()

cc_df = pd.DataFrame()
try:
    cc_df = fetch_claude_code(admin_key, start, end)
except Exception:
    pass  # optional; don't block the page

csv_df = st.session_state.get("csv_df")
csv_df = csv_df if isinstance(csv_df, pd.DataFrame) else pd.DataFrame()

unified = build_unified_view(by_key_df, cc_df, csv_df, identity_map)

# --- Week-over-week delta (prior period, same duration) ---
_period_days = max(1, int((end - start).total_seconds() // 86400))
_prior_start = start - timedelta(days=_period_days)
_prior_end = start - timedelta(days=1)
_prior_usage = pd.DataFrame()
try:
    _prior_usage = fetch_usage_shared(admin_key, _prior_start, _prior_end)
except Exception:
    pass
if not _prior_usage.empty and not unified.empty and "name" in unified.columns:
    _prior_by_key = build_by_key(_prior_usage, pricing=PRICING_USD_PER_M_TOKENS)
    _prior_unified = build_unified_view(_prior_by_key, pd.DataFrame(), pd.DataFrame(), identity_map)
    if not _prior_unified.empty and "name" in _prior_unified.columns:
        _slim = _prior_unified[
            ["name"] + [c for c in ["api_total_tokens", "api_cost_usd_est"] if c in _prior_unified.columns]
        ].rename(columns={"api_total_tokens": "_pt", "api_cost_usd_est": "_pc"})
        unified = unified.merge(_slim, on="name", how="left")
        if "api_total_tokens" in unified.columns and "_pt" in unified.columns:
            unified["delta_tokens_pct"] = ((unified["api_total_tokens"] - unified["_pt"]) / unified["_pt"].replace(0, None) * 100).round(1)
        if "api_cost_usd_est" in unified.columns and "_pc" in unified.columns:
            unified["delta_cost_pct"] = ((unified["api_cost_usd_est"] - unified["_pc"]) / unified["_pc"].replace(0, None) * 100).round(1)
        unified = unified.drop(columns=["_pt", "_pc"], errors="ignore")

# Per-person projected monthly spend
if "api_cost_usd_est" in unified.columns and _period_days > 0:
    _fc_now = datetime.now(tz=timezone.utc)
    _fc_days_in_month = calendar.monthrange(_fc_now.year, _fc_now.month)[1]
    unified["projected_monthly_usd"] = (
        (unified["api_cost_usd_est"] / _period_days * _fc_days_in_month).round(2)
    )

if unified.empty:
    st.info("No data to show. Check that your Admin API key has data and that identity_map.yaml is correctly configured.")
    st.stop()

# --- KPI ---
c1, c2, c3, c4 = st.columns(4)
c1.metric("People", len(unified))
total_api = int(unified["api_total_tokens"].sum(skipna=True)) if "api_total_tokens" in unified.columns else 0
total_cc  = int(unified["cc_total_tokens"].sum(skipna=True))  if "cc_total_tokens"  in unified.columns else 0
total_web = int(unified["web_total_tokens"].sum(skipna=True)) if "web_total_tokens" in unified.columns else 0
c2.metric("API Tokens", fmt_tokens(total_api))
c3.metric("CC Tokens",  fmt_tokens(total_cc))
c4.metric("Web Tokens", fmt_tokens(total_web))

st.divider()

# --- Model mix per person ---
_model_breakdown = build_person_model_breakdown(usage_df, identity_map)
if not _model_breakdown.empty:
    st.subheader("Model Mix per Person")
    _color_map_mb = {m: model_color(m) for m in _model_breakdown["model"].unique()}
    fig_mb = px.bar(
        _model_breakdown, x="name", y="pct_share", color="model",
        color_discrete_map=_color_map_mb,
        labels={"name": "Person", "pct_share": "Token Share (%)", "model": "Model"},
    )
    fig_mb.update_layout(
        **chart_layout(height=350), barmode="stack",
        yaxis=dict(title="Token Share (%)", range=[0, 100]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1,
                    bgcolor="rgba(0,0,0,0)", font=dict(color="#7A8899", size=11)),
    )
    st.plotly_chart(fig_mb, use_container_width=True)

# --- Total tokens per person ---
if "total_tokens" in unified.columns:
    label_col = "name" if "name" in unified.columns else unified.columns[0]
    st.subheader("Total Tokens per Person (All Sources)")
    top = unified.head(20)
    fig = px.bar(
        top, x="total_tokens", y=label_col, orientation="h",
        labels={"total_tokens": "Total Tokens", label_col: "Person"},
        color_discrete_sequence=[CHART_COLORS[0]],
    )
    fig.update_layout(**chart_layout(height=max(300, len(top) * 30)),
                      showlegend=False, yaxis={"categoryorder": "total ascending"})
    st.plotly_chart(fig, use_container_width=True)

# --- Weekly usage trend (top 5) ---
_person_trend = build_person_weekly_trend(usage_df, identity_map)
if not _person_trend.empty:
    st.subheader("Weekly Usage Trend (Top 5)")
    fig_pt = px.line(
        _person_trend, x="week_start", y="total_tokens", color="name",
        labels={"week_start": "Week", "total_tokens": "Total Tokens", "name": "Person"},
        color_discrete_sequence=CHART_COLORS,
    )
    fig_pt.update_layout(
        **chart_layout(height=300),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1,
                    bgcolor="rgba(0,0,0,0)", font=dict(color="#7A8899", size=11)),
    )
    st.plotly_chart(fig_pt, use_container_width=True)

# --- Team grouping toggle ---
_has_teams = "team" in unified.columns and unified["team"].notna().any()
_group_by_team = st.toggle("Group by team", value=False) if _has_teams else False

if _group_by_team:
    _num_cols = [c for c in ["api_total_tokens", "api_cost_usd_est", "cc_total_tokens",
                              "cc_active_days", "web_total_tokens", "total_tokens"] if c in unified.columns]
    _team_df = unified.groupby("team")[_num_cols].sum(numeric_only=True).reset_index()
    _people_counts = unified.groupby("team")["name"].count().rename("people").reset_index()
    _team_df = _team_df.merge(_people_counts, on="team")
    st.subheader("By Team")
    st.dataframe(_team_df, use_container_width=True, hide_index=True)
    st.divider()

# --- Full table ---
st.subheader("Full Breakdown")
display_cols = [c for c in [
    "name", "email", "api_key_ids",
    "api_total_tokens", "delta_tokens_pct",
    "api_cost_usd_est", "delta_cost_pct",
    "projected_monthly_usd",
    "cc_total_tokens", "cc_active_days",
    "web_total_tokens", "total_tokens",
] if c in unified.columns]

_prior_label = f"vs prior {_period_days}d"
col_config = {
    "name":             st.column_config.TextColumn("Name"),
    "email":            st.column_config.TextColumn("Email"),
    "api_key_ids":      st.column_config.TextColumn("API Key(s)"),
    "api_total_tokens": st.column_config.NumberColumn("API Tokens", format="%d"),
    "delta_tokens_pct": st.column_config.NumberColumn(f"Δ Tokens % ({_prior_label})", format="%.1f%%"),
    "api_cost_usd_est": st.column_config.NumberColumn("Est. API Cost", format="$%.2f"),
    "delta_cost_pct":      st.column_config.NumberColumn(f"Δ Cost % ({_prior_label})", format="%.1f%%"),
    "projected_monthly_usd": st.column_config.NumberColumn(
        "Projected Monthly (est.)", format="$%.2f",
        help=f"avg daily API cost × {calendar.monthrange(datetime.now().year, datetime.now().month)[1]} days in month",
    ),
    "cc_total_tokens":  st.column_config.NumberColumn("CC Tokens", format="%d",
                            help="Claude Code usage tokens"),
    "cc_active_days":   st.column_config.NumberColumn("CC Active Days", format="%d"),
    "web_total_tokens": st.column_config.NumberColumn("Web Tokens", format="%d",
                            help="claude.ai CSV usage tokens"),
    "total_tokens":     st.column_config.NumberColumn("Total Tokens", format="%d"),
}
st.dataframe(
    unified[display_cols],
    column_config={k: v for k, v in col_config.items() if k in display_cols},
    use_container_width=True,
    hide_index=True,
)

# --- Data source status ---
with st.expander("Data source status"):
    for label, status in [
        ("API usage",    "✅" if not by_key_df.empty else "⚠️ No data"),
        ("Claude Code",  "✅" if not cc_df.empty else "⚠️ No data (ensure CC seats are enabled)"),
        ("Web CSV",      "✅" if not csv_df.empty else "⚠️ Not uploaded (go to Web Usage → CSV Import)"),
        ("Identity map", f"✅ {len(identity_map)} entries" if has_map else "⚠️ Not configured"),
    ]:
        st.write(f"**{label}**: {status}")

# --- Export ---
st.divider()
_exp1, _exp2 = st.columns(2)
with _exp1:
    st.download_button(
        "⬇ Download unified view (CSV)",
        data=df_to_csv_bytes(unified[display_cols]),
        file_name=f"people-{start.date()}-to-{end.date()}.csv",
        mime="text/csv",
    )
with _exp2:
    _alloc_cols = [c for c in ["name", "email", "api_cost_usd_est", "cc_total_tokens", "web_total_tokens", "total_tokens"] if c in unified.columns]
    _alloc_df = unified[_alloc_cols].copy()
    _alloc_df["period_start"] = start.date()
    _alloc_df["period_end"] = end.date()
    _num_alloc = [c for c in _alloc_cols if c not in ("name", "email")]
    if _num_alloc:
        _alloc_df = _alloc_df[_alloc_df[_num_alloc].fillna(0).sum(axis=1) > 0]
    st.download_button(
        "⬇ Cost allocation report (CSV)",
        data=df_to_csv_bytes(_alloc_df),
        file_name=f"people-cost-{start.date()}-to-{end.date()}.csv",
        mime="text/csv",
    )
