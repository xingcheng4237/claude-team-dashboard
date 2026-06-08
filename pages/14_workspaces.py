"""Workspace Comparison — fetch and compare spend/usage across all configured orgs."""
from __future__ import annotations

from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from lib.anomaly import detect_anomalies
from lib.data import (
    build_daily_trend,
    build_team_summary,
    fetch_cost,
    fetch_usage,
    fmt_tokens,
    df_to_csv_bytes,
)
from lib.settings import load_settings
from lib.sidebar import render_sidebar
from lib.theme import CHART_COLORS, chart_layout

st.set_page_config(page_title="Workspace Comparison", page_icon="🌐", layout="wide")
render_sidebar()
st.markdown("<h1>Workspace Comparison</h1>", unsafe_allow_html=True)

settings = load_settings()
orgs: list[dict] = settings.get("orgs", [])
org_budgets: dict[str, float] = settings.get("org_budgets", {})

if not orgs:
    st.info(
        "No workspaces configured yet. "
        "Go to **Settings → Organisations** and add entries in the format:\n\n"
        "`Workspace Name: sk-ant-admin...`"
    )
    st.stop()

if "admin_key" not in st.session_state or not st.session_state.admin_key:
    st.warning("Enter your Admin API key in the sidebar to load data.")
    st.stop()

start = st.session_state.start_date
end = st.session_state.end_date

st.caption(f"Period: {start.strftime('%b %d')} – {end.strftime('%b %d, %Y')} · {len(orgs)} workspace(s)")

# ── Fetch data for each org ────────────────────────────────────────────────────
rows: list[dict] = []
per_org_daily: dict[str, pd.DataFrame] = {}

with st.spinner(f"Fetching data for {len(orgs)} workspace(s)…"):
    for org in orgs:
        name = org.get("name", "Unknown")
        key = org.get("admin_key", "").strip()
        if not key:
            rows.append({"Workspace": name, "Spend (USD)": None, "Tokens": None,
                         "Active Keys": None, "Anomalies": None, "_error": "No key configured"})
            continue
        try:
            u = fetch_usage(key, start, end)
            c = fetch_cost(key, start, end)
            summ = build_team_summary(u, c)
            daily = build_daily_trend(u, c)
            per_org_daily[name] = daily

            anomaly_count = 0
            if not daily.empty and len(daily) >= 3:
                cutoff = end.date() - timedelta(days=30)
                recent = daily[daily["date"] >= cutoff]
                if len(recent) >= 3:
                    anomaly_count = len(detect_anomalies(
                        recent,
                        sigma=float(settings.get("anomaly_sigma", 2.0)),
                        threshold_usd=float(settings.get("anomaly_threshold_usd", 0.0)),
                    ))

            row: dict = {
                "Workspace": name,
                "Spend (USD)": round(summ["cost_usd"], 2),
                "Tokens": summ["total_tokens"],
                "Active Keys": summ["active_keys"],
                "Anomalies": anomaly_count,
                "_error": None,
            }
            budget = org_budgets.get(name, 0.0)
            if budget > 0:
                row["Budget (USD)"] = budget
                row["Budget Used %"] = round(summ["cost_usd"] / budget * 100, 1)
            rows.append(row)
        except Exception as exc:
            rows.append({"Workspace": name, "Spend (USD)": None, "Tokens": None,
                         "Active Keys": None, "Anomalies": None, "_error": str(exc)})

# ── Error banner ───────────────────────────────────────────────────────────────
df_all = pd.DataFrame(rows)
for _, err in df_all[df_all["_error"].notna() & (df_all["_error"] != "")].iterrows():
    st.error(f"**{err['Workspace']}**: {err['_error']}")

ok = df_all[df_all["_error"].isna() | (df_all["_error"] == "")].drop(columns=["_error"], errors="ignore")
if ok.empty:
    st.stop()

# ── Totals row ─────────────────────────────────────────────────────────────────
num_cols = [c for c in ["Spend (USD)", "Tokens", "Active Keys", "Anomalies"] if c in ok.columns]
total_row = {c: ok[c].sum() for c in num_cols}
total_row["Workspace"] = "**Total**"
display_df = pd.concat([ok[["Workspace"] + num_cols], pd.DataFrame([total_row])], ignore_index=True)

def _fmt(row: pd.Series) -> dict:
    out: dict = {"Workspace": row["Workspace"]}
    if "Spend (USD)" in row and row["Spend (USD)"] is not None:
        out["Spend (USD)"] = f"${row['Spend (USD)']:,.2f}"
    if "Tokens" in row and row["Tokens"] is not None:
        out["Tokens"] = fmt_tokens(int(row["Tokens"]))
    if "Active Keys" in row and row["Active Keys"] is not None:
        out["Active Keys"] = str(int(row["Active Keys"]))
    if "Anomalies" in row and row["Anomalies"] is not None:
        out["Anomalies"] = str(int(row["Anomalies"]))
    return out

st.dataframe(display_df.apply(_fmt, axis=1, result_type="expand"), use_container_width=True, hide_index=True)

st.divider()

# ── Bar charts: spend + tokens ─────────────────────────────────────────────────
spend_ok = ok[ok["Spend (USD)"].notna() & (ok["Spend (USD)"] > 0)]
if not spend_ok.empty:
    col_a, col_b = st.columns(2)
    colors = CHART_COLORS[: len(spend_ok)]

    with col_a:
        fig_s = go.Figure(go.Bar(
            x=spend_ok["Workspace"], y=spend_ok["Spend (USD)"],
            marker_color=colors,
            text=[f"${v:,.2f}" for v in spend_ok["Spend (USD)"]],
            textposition="outside",
        ))
        fig_s.update_layout(
            **chart_layout(height=260),
            yaxis_title="Cost (USD)", xaxis_title=None,
            margin=dict(t=24, b=40, l=56, r=12),
        )
        st.markdown("**Spend by workspace**")
        st.plotly_chart(fig_s, use_container_width=True, config={"displayModeBar": False})

    with col_b:
        tok_ok = ok[ok["Tokens"].notna() & (ok["Tokens"] > 0)]
        if not tok_ok.empty:
            fig_t = go.Figure(go.Bar(
                x=tok_ok["Workspace"], y=tok_ok["Tokens"],
                marker_color=CHART_COLORS[: len(tok_ok)],
                text=[fmt_tokens(int(v)) for v in tok_ok["Tokens"]],
                textposition="outside",
            ))
            fig_t.update_layout(
                **chart_layout(height=260),
                yaxis_title="Total Tokens", xaxis_title=None,
                margin=dict(t=24, b=40, l=56, r=12),
            )
            st.markdown("**Tokens by workspace**")
            st.plotly_chart(fig_t, use_container_width=True, config={"displayModeBar": False})

# ── Daily spend overlay ────────────────────────────────────────────────────────
if len(per_org_daily) >= 2:
    st.divider()
    st.markdown("**Daily spend — all workspaces**")
    fig_d = go.Figure()
    for i, (org_name, daily) in enumerate(per_org_daily.items()):
        if daily.empty or "cost_usd" not in daily.columns:
            continue
        d = daily.sort_values("date")
        fig_d.add_trace(go.Scatter(
            x=d["date"], y=d["cost_usd"],
            mode="lines", name=org_name,
            line=dict(color=CHART_COLORS[i % len(CHART_COLORS)], width=2),
            hovertemplate=f"{org_name} %{{x|%b %d}}: $%{{y:,.2f}}<extra></extra>",
        ))
    fig_d.update_layout(
        **chart_layout(height=260),
        yaxis_title="Cost (USD)",
        margin=dict(t=16, b=40, l=56, r=12),
    )
    st.plotly_chart(fig_d, use_container_width=True, config={"displayModeBar": False})

# ── Export ─────────────────────────────────────────────────────────────────────
st.divider()
st.download_button(
    "⬇ Export comparison (CSV)",
    data=df_to_csv_bytes(ok.drop(columns=["_error"], errors="ignore")),
    file_name=f"workspace-comparison-{start.date()}-to-{end.date()}.csv",
    mime="text/csv",
)
