<!-- Generated: 2026-06-02 | Files scanned: 32 | Token estimate: ~450 -->

# Dependencies

## External Services
```
api.anthropic.com
  - /v1/organizations/usage_report/messages    token usage by model/key/workspace
  - /v1/organizations/cost_report              spend in cents
  - /v1/organizations/usage_report/claude_code per-developer Claude Code usage
  Auth: x-api-key header (Admin key: sk-ant-admin...)
  Version header: anthropic-version: 2023-06-01

Slack Incoming Webhooks
  - POST https://hooks.slack.com/...  Block Kit digests + anomaly alerts

SMTP server (optional)
  - plain-text + HTML digest emails

Outbound webhook (optional)
  - arbitrary POST endpoint for alert forwarding
```

## Python Packages (requirements.txt)
```
streamlit>=1.32.0          UI framework, multipage routing, session state, caching
streamlit-autorefresh>=0.0.1  auto-refresh widget (used in sidebar + 9_health.py)
pandas>=2.0.0              DataFrame manipulation and aggregation
plotly>=5.18.0             Interactive charts (bar, line, pie, scatter)
httpx>=0.27.0              HTTP client for Admin API calls
python-dotenv>=1.0.0       Loads env vars from .env
scikit-learn or numpy      Linear regression for lib/forecast.py
pyyaml>=6.0                Parses identity_map.yaml
```

## Environment Variables
```
# Required
ANTHROPIC_ADMIN_KEY         Admin API key (sk-ant-admin...) — .env or sidebar input

# Notifications
SLACK_WEBHOOK_URL           Slack incoming webhook URL
DIGEST_TO_EMAIL             Comma-separated recipient email addresses
SMTP_HOST                   SMTP server hostname
SMTP_PORT                   SMTP port (typically 587)
SMTP_USER                   SMTP username
SMTP_PASS                   SMTP password
SMTP_FROM                   From address for digest emails

# Budget & anomaly (override defaults in Settings UI)
MONTHLY_BUDGET_USD          Default monthly budget in USD
ANOMALY_LOOKBACK_DAYS       Days of history for anomaly baseline
ANOMALY_SIGMA               Z-score threshold (default 3.0)
ANOMALY_WINDOW_DAYS         Rolling window size in days
ANOMALY_THRESHOLD_USD       Minimum USD spike to trigger alert
DIGEST_MIN_SPEND_USD        Suppress digest when spend < threshold (unless anomalies)
```

## Local State Files (gitignored)
```
.env                         Admin key + optional env overrides
.dashboard_settings.json     Persisted settings (JSON object)
.alert_history.jsonl         Alert history (one JSON object per line)
identity_map.yaml            Team identity mapping (api_key_id → name/email/team)
```

## CI
```
.github/workflows/digest.yml
  trigger: cron weekdays 07:00 UTC + workflow_dispatch (lookback_days input)
  action:  python scripts/digest.py
  secrets: ANTHROPIC_ADMIN_KEY, SLACK_WEBHOOK_URL, DIGEST_TO_EMAIL, SMTP_*
```

## Notes
- No database — all API data fetched live, cached in memory (5-min TTL)
- No auth layer — single-user local tool; Admin key stored in st.session_state
- Local state files provide persistence across Streamlit sessions
