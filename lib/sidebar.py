import os
from datetime import date, timedelta, datetime, timezone

import streamlit as st
from dotenv import load_dotenv

from lib.theme import inject_css
from lib.settings import seed_to_session


def render_sidebar() -> None:
    load_dotenv()
    inject_css()
    seed_to_session(st.session_state)
    # Prune old alert history on first render per session
    if not st.session_state.get("_alerts_pruned"):
        try:
            from lib.alert_log import prune_alert_history
            _days = int(st.session_state.get("alert_retention_days", 90))
            prune_alert_history(_days)
        except Exception:
            pass
        st.session_state["_alerts_pruned"] = True

    with st.sidebar:
        st.markdown(
            "<div style='padding:0.25rem 0 0.1rem'>"
            "<span style='font-size:0.68rem;text-transform:uppercase;letter-spacing:0.12em;"
            "color:#6B7280;font-weight:600'>Claude</span>"
            "<span style='font-size:1.1rem;font-weight:700;color:#1A1A2E;display:block;"
            "letter-spacing:-0.02em;line-height:1.2'>Team Dashboard</span>"
            "</div>",
            unsafe_allow_html=True,
        )
        st.divider()

        if "admin_key" not in st.session_state or not st.session_state["admin_key"]:
            st.session_state["admin_key"] = os.getenv("ANTHROPIC_ADMIN_KEY", "").strip()

        admin_key = st.text_input(
            "Admin API Key",
            value=st.session_state["admin_key"],
            type="password",
            placeholder="sk-ant-admin...",
            help="Create an Admin key at console.anthropic.com → Settings → API Keys",
            key="admin_key_widget",
        )
        st.session_state["admin_key"] = admin_key.strip()

        # Org switcher — shown when multiple orgs are configured in Settings
        _orgs: list = st.session_state.get("orgs", [])
        if _orgs:
            _org_names = [o.get("name", f"Org {i+1}") for i, o in enumerate(_orgs)]
            _sel_idx = min(st.session_state.get("_selected_org_idx", 0), len(_orgs) - 1)
            _chosen = st.selectbox("Organisation", _org_names, index=_sel_idx, key="_org_select")
            _new_idx = _org_names.index(_chosen)
            if _new_idx != _sel_idx:
                st.session_state["_selected_org_idx"] = _new_idx
                st.rerun()
                return
            _org_key = _orgs[_new_idx].get("admin_key", "").strip()
            if _org_key:
                st.session_state["admin_key"] = _org_key
                admin_key = _org_key

        if admin_key:
            if not admin_key.strip().startswith("sk-ant-admin"):
                st.warning("Key should start with `sk-ant-admin` — regular API keys won't work here.")
            if st.button("Test connection", use_container_width=True):
                from lib.admin_api import validate_key
                with st.spinner("Validating..."):
                    ok, msg = validate_key(admin_key.strip())
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)

        st.divider()

        st.subheader("Date Range")
        today = date.today()
        default_start = today - timedelta(days=30)

        col1, col2 = st.columns(2)
        with col1:
            start_date = st.date_input(
                "From",
                value=st.session_state.get("_start_d", default_start),
                max_value=today,
                key="sidebar_start",
            )
        with col2:
            end_date = st.date_input(
                "To",
                value=st.session_state.get("_end_d", today),
                max_value=today,
                key="sidebar_end",
            )

        row1_a, row1_b = st.columns(2)
        row2_a, row2_b = st.columns(2)
        if row1_a.button("7d", use_container_width=True):
            st.session_state["_start_d"] = today - timedelta(days=7)
            st.session_state["_end_d"] = today
            st.rerun()
            return
        if row1_b.button("30d", use_container_width=True):
            st.session_state["_start_d"] = today - timedelta(days=30)
            st.session_state["_end_d"] = today
            st.rerun()
            return
        if row2_a.button("Mo", use_container_width=True):
            st.session_state["_start_d"] = today.replace(day=1)
            st.session_state["_end_d"] = today
            st.rerun()
            return
        if row2_b.button("Last Mo", use_container_width=True):
            first_this_month = today.replace(day=1)
            last_month_end = first_this_month - timedelta(days=1)
            st.session_state["_start_d"] = last_month_end.replace(day=1)
            st.session_state["_end_d"] = last_month_end
            st.rerun()
            return

        if start_date > end_date:
            st.error("Start date must be before end date.")
            st.stop()

        st.session_state["_start_d"] = start_date
        st.session_state["_end_d"] = end_date
        st.session_state["start_date"] = datetime(
            start_date.year, start_date.month, start_date.day, tzinfo=timezone.utc
        )
        st.session_state["end_date"] = datetime(
            end_date.year, end_date.month, end_date.day, 23, 59, 59, tzinfo=timezone.utc
        )

        st.divider()

        _budget_env = os.getenv("MONTHLY_BUDGET_USD", "").strip()
        _budget_default = float(_budget_env) if _budget_env else 0.0
        budget = st.number_input(
            "Monthly Budget (USD)",
            min_value=0.0,
            value=st.session_state.get("monthly_budget_usd", _budget_default),
            step=100.0,
            format="%.0f",
            help="Monthly spend cap. 0 = disabled. Set MONTHLY_BUDGET_USD in .env to persist.",
        )
        st.session_state["monthly_budget_usd"] = budget

        st.divider()

        if st.button("⟳ Refresh", use_container_width=True):
            st.cache_data.clear()
            st.rerun()
            return

        csv_df = st.session_state.get("csv_df")
        if csv_df is not None and not csv_df.empty:
            st.caption(f"📄 CSV loaded · {len(csv_df):,} rows")

        _refresh_secs = int(st.session_state.get("auto_refresh_secs", 0))
        if _refresh_secs > 0:
            try:
                from streamlit_autorefresh import st_autorefresh
                st_autorefresh(interval=_refresh_secs * 1000, key="_autorefresh")
                st.caption(f"Auto-refresh: every {_refresh_secs // 60}m {_refresh_secs % 60}s")
            except ImportError:
                pass

        st.caption(
            "Usage data appears within ~5 minutes of API calls; "
            "cost data may lag up to 24 hours."
        )
