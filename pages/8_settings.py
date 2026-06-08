import streamlit as st

from lib.sidebar import render_sidebar
from lib.settings import load_settings, save_settings
from lib.alert_log import load_alert_history
from lib.identity import load_identity_map, IDENTITY_MAP_TEMPLATE

st.set_page_config(page_title="Settings", page_icon="⚙️", layout="wide")
render_sidebar()
st.markdown("<h1>Settings</h1>", unsafe_allow_html=True)
st.caption("Configure notifications, thresholds, and team identity — saved to `.dashboard_settings.json`.")

# --- Onboarding checklist ---
_admin_key_ok = bool(st.session_state.get("admin_key", "").strip())
_identity_map = load_identity_map()
_budget_ok = float(st.session_state.get("monthly_budget_usd", 0)) > 0
_settings = load_settings()
_slack_ok = bool(_settings.get("slack_webhook_url", "").strip())

_checks = [
    ("Admin API key configured", _admin_key_ok),
    ("Identity map has entries", bool(_identity_map)),
    ("Monthly budget set", _budget_ok),
    ("Slack webhook configured", _slack_ok),
]
_done = sum(1 for _, ok in _checks if ok)

with st.expander(f"Onboarding checklist — {_done}/{len(_checks)} complete", expanded=_done < len(_checks)):
    for label, ok in _checks:
        icon = "✅" if ok else "❌"
        st.write(f"{icon} {label}")
    if _done == len(_checks):
        st.success("All set — dashboard is fully configured.")

st.divider()

# --- Load current settings ---
s = load_settings()

# --- Notifications ---
st.subheader("Notifications")
slack_url = st.text_input(
    "Slack Webhook URL",
    value=s.get("slack_webhook_url", ""),
    type="password",
    placeholder="https://hooks.slack.com/services/...",
    help="Incoming webhook for budget and anomaly alerts. Leave blank to disable Slack.",
)

_test_col, _spacer = st.columns([1, 3])
with _test_col:
    if st.button("Test Slack", disabled=not slack_url.strip()):
        try:
            from lib.notify import send_slack
            send_slack(slack_url.strip(), "✅ Claude Dashboard — Slack test message.")
            st.success("Message sent.")
        except Exception as exc:
            st.error(f"Failed: {exc}")

st.divider()

# --- Anomaly detection thresholds ---
st.subheader("Anomaly Detection Thresholds")
col1, col2, col3 = st.columns(3)
with col1:
    anomaly_sigma = st.number_input(
        "Sigma (σ)",
        min_value=1.0, max_value=5.0, step=0.1,
        value=float(s.get("anomaly_sigma", 2.0)),
        help="Days whose cost exceeds rolling mean + N×σ are flagged.",
    )
with col2:
    anomaly_window = st.number_input(
        "Rolling window (days)",
        min_value=3, max_value=30, step=1,
        value=int(s.get("anomaly_window_days", 7)),
        help="Number of days used to compute the rolling mean and std.",
    )
with col3:
    anomaly_threshold = st.number_input(
        "Min cost to flag (USD)",
        min_value=0.0, step=1.0,
        value=float(s.get("anomaly_threshold_usd", 0.0)),
        help="Anomalies below this absolute cost are suppressed (reduces noise on low-spend days).",
    )

st.divider()

# --- Outbound webhook ---
st.subheader("Outbound Webhook")
st.caption("POST JSON payload to this URL on every budget or anomaly alert (Zapier, n8n, custom endpoint). Leave blank to disable.")
webhook_url = st.text_input(
    "Webhook URL",
    value=s.get("webhook_url", ""),
    placeholder="https://hooks.zapier.com/...",
)

st.divider()

# --- Auto-refresh ---
st.subheader("Auto-Refresh")
_refresh_options = {0: "Disabled", 30: "30 sec", 60: "1 min", 120: "2 min", 300: "5 min", 600: "10 min"}
_current_refresh = int(s.get("auto_refresh_secs", 0))
auto_refresh_secs = st.selectbox(
    "Refresh interval",
    options=list(_refresh_options.keys()),
    format_func=lambda x: _refresh_options[x],
    index=list(_refresh_options.keys()).index(_current_refresh) if _current_refresh in _refresh_options else 0,
    help="Automatically reload all pages on this interval. Requires streamlit-autorefresh package.",
)

st.divider()

# --- Multi-org ---
st.subheader("Organisations")
st.caption("Configure multiple Anthropic admin keys. An org switcher will appear in the sidebar. ⚠️ Keys are stored in `.dashboard_settings.json` (gitignored).")
_current_orgs = s.get("orgs", [])
_orgs_text = "\n".join(f"{o.get('name','')}: {o.get('admin_key','')}" for o in _current_orgs)
orgs_raw = st.text_area(
    "Orgs (one per line: `Name: sk-ant-admin...`)",
    value=_orgs_text,
    height=100,
    placeholder="Amplify SG: sk-ant-admin01...\nAmplify MY: sk-ant-admin02...",
)

_current_org_budgets = s.get("org_budgets", {})
_org_budgets_text = "\n".join(f"{k}: {v}" for k, v in _current_org_budgets.items())
org_budgets_raw = st.text_area(
    "Per-workspace monthly budgets (one per line: `Name: amount`)",
    value=_org_budgets_text,
    height=80,
    placeholder="Amplify SG: 500\nAmplify MY: 300",
    help="Optional. Workspace names must match exactly the names above.",
)

st.divider()

# --- Data retention ---
st.subheader("Data Retention")
alert_retention = st.number_input(
    "Alert history retention (days)",
    min_value=7, max_value=3650, step=30,
    value=int(s.get("alert_retention_days", 90)),
    help="Alert history entries older than this are pruned on each page load.",
)

st.divider()

# --- Model allowlist ---
st.subheader("Model Allowlist")
st.caption("Comma-separated list of approved model name substrings (e.g. `claude-3-5`, `haiku`). Leave blank to allow all models.")
_current_models = ", ".join(s.get("allowed_models", []))
allowed_models_raw = st.text_input(
    "Allowed models",
    value=_current_models,
    placeholder="claude-3-5, claude-3-haiku",
)

st.divider()

# --- API key annotations ---
st.subheader("API Key Annotations")
st.caption("Add notes to API key IDs for easier cost attribution. Enter one `key_prefix: note` per line.")
_current_annots = s.get("key_annotations", {})
_annot_text = "\n".join(f"{k}: {v}" for k, v in _current_annots.items())
annotations_raw = st.text_area(
    "Key annotations",
    value=_annot_text,
    height=120,
    placeholder="key_abcdef: Alice (Engineering)\nkey_ghijkl: Bob (Product)",
)

st.divider()

# --- Per-key budget quotas ---
st.subheader("Per-Key Budget Quotas")
st.caption(
    "Set monthly USD limits per API key prefix. The digest sends a Slack alert "
    "when a key hits the warning threshold. Enter one `key_prefix: limit` per line."
)
_current_budgets = s.get("key_budgets", {})
_budgets_text = "\n".join(f"{k}: {v}" for k, v in _current_budgets.items())
budgets_raw = st.text_area(
    "Key budgets",
    value=_budgets_text,
    height=100,
    placeholder="sk-ant-api03-abcd: 100\nsk-ant-api03-efgh: 50",
)
_quota_cols = st.columns(2)
with _quota_cols[0]:
    quota_warn_pct = st.number_input(
        "Warning threshold (%)",
        min_value=50.0, max_value=99.0, step=5.0,
        value=float(s.get("quota_warn_pct", 70.0)),
        help="🟡 Alert when a key's MTD spend reaches this % of its budget.",
    )
with _quota_cols[1]:
    quota_critical_pct = st.number_input(
        "Critical threshold (%)",
        min_value=50.0, max_value=100.0, step=5.0,
        value=float(s.get("quota_critical_pct", 90.0)),
        help="🟠 Escalate to critical alert at this % (must be ≥ warning threshold).",
    )

st.divider()

# --- Alert routing & noise reduction ---
st.subheader("Alert Routing & Noise Reduction")
st.caption(
    "Route anomaly/budget alerts to team-specific Slack channels. "
    "Requires `team:` fields in `identity_map.yaml`. "
    "Team names must match the identity map exactly."
)

_current_routes = s.get("alert_routes", {})
_routes_text = "\n".join(f"{k}: {v}" for k, v in _current_routes.items())
alert_routes_raw = st.text_area(
    "Per-team Slack webhooks (one per line: `Team: webhook_url`)",
    value=_routes_text,
    height=100,
    placeholder="Engineering: https://hooks.slack.com/services/...\nFinance: https://hooks.slack.com/services/...",
    help="Alerts for that team's anomalies/budget are routed here. Falls back to the global webhook above.",
)

col_quiet, col_dedupe = st.columns(2)
_quiet = s.get("alert_quiet_hours", {"start": 22, "end": 7})
with col_quiet:
    st.markdown("**Quiet hours (UTC)**")
    _quiet_cols = st.columns(2)
    with _quiet_cols[0]:
        quiet_start = st.number_input(
            "Start (hour)",
            min_value=0, max_value=23, step=1,
            value=int(_quiet.get("start", 22)),
            help="No alerts sent on or after this UTC hour.",
        )
    with _quiet_cols[1]:
        quiet_end = st.number_input(
            "End (hour)",
            min_value=0, max_value=23, step=1,
            value=int(_quiet.get("end", 7)),
            help="Alerts resume at this UTC hour. Overnight ranges supported (e.g. 22→7).",
        )
    st.caption(f"Current UTC hour: **{__import__('datetime').datetime.utcnow().hour:02d}:xx**")

with col_dedupe:
    st.markdown("**Deduplication window**")
    alert_dedupe_hours = st.number_input(
        "Suppress re-alert within (hours)",
        min_value=0, max_value=168, step=1,
        value=int(s.get("alert_dedupe_hours", 4)),
        help="Same alert type + same key won't fire again within this window. Set 0 to disable.",
    )
    st.caption("Prevents alert storms when the same anomaly persists across digest runs.")

st.divider()

# --- Data warehouse export ---
st.subheader("Data Warehouse Export")
st.caption(
    "Append daily usage facts to BigQuery or Redshift after each digest. "
    "BigQuery uses `GOOGLE_APPLICATION_CREDENTIALS` env var or ADC. "
    "Redshift password is read from `REDSHIFT_PASSWORD` env var — not stored here."
)
bq_col, rs_col = st.columns(2)
with bq_col:
    st.markdown("**BigQuery**")
    bq_project = st.text_input("GCP Project ID", value=s.get("bq_project_id", ""), placeholder="my-gcp-project")
    bq_dataset = st.text_input("Dataset ID", value=s.get("bq_dataset_id", "claude_usage"), placeholder="claude_usage")
    bq_table = st.text_input("Table ID", value=s.get("bq_table_id", "daily_facts"), placeholder="daily_facts")
with rs_col:
    st.markdown("**Redshift**")
    rs_host = st.text_input("Host", value=s.get("redshift_host", ""), placeholder="cluster.us-east-1.redshift.amazonaws.com")
    rs_database = st.text_input("Database", value=s.get("redshift_database", ""), placeholder="analytics")
    rs_user = st.text_input("User", value=s.get("redshift_user", ""), placeholder="claude_writer")
    rs_table = st.text_input("Table", value=s.get("redshift_table", "claude_daily_facts"), placeholder="claude_daily_facts")
    rs_schema = st.text_input("Schema", value=s.get("redshift_schema", "public"), placeholder="public")
    rs_port = st.number_input("Port", min_value=1, max_value=65535, value=int(s.get("redshift_port", 5439)), step=1)

st.divider()

# --- Google Sheets export ---
st.subheader("Google Sheets Export")
st.caption(
    "After each digest run, append a row `(date, spend, tokens, top model)` to a Google Sheet. "
    "Requires a service account JSON key — see [setup guide](https://docs.gspread.org/en/latest/oauth2.html#service-account)."
)
gsheets_id = st.text_input(
    "Spreadsheet ID",
    value=s.get("google_sheets_spreadsheet_id", ""),
    placeholder="1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms",  # pragma: allowlist secret
    help="Found in the spreadsheet URL: docs.google.com/spreadsheets/d/**<ID>**/edit",
)
gsheets_creds = st.text_input(
    "Service account credentials path",
    value=s.get("google_sheets_credentials_path", ""),
    placeholder="/path/to/service-account.json",
    help="Absolute path to the downloaded service account JSON key file.",
)
gsheets_tab = st.text_input(
    "Sheet tab name",
    value=s.get("google_sheets_tab_name", "Claude Usage"),
    placeholder="Claude Usage",
)

st.divider()

# --- S3 export ---
st.subheader("S3 CSV Export")
st.caption(
    "After each digest run, upload the daily usage CSV to S3. "
    "AWS credentials are read from `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` env vars "
    "or `~/.aws/credentials` — not stored here."
)
s3_bucket_val = st.text_input(
    "S3 bucket name",
    value=s.get("s3_bucket", ""),
    placeholder="my-claude-usage-bucket",
)
s3_prefix_val = st.text_input(
    "Key prefix",
    value=s.get("s3_key_prefix", "claude-usage/"),
    placeholder="claude-usage/",
    help="Files are named `<prefix><date>-usage.csv`.",
)
s3_region_val = st.text_input(
    "AWS region",
    value=s.get("s3_region", "us-east-1"),
    placeholder="us-east-1",
)

st.divider()

# --- Custom alert rules (S21) ---
st.subheader("Custom Alert Rules")
st.caption(
    "Define threshold-based rules evaluated on every digest run. "
    "Each rule fires a Slack alert when its condition is met. "
    "Enter one rule per line: `metric op threshold: description`  "
    "(e.g. `daily_spend gt 50: Daily spend > $50`). "
    "Metrics: `daily_spend` (yesterday's USD), `key_spend` (highest single-key MTD USD), `total_tokens` (period tokens). "
    "Ops: `gt`, `gte`, `lt`, `lte`."
)
_current_rules = s.get("custom_alert_rules", [])
_rules_text = "\n".join(
    f"{r.get('metric','')} {r.get('op','')} {r.get('threshold','')}: {r.get('description','')}"
    for r in _current_rules
)
custom_rules_raw = st.text_area(
    "Alert rules (one per line)",
    value=_rules_text,
    height=100,
    placeholder="daily_spend gt 100: Daily spend exceeds $100\nkey_spend gt 50: Single key over $50 MTD",
)

st.divider()

def _parse_custom_rules(raw: str) -> list:
    """Parse `metric op threshold: description` lines into rule dicts."""
    rules = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        body, _, description = line.partition(":")
        parts = body.strip().split()
        if len(parts) != 3:
            continue
        metric, op, threshold_str = parts
        try:
            threshold = float(threshold_str)
        except ValueError:
            continue
        if op not in ("gt", "gte", "lt", "lte"):
            continue
        rules.append({"metric": metric, "op": op, "threshold": threshold, "description": description.strip()})
    return rules


# --- Save button ---
if st.button("💾 Save settings", type="primary"):
    allowed_list = [m.strip() for m in allowed_models_raw.split(",") if m.strip()]
    annot_dict: dict = {}
    for line in annotations_raw.splitlines():
        line = line.strip()
        if ":" in line:
            k, _, v = line.partition(":")
            k, v = k.strip(), v.strip()
            if k:
                annot_dict[k] = v

    orgs_list: list = []
    for line in orgs_raw.splitlines():
        line = line.strip()
        if ":" in line:
            name, _, key = line.partition(":")
            name, key = name.strip(), key.strip()
            if name and key:
                orgs_list.append({"name": name, "admin_key": key})

    new_settings = {
        "slack_webhook_url": slack_url.strip(),
        "anomaly_sigma": float(anomaly_sigma),
        "anomaly_window_days": int(anomaly_window),
        "anomaly_threshold_usd": float(anomaly_threshold),
        "allowed_models": allowed_list,
        "key_annotations": annot_dict,
        "orgs": orgs_list,
        "org_budgets": {k.strip(): float(v.strip()) for line in org_budgets_raw.splitlines() if ":" in line for k, _, v in [line.partition(":")] if k.strip() and v.strip()},
        "alert_routes": {k.strip(): v.strip() for line in alert_routes_raw.splitlines() if ":" in line for k, _, v in [line.partition(":")] if k.strip() and v.strip()},
        "alert_quiet_hours": {"start": int(quiet_start), "end": int(quiet_end)},
        "alert_dedupe_hours": int(alert_dedupe_hours),
        "auto_refresh_secs": int(auto_refresh_secs),
        "alert_retention_days": int(alert_retention),
        "webhook_url": webhook_url.strip(),
        "key_budgets": {k.strip(): float(v.strip()) for line in budgets_raw.splitlines() if ":" in line for k, _, v in [line.partition(":")] if k.strip() and v.strip()},
        "quota_warn_pct": float(quota_warn_pct),
        "quota_critical_pct": float(quota_critical_pct),
        "custom_alert_rules": _parse_custom_rules(custom_rules_raw),
        "bq_project_id": bq_project.strip(),
        "bq_dataset_id": bq_dataset.strip() or "claude_usage",
        "bq_table_id": bq_table.strip() or "daily_facts",
        "redshift_host": rs_host.strip(),
        "redshift_database": rs_database.strip(),
        "redshift_user": rs_user.strip(),
        "redshift_table": rs_table.strip() or "claude_daily_facts",
        "redshift_schema": rs_schema.strip() or "public",
        "redshift_port": int(rs_port),
        "google_sheets_spreadsheet_id": gsheets_id.strip(),
        "google_sheets_credentials_path": gsheets_creds.strip(),
        "google_sheets_tab_name": gsheets_tab.strip() or "Claude Usage",
        "s3_bucket": s3_bucket_val.strip(),
        "s3_key_prefix": s3_prefix_val.strip() or "claude-usage/",
        "s3_region": s3_region_val.strip() or "us-east-1",
    }
    save_settings(new_settings)
    for k, v in new_settings.items():
        st.session_state[k] = v
    st.success("Settings saved.")

st.divider()

# --- Identity map viewer ---
st.subheader("Identity Map")
if _identity_map:
    import pandas as pd
    rows = []
    for entry in _identity_map.values():
        rows.append({
            "Name": entry.get("name", ""),
            "Email": entry.get("email", ""),
            "Team": entry.get("team", ""),
            "API Key IDs": ", ".join(entry.get("api_key_ids", [])),
        })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    st.caption(f"{len(_identity_map)} entries in `identity_map.yaml`. Edit the file directly to add or remove people.")
else:
    st.info("No `identity_map.yaml` found. Download the template to get started.")
    st.download_button(
        "⬇ Download identity_map.yaml template",
        data=IDENTITY_MAP_TEMPLATE.encode(),
        file_name="identity_map.yaml",
        mime="text/yaml",
    )

st.divider()

# --- Alert history ---
st.subheader("Alert History")
_hist = load_alert_history()
if _hist.empty:
    st.info("No alerts have fired yet.")
else:
    import pandas as pd
    _display = _hist[["ts", "type", "details"]].copy()
    _display["ts"] = _display["ts"].dt.strftime("%Y-%m-%d %H:%M UTC")
    _display["details"] = _display["details"].apply(
        lambda d: ", ".join(f"{k}={v}" for k, v in d.items()) if isinstance(d, dict) else str(d)
    )
    _display.columns = ["Time", "Alert Type", "Details"]
    st.dataframe(_display, use_container_width=True, hide_index=True)
    st.caption(f"Last {len(_display)} alerts from `.alert_history.jsonl`.")
