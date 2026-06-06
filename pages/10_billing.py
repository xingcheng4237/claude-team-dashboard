import streamlit as st
import plotly.graph_objects as go
from datetime import datetime, timezone

from lib.sidebar import render_sidebar
from lib.data import (
    fetch_usage, fetch_cost, fmt_tokens,
    build_monthly_trend, build_by_model, df_to_csv_bytes,
)
from lib.theme import chart_layout, COST_COLOR, CHART_COLORS, TEXT_MUTED

st.set_page_config(page_title="Billing & Finance", page_icon="💰", layout="wide")
render_sidebar()
st.markdown("<h1>Billing & Finance</h1>", unsafe_allow_html=True)

if "admin_key" not in st.session_state or not st.session_state.admin_key:
    st.warning("Enter your Admin API key in the sidebar to load data.")
    st.stop()

admin_key = st.session_state.admin_key
start = st.session_state.start_date
end = st.session_state.end_date

try:
    with st.spinner("Fetching billing data..."):
        usage_df = fetch_usage(admin_key, start, end)
        cost_df = fetch_cost(admin_key, start, end)
except Exception as e:
    st.error(f"API error: {e}")
    st.info("Check that your key is an **Admin** key (`sk-ant-admin...`).")
    st.stop()

st.caption(
    f"Period: {start.strftime('%b %d')} – {end.strftime('%b %d, %Y')} · "
    "Use sidebar 'Mo' or 'Last Mo' presets for monthly billing views."
)

if usage_df.empty:
    st.info("No usage data for the selected period.")
    st.stop()

monthly = build_monthly_trend(usage_df, cost_df)
total_cost = float(cost_df["cost_usd"].sum()) if not cost_df.empty else 0.0
total_tokens = int(usage_df["total_tokens"].sum())

# ── KPI cards ─────────────────────────────────────────────────────────────────
n_months = len(monthly)
mom_delta: float | None = None
if n_months >= 2:
    cur = float(monthly.iloc[-1]["cost_usd"])
    prev = float(monthly.iloc[-2]["cost_usd"])
    mom_delta = ((cur - prev) / prev * 100) if prev > 0 else None

kpi_cols = st.columns(4)
with kpi_cols[0]:
    st.metric("Total Spend", f"${total_cost:,.2f}")
with kpi_cols[1]:
    st.metric("Total Tokens", fmt_tokens(total_tokens))
with kpi_cols[2]:
    if n_months >= 2 and mom_delta is not None:
        st.metric(
            f"Latest Month ({monthly.iloc[-1]['month_str']})",
            f"${float(monthly.iloc[-1]['cost_usd']):,.2f}",
            delta=f"{mom_delta:+.1f}% vs prior",
            delta_color="inverse",
        )
    else:
        st.metric("Months in range", str(n_months))
with kpi_cols[3]:
    avg_cost_per_mtok = (total_cost / (total_tokens / 1_000_000)) if total_tokens > 0 else 0.0
    st.metric("Avg Cost / 1M tokens", f"${avg_cost_per_mtok:.3f}")

st.divider()

# ── Monthly spend chart ────────────────────────────────────────────────────────
if not monthly.empty:
    st.subheader("Monthly Spend")
    fig = go.Figure()
    fig.add_bar(
        x=monthly["month_str"].tolist(),
        y=monthly["cost_usd"].tolist(),
        marker_color=COST_COLOR,
        name="Spend (USD)",
        text=[f"${v:,.2f}" for v in monthly["cost_usd"]],
        textposition="outside",
    )
    fig.update_layout(
        **chart_layout(height=320),
        xaxis_title="Month",
        yaxis_title="Spend (USD)",
        showlegend=False,
    )
    st.plotly_chart(fig, use_container_width=True)

    if n_months >= 3:
        monthly = monthly.copy()
        monthly["mom_pct"] = monthly["cost_usd"].pct_change() * 100
        fig2 = go.Figure()
        fig2.add_bar(
            x=monthly["month_str"].iloc[1:].tolist(),
            y=monthly["mom_pct"].iloc[1:].tolist(),
            marker_color=[
                CHART_COLORS[2] if v < 0 else CHART_COLORS[0]
                for v in monthly["mom_pct"].iloc[1:]
            ],
            name="MoM %",
        )
        fig2.add_hline(y=0, line_color=TEXT_MUTED, line_dash="dot")
        fig2.update_layout(
            **chart_layout(height=220),
            xaxis_title="Month",
            yaxis_title="MoM change (%)",
            showlegend=False,
        )
        st.plotly_chart(fig2, use_container_width=True)

st.divider()

# ── Model breakdown ────────────────────────────────────────────────────────────
by_model = build_by_model(usage_df)
if not by_model.empty:
    st.subheader("Model Breakdown")
    display = by_model.rename(columns={
        "model": "Model",
        "input_tokens": "Input Tokens",
        "output_tokens": "Output Tokens",
        "total_tokens": "Total Tokens",
    })
    st.dataframe(display, use_container_width=True, hide_index=True)

st.divider()

# ── Invoice reconciliation ─────────────────────────────────────────────────────
st.subheader("Invoice Reconciliation")
st.caption("Enter the Anthropic invoice amount to compare against dashboard-imputed spend.")

invoice_amount = st.number_input(
    "Invoice total (USD)",
    min_value=0.0,
    value=0.0,
    step=0.01,
    format="%.2f",
    help="Paste the total from your Anthropic invoice for the same period.",
)

if invoice_amount > 0:
    variance = invoice_amount - total_cost
    variance_pct = (variance / invoice_amount * 100) if invoice_amount > 0 else 0.0
    recon_cols = st.columns(3)
    with recon_cols[0]:
        st.metric("Dashboard Estimate", f"${total_cost:,.2f}")
    with recon_cols[1]:
        st.metric("Invoice Amount", f"${invoice_amount:,.2f}")
    with recon_cols[2]:
        st.metric(
            "Variance",
            f"${variance:+,.2f}",
            delta=f"{variance_pct:+.1f}%",
            delta_color="inverse" if abs(variance_pct) > 5 else "off",
        )
    if abs(variance_pct) > 5:
        st.warning(
            f"Variance exceeds 5% (${abs(variance):,.2f}). "
            "Common causes: cost data lags up to 24h, credits/discounts not in usage data, "
            "or spend from workspaces not covered by this admin key."
        )
    elif abs(variance_pct) > 1:
        st.info(f"Small variance ({variance_pct:+.1f}%). Likely cost data lag or rounding.")
    else:
        st.success("Invoice matches dashboard estimate within 1%.")
else:
    st.caption("Enter a non-zero invoice amount above to see the reconciliation.")

st.divider()

# ── Workspace comparison (multi-org) ──────────────────────────────────────────
from lib.settings import load_settings
import pandas as pd

settings = load_settings()
orgs: list = settings.get("orgs", [])

if len(orgs) >= 2:
    st.subheader("Workspace Comparison")
    st.caption("Side-by-side spend and efficiency across all configured organisations.")

    org_summaries = []
    for org in orgs:
        name = org.get("name", "Unnamed")
        key = org.get("admin_key", "").strip()
        if not key:
            continue
        try:
            with st.spinner(f"Fetching {name}..."):
                u = fetch_usage(key, start, end)
                c = fetch_cost(key, start, end)
            spend = float(c["cost_usd"].sum()) if not c.empty else 0.0
            tokens = int(u["total_tokens"].sum()) if not u.empty else 0
            active_keys = int(u["api_key_id"].nunique()) if not u.empty and "api_key_id" in u.columns else 0
            cost_per_mtok = (spend / (tokens / 1_000_000)) if tokens > 0 else 0.0
            org_summaries.append({
                "Organisation": name,
                "Spend (USD)": f"${spend:,.2f}",
                "Tokens": fmt_tokens(tokens),
                "Active Keys": active_keys,
                "$/1M tokens": f"${cost_per_mtok:.3f}",
            })
        except Exception as exc:
            org_summaries.append({
                "Organisation": name,
                "Spend (USD)": "Error",
                "Tokens": str(exc)[:60],
                "Active Keys": "—",
                "$/1M tokens": "—",
            })

    if org_summaries:
        st.dataframe(pd.DataFrame(org_summaries), use_container_width=True, hide_index=True)
elif len(orgs) == 1:
    st.info("Add a second organisation in **Settings → Organisations** to enable workspace comparison.")

st.divider()

# ── Export ─────────────────────────────────────────────────────────────────────
st.subheader("Export")
export_cols = st.columns(2)
_export_monthly = monthly[["month_str", "cost_usd", "total_tokens", "input_tokens", "output_tokens"]] if not monthly.empty else None
if _export_monthly is not None and not _export_monthly.empty:
    with export_cols[0]:
        st.download_button(
            "⬇ Monthly report (CSV)",
            data=df_to_csv_bytes(_export_monthly),
            file_name=f"billing-monthly-{start.strftime('%Y%m%d')}-to-{end.strftime('%Y%m%d')}.csv",
            mime="text/csv",
        )
if not by_model.empty:
    with export_cols[1]:
        st.download_button(
            "⬇ Model breakdown (CSV)",
            data=df_to_csv_bytes(by_model),
            file_name=f"billing-by-model-{start.strftime('%Y%m%d')}-to-{end.strftime('%Y%m%d')}.csv",
            mime="text/csv",
        )
