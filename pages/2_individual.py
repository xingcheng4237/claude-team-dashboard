import logging

import streamlit as st
import plotly.express as px

from lib.sidebar import render_sidebar
from lib.data import fetch_usage, fetch_cost, build_by_key, fmt_tokens, df_to_csv_bytes
from lib.utils import build_display_cols, date_range_caption
from lib.theme import chart_layout, CHART_COLORS
from lib.pricing import PRICING_USD_PER_M_TOKENS

logger = logging.getLogger(__name__)

st.set_page_config(page_title="Individual Usage", page_icon="👤", layout="wide")
render_sidebar()
st.markdown("<h1>Individual Usage</h1>", unsafe_allow_html=True)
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
    st.info("Check that your key is an **Admin** key (`sk-ant-admin...`), not a regular API key.")
    st.stop()

if usage_df.empty:
    st.info("No usage data found for the selected period.")
    st.stop()

# Actual cost is fetched separately so its failure degrades only the
# reconciliation banner (per PRD §8), not the whole page.
actual_cost_usd: float | None = None
try:
    cost_df = fetch_cost(admin_key, start, end)
    if not cost_df.empty:
        actual_cost_usd = float(cost_df["cost_usd"].sum())
except Exception as e:
    logger.warning("cost_report fetch failed: %s", e)

by_key = build_by_key(usage_df, pricing=PRICING_USD_PER_M_TOKENS)

# Attach key annotations from settings (api_key_id prefix match)
_annotations: dict = st.session_state.get("key_annotations", {})
if _annotations and not by_key.empty and "api_key_id" in by_key.columns:
    def _annotate(key_id: str) -> str:
        for prefix, note in _annotations.items():
            if str(key_id).startswith(prefix):
                return note
        return ""
    by_key.insert(1, "note", by_key["api_key_id"].apply(_annotate))

# --- Reconciliation banner ---------------------------------------------------
est_total: float | None = None
drift_pct: float | None = None
n_unknown = 0
if "cost_usd_est" in by_key.columns:
    known = by_key["cost_usd_est"].dropna()
    n_unknown = int(by_key["cost_usd_est"].isna().sum())
    est_total = float(known.sum()) if not known.empty else 0.0

unknown_note = f" · {n_unknown} key(s) with unknown SKU excluded" if n_unknown else ""
if est_total is None:
    st.info(f"Per-key cost estimates unavailable (no pricing data){unknown_note}.")
elif actual_cost_usd is None:
    st.info(
        f"Per-key cost estimates total **${est_total:,.2f}** · "
        f"Reconciliation unavailable — actual cost data could not be loaded.{unknown_note}"
    )
else:
    drift_pct = ((est_total - actual_cost_usd) / actual_cost_usd * 100.0) if actual_cost_usd else 0.0
    banner_text = (
        f"Per-key cost estimates total **${est_total:,.2f}** · "
        f"Actual: **${actual_cost_usd:,.2f}** · "
        f"Drift: **{drift_pct:+.1f}%**{unknown_note}"
    )
    abs_drift = abs(drift_pct)
    if abs_drift < 1.0:
        st.info(banner_text)
    elif abs_drift < 2.0:
        st.warning(banner_text)
    else:
        st.error(banner_text)

logger.info(
    "individual_page_render drift_pct=%s est_total=%s actual=%s n_keys=%s n_unknown=%s",
    drift_pct, est_total, actual_cost_usd, len(by_key), n_unknown,
)

# If we have a CSV-uploaded name mapping, try to enrich
csv_df = st.session_state.get("csv_df")
if csv_df is not None and not csv_df.empty:
    # Try joining on api_key_id or email columns that may overlap
    merge_col = next((c for c in csv_df.columns if "key" in c or "email" in c), None)
    if merge_col and merge_col in by_key.columns:
        extra_cols = [c for c in ["name", "email"] if c in csv_df.columns]
        by_key = by_key.merge(csv_df[[merge_col] + extra_cols].drop_duplicates(), on=merge_col, how="left")

st.subheader("Top Consumers")

top10 = by_key.head(10)
if not top10.empty:
    label_col = "name" if "name" in top10.columns else "api_key_id"
    fig = px.bar(
        top10, x="total_tokens", y=label_col, orientation="h",
        labels={"total_tokens": "Total Tokens", label_col: "User / API Key"},
        color_discrete_sequence=[CHART_COLORS[0]],
    )
    fig.update_layout(**chart_layout(height=400), showlegend=False,
                      yaxis={"categoryorder": "total ascending"})
    st.plotly_chart(fig, use_container_width=True)

st.subheader("Full Breakdown")

display_cols = build_display_cols(by_key)
if "note" in by_key.columns:
    display_cols = ["api_key_id", "note"] + [c for c in display_cols if c != "api_key_id"]
if "cost_usd_est" in by_key.columns:
    display_cols = display_cols + ["cost_usd_est"]

st.dataframe(
    by_key[display_cols],
    column_config={
        "note":          st.column_config.TextColumn("Note"),
        "input_tokens":  st.column_config.NumberColumn("input_tokens", format="%d"),
        "output_tokens": st.column_config.NumberColumn("output_tokens", format="%d"),
        "total_tokens":  st.column_config.NumberColumn("total_tokens", format="%d"),
        "cost_usd_est":  st.column_config.NumberColumn(
            "Est. Cost (USD)",
            help="Estimated from token counts × Anthropic public pricing. Drift vs invoice shown in banner above.",
            format="$%.2f",
        ),
    },
    use_container_width=True,
    hide_index=True,
)

# --- Per-key model breakdown ---
if "model" in usage_df.columns and "api_key_id" in usage_df.columns:
    st.subheader("Model Distribution per API Key")

    # Allowlist check — flag models not matching any approved substring
    _allowed: list = st.session_state.get("allowed_models", [])
    if _allowed:
        _all_models = usage_df["model"].dropna().unique().tolist()
        _blocked = [m for m in _all_models if not any(a.lower() in m.lower() for a in _allowed)]
        if _blocked:
            st.warning(
                f"⚠️ Non-allowlisted model(s) detected: **{', '.join(_blocked)}**. "
                "Update the allowlist in Settings if this is expected."
            )
    pivot = (
        usage_df.groupby(["api_key_id", "model"])["total_tokens"]
        .sum()
        .reset_index()
    )
    fig2 = px.bar(
        pivot, x="api_key_id", y="total_tokens", color="model",
        labels={"api_key_id": "API Key", "total_tokens": "Tokens"},
        barmode="stack", color_discrete_sequence=CHART_COLORS,
    )
    fig2.update_layout(**chart_layout(height=400), xaxis_tickangle=-30)
    st.plotly_chart(fig2, use_container_width=True)

# --- Export ---
if not by_key.empty:
    st.divider()
    # Stamp drift % into the cost-column header so context travels with the file
    # when finance/EM share the CSV downstream (per PRD §4.5).
    export_df = by_key[display_cols].copy()
    if "cost_usd_est" in export_df.columns:
        drift_label = f" — drift {drift_pct:+.1f}%" if drift_pct is not None else ""
        export_df = export_df.rename(columns={"cost_usd_est": f"Est. Cost (USD){drift_label}"})
    st.download_button(
        "⬇ Download table (CSV)",
        data=df_to_csv_bytes(export_df),
        file_name=f"individual-usage-{start.date()}-to-{end.date()}.csv",
        mime="text/csv",
    )
