"""Cost Chargeback — per-team cost allocation for finance reporting."""
from __future__ import annotations

import calendar
from datetime import datetime, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from lib.data import (
    build_by_key,
    fetch_cost_shared,
    fetch_usage_shared,
    fmt_tokens,
    df_to_csv_bytes,
)
from lib.identity import build_unified_view, load_identity_map
from lib.pricing import PRICING_USD_PER_M_TOKENS
from lib.sidebar import render_sidebar
from lib.theme import CHART_COLORS, chart_layout

st.set_page_config(page_title="Cost Chargeback", page_icon="💳", layout="wide")
render_sidebar()
st.markdown("<h1>Cost Chargeback</h1>", unsafe_allow_html=True)

if "admin_key" not in st.session_state or not st.session_state.admin_key:
    st.warning("Enter your Admin API key in the sidebar to load data.")
    st.stop()

admin_key = st.session_state.admin_key
start = st.session_state.start_date
end = st.session_state.end_date

period_days = max(1, int((end - start).total_seconds() // 86400))
_now = datetime.now(tz=timezone.utc)
days_in_month = calendar.monthrange(_now.year, _now.month)[1]

try:
    with st.spinner("Loading…"):
        usage_df = fetch_usage_shared(admin_key, start, end)
        cost_df = fetch_cost_shared(admin_key, start, end)
except Exception as e:
    st.error(f"API error: {e}")
    st.stop()

identity_map = load_identity_map()

if not identity_map:
    st.warning(
        "No `identity_map.yaml` found. Team-based chargeback requires mapping API keys to teams. "
        "Configure it in the **Settings** page or download the template from the **People** page."
    )

if usage_df.empty:
    st.info("No usage data for the selected period.")
    st.stop()

# ── Build unified view with imputed per-key costs ─────────────────────────────
by_key_df = build_by_key(usage_df, pricing=PRICING_USD_PER_M_TOKENS)
cc_df: pd.DataFrame = st.session_state.get("cc_df", pd.DataFrame())
csv_df: pd.DataFrame = st.session_state.get("csv_df", pd.DataFrame())
unified = build_unified_view(by_key_df, cc_df, csv_df, identity_map)

_cost_col = "api_cost_usd_est" if "api_cost_usd_est" in unified.columns else None
_tok_col = "api_total_tokens" if "api_total_tokens" in unified.columns else None
total_cost = float(unified[_cost_col].sum()) if _cost_col and not unified.empty else 0.0
has_teams = "team" in unified.columns and unified["team"].notna().any()

st.caption(
    f"{start.strftime('%b %d')} – {end.strftime('%b %d, %Y')}  ·  "
    f"Total estimated cost: **${total_cost:,.2f}**"
)

# ── Team allocation table ──────────────────────────────────────────────────────
if has_teams and _cost_col:
    grp_cols = [c for c in [_cost_col, _tok_col, "cc_total_tokens", "total_tokens"]
                if c and c in unified.columns]
    team_df = (
        unified.groupby("team")[grp_cols].sum(numeric_only=True)
        .reset_index()
        .sort_values(_cost_col, ascending=False)
    )
    team_df = team_df.merge(
        unified.groupby("team")["name"].count().rename("People").reset_index(),
        on="team",
    )
    team_df["% of Total"] = (
        (team_df[_cost_col] / total_cost * 100).round(1) if total_cost > 0 else 0.0
    )
    team_df["Monthly Run Rate"] = (team_df[_cost_col] / period_days * days_in_month).round(2)

    display = team_df.rename(columns={
        "team": "Team",
        _cost_col: "Est. Cost (USD)",
        _tok_col: "API Tokens",
        "total_tokens": "Total Tokens",
    })
    disp_cols = [c for c in ["Team", "Est. Cost (USD)", "% of Total", "Monthly Run Rate",
                              "People", "API Tokens"] if c in display.columns]
    st.dataframe(
        display[disp_cols],
        column_config={
            "Est. Cost (USD)": st.column_config.NumberColumn("Est. Cost (USD)", format="$%.2f"),
            "% of Total": st.column_config.NumberColumn("% of Total", format="%.1f%%"),
            "Monthly Run Rate": st.column_config.NumberColumn(
                "Monthly Run Rate", format="$%.2f",
                help=f"Projected monthly at current daily rate ({days_in_month}-day month).",
            ),
            "People": st.column_config.NumberColumn("People", format="%d"),
        },
        use_container_width=True,
        hide_index=True,
    )

    st.divider()

    # ── Charts ─────────────────────────────────────────────────────────────────
    col_bar, col_pie = st.columns(2)
    colors = CHART_COLORS[: len(team_df)]

    with col_bar:
        fig_bar = go.Figure(go.Bar(
            x=team_df["team"], y=team_df[_cost_col],
            marker_color=colors,
            text=[f"${v:,.2f}" for v in team_df[_cost_col]],
            textposition="outside",
        ))
        fig_bar.update_layout(
            **chart_layout(height=280),
            yaxis_title="Est. Cost (USD)", xaxis_title=None,
            margin=dict(t=24, b=40, l=56, r=12),
        )
        st.markdown("**Cost by team**")
        st.plotly_chart(fig_bar, use_container_width=True, config={"displayModeBar": False})

    with col_pie:
        fig_pie = go.Figure(go.Pie(
            labels=team_df["team"],
            values=team_df[_cost_col],
            hole=0.45,
            marker_colors=colors,
            textinfo="percent+label",
            hovertemplate="%{label}: $%{value:,.2f} (%{percent})<extra></extra>",
        ))
        fig_pie.update_layout(
            **chart_layout(height=280),
            margin=dict(t=24, b=24, l=24, r=24),
            showlegend=False,
        )
        st.markdown("**Share of total spend**")
        st.plotly_chart(fig_pie, use_container_width=True, config={"displayModeBar": False})

    st.divider()
else:
    if not has_teams:
        st.info(
            "Add `team:` fields to `identity_map.yaml` to see team-level chargeback. "
            "Showing per-person breakdown below."
        )

# ── Per-person breakdown ───────────────────────────────────────────────────────
with st.expander("Per-person breakdown", expanded=not has_teams):
    if _cost_col in unified.columns and total_cost > 0:
        unified = unified.copy()
        unified["% of Total"] = (unified[_cost_col] / total_cost * 100).round(1)
    person_cols = [c for c in ["name", "email", "team", _cost_col, "% of Total",
                                _tok_col, "total_tokens"] if c and c in unified.columns]
    st.dataframe(
        unified[person_cols].sort_values(_cost_col, ascending=False)
        if _cost_col else unified[person_cols],
        use_container_width=True, hide_index=True,
    )

# ── Export ─────────────────────────────────────────────────────────────────────
st.divider()
exp_a, exp_b = st.columns(2)

if has_teams and _cost_col:
    chargeback_csv = team_df[["team", _cost_col, "% of Total", "Monthly Run Rate", "People"]].copy()
    chargeback_csv["period_start"] = start.date()
    chargeback_csv["period_end"] = end.date()
    chargeback_csv["month"] = start.strftime("%Y-%m")
    chargeback_csv = chargeback_csv.rename(columns={
        _cost_col: "cost_usd_est",
        "% of Total": "pct_of_total",
        "Monthly Run Rate": "monthly_run_rate_usd",
    })
    with exp_a:
        st.download_button(
            "⬇ Team chargeback report (CSV)",
            data=df_to_csv_bytes(chargeback_csv),
            file_name=f"chargeback-teams-{start.strftime('%Y-%m')}.csv",
            mime="text/csv",
        )

person_export = unified[
    [c for c in ["name", "email", "team", _cost_col, "total_tokens"]
     if c and c in unified.columns]
].copy()
person_export["period_start"] = start.date()
person_export["period_end"] = end.date()
with exp_b:
    st.download_button(
        "⬇ Per-person allocation (CSV)",
        data=df_to_csv_bytes(person_export),
        file_name=f"chargeback-people-{start.date()}-to-{end.date()}.csv",
        mime="text/csv",
    )
