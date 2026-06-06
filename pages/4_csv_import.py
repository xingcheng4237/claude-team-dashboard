import streamlit as st
import plotly.express as px
import pandas as pd

from lib.sidebar import render_sidebar
from lib.data import load_csv_export
from lib.utils import csv_identify_columns
from lib.theme import chart_layout, CHART_COLORS

st.set_page_config(page_title="Web Usage (CSV)", page_icon="📁", layout="wide")
render_sidebar()
st.title("📁 Claude.ai Web Usage (CSV Export)")

st.markdown(
    """
    The Anthropic Admin API tracks **API-key-based usage** only.
    Usage from the **Claude.ai website** (chat sessions your team members start at claude.ai)
    is not captured by the API — but you can export it manually from the console.

    **How to get the CSV:**
    1. Go to [console.anthropic.com](https://console.anthropic.com)
    2. Navigate to **Usage & Billing → Usage Report**
    3. Set your date range (up to 90 days) and click **Export CSV**
    4. Upload the file below.
    """
)

uploaded = st.file_uploader("Upload Claude.ai usage CSV", type=["csv"])

if uploaded is not None:
    try:
        df = load_csv_export(uploaded)
        st.session_state["csv_df"] = df
        st.success(f"Loaded {len(df):,} rows.")

        st.subheader("Preview")
        st.dataframe(df.head(50), use_container_width=True, hide_index=True)

        # Try to identify user and token columns for charts
        cols = csv_identify_columns(df)
        user_col = cols["user_col"]
        token_cols = cols["token_cols"]
        model_col = cols["model_col"]

        if user_col and token_cols:
            st.subheader("Usage per User")
            agg = df.groupby(user_col)[token_cols].sum().reset_index()
            total_col = token_cols[0]
            agg = agg.sort_values(total_col, ascending=False)

            fig = px.bar(
                agg.head(20), x=total_col, y=user_col, orientation="h",
                labels={total_col: total_col.replace("_", " ").title(), user_col: "User"},
                color_discrete_sequence=[CHART_COLORS[0]],
            )
            fig.update_layout(
                **chart_layout(height=max(300, len(agg.head(20)) * 28)),
                showlegend=False,
                yaxis={"categoryorder": "total ascending"},
            )
            st.plotly_chart(fig, use_container_width=True)

        if model_col and token_cols:
            st.subheader("Usage by Model")
            model_agg = df.groupby(model_col)[token_cols].sum().reset_index()
            fig2 = px.bar(
                model_agg, x=model_col, y=token_cols[0],
                labels={token_cols[0]: "Tokens", model_col: "Model"},
                color=model_col, color_discrete_sequence=CHART_COLORS,
            )
            fig2.update_layout(**chart_layout(height=350), showlegend=False)
            st.plotly_chart(fig2, use_container_width=True)

    except Exception as e:
        st.error(f"Failed to parse CSV: {e}")
elif st.session_state.get("csv_df") is not None:
    st.info("Using previously uploaded CSV. Upload a new file to replace it.")
    st.dataframe(st.session_state["csv_df"].head(20), use_container_width=True, hide_index=True)
else:
    st.info("No CSV uploaded yet. The Individual Usage page will show API key data only until a CSV is provided.")
