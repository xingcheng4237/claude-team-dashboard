# Claude Team Dashboard

Streamlit app for monitoring Claude API team usage and spend.

## Stack
- Python + Streamlit (multipage app)
- Plotly Express / Graph Objects (charts)
- httpx (Anthropic Admin API calls)
- pandas (data processing)
- python-dotenv (env config)

## Run the app
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Run tests
```bash
python3 -m pytest tests/
# or directly:
python3 tests/test_dashboard.py
```

## Project structure
```
app.py                        Home page + shared sidebar (entry point)
lib/
  sidebar.py                  Shared sidebar: settings seed, org switcher, date range, budget, auto-refresh
  admin_api.py                Anthropic Admin API client (usage, cost, validate)
  claude_code_api.py          Claude Code usage API client
  data.py                     Cached fetch/aggregation: usage, cost, cache ROI, anomaly inputs, identity merge, monthly trend (build_monthly_trend)
  exports.py                  Export integrations: push_row_to_sheets (Google Sheets), upload_csv_to_s3 (S3)
  budgets.py                  Per-key quota enforcement: load_key_budgets, check_key_budgets, format_quota_alerts
  recommendations.py          Cost optimisation heuristics: model_downgrade, cache_adoption, inactive_key
  warehouse.py                Data warehouse export: push_to_bigquery (BigQuery), push_to_redshift (Redshift)
  anomaly.py                  Anomaly detection: rolling z-score, per-group detection, cost imputation
  identity.py                 Identity map: load_identity_map (YAML), build_unified_view (API+CC+web)
  forecast.py                 Linear regression forecast: 30-day horizon, ±1.5σ CI band
  notify.py                   Notifications: Slack, outbound webhook, email (plain+HTML), digest formatters
  settings.py                 Persistent settings: load/save .dashboard_settings.json, session seeding
  alert_log.py                Alert history: log_alert, load_alert_history, prune_alert_history
  pricing.py                  PRICING_USD_PER_M_TOKENS dict (per model: input/output/cache rates)
  theme.py                    inject_css, chart_layout, color constants
  utils.py                    build_display_cols, date_range_caption, model_color
pages/
  1_team_overview.py          7-card KPIs (incl. velocity + cache efficiency), daily trend, forecast, budget alerts, model trend, scenario modeler
  2_individual.py             Per-key breakdown, model distribution, allowlist warning, key annotations
  3_claude_code.py            Per-developer Claude Code usage
  4_csv_import.py             Claude.ai web usage via CSV export
  5_cache_roi.py              Cache savings ROI, efficiency gaps
  6_anomaly.py                Spend anomaly detection, spike breakdown, per-key anomaly
  7_people.py                 Unified people view (API+CC+web), WoW delta, team grouping, cost allocation
  8_settings.py               Slack webhook, anomaly thresholds, model allowlist, key annotations, orgs, auto-refresh, data retention, outbound webhook, identity map viewer, alert history, Google Sheets export, S3 export, per-key budgets, BigQuery/Redshift config
  11_recommendations.py       Cost optimisation: model downgrade, cache adoption, inactive key recs + CSV export
  9_health.py                 Health diagnostics: 8 checks (admin key, .env, identity map, settings file, Slack, webhook, autorefresh pkg, alert log)
  10_billing.py               Billing & Finance: monthly trend, MoM delta, model breakdown, invoice reconciliation, workspace comparison, CSV export
scripts/
  digest.py                   Cron digest: fetch usage+cost, detect anomalies, quota alerts, send Slack/email, BQ/Redshift/Sheets/S3 export
  report.py                   Weekly stakeholder report: plain + HTML email via SMTP (runs Monday 08:00 UTC)
  summary.py                  CLI quick-view: python3 scripts/summary.py [--days N]
tests/
  test_dashboard.py           Unit tests + live API smoke tests
.github/workflows/
  digest.yml                  Cron weekdays 07:00 UTC; workflow_dispatch with lookback_days input
docs/CODEMAPS/                Architecture documentation
```

## Key conventions

### API date formats
- Usage/cost endpoints: full ISO datetime `YYYY-MM-DDTHH:MM:SSZ`
- Claude Code endpoint: date only `YYYY-MM-DD` (no end date supported)

### Cost units
- API returns cost in **cents** → divide by 100 for USD (`cost_usd = cost / 100`)

### Pagination
- Cursor param is `page` (not `next_page` — the API rejects that)
- Response shape: `{data: [{starting_at, ending_at, results:[...]}], has_more, next_page}`

### Known API limitations
- Cost report does not support `group_by api_key_id` — per-key cost is unavailable
- Claude Code endpoint accepts `starting_at` only; `ending_at` is rejected
- Valid cost `group_by[]` values: `description`, `workspace_id`

## Environment
```
# Required
ANTHROPIC_ADMIN_KEY=sk-ant-admin...   # required — loaded from .env

# Notifications
SLACK_WEBHOOK_URL=https://hooks.slack.com/...   # Slack incoming webhook
DIGEST_TO_EMAIL=user@example.com                # comma-separated email recipients
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=user@example.com
SMTP_PASS=...
SMTP_FROM=noreply@example.com

# Budget & anomaly (all optional; override defaults in settings UI)
MONTHLY_BUDGET_USD=500
ANOMALY_LOOKBACK_DAYS=30
ANOMALY_SIGMA=3.0
ANOMALY_WINDOW_DAYS=7
ANOMALY_THRESHOLD_USD=5.0
DIGEST_MIN_SPEND_USD=1.0   # suppress digest when spend < threshold (unless anomalies)
```
Admin key is seeded from `.env` into the sidebar automatically on first load.

### Local state files (gitignored)
```
.dashboard_settings.json    Persisted settings (Slack URL, thresholds, annotations, orgs, etc.)
.alert_history.jsonl        Alert history log (one JSON object per line)
identity_map.yaml           Team identity mapping (api_key_id → name/email/team)
```

## Security

- **Never commit `.env`** — it contains the Anthropic Admin API key. `.env` is in `.gitignore`.
- **Admin key exposure**: If the Admin key is ever committed to git or otherwise exposed, it must be rotated immediately in the [Anthropic Console](https://console.anthropic.com). Do NOT attempt to rotate it yourself via code — the human operator must do this manually.
- **Localhost only**: This app should only be run locally (`localhost` / `127.0.0.1`). The Admin key is loaded into browser session state; running on a non-localhost address exposes it to anyone who can reach the server.
- **Secret scanning**: A `detect-secrets` pre-commit hook is configured in `.pre-commit-config.yaml`. Install hooks with `pre-commit install` after cloning. Dev dependencies (including `detect-secrets` and `pre-commit`) are in `requirements-dev.txt`.
- **Baseline**: `.detect-secrets.baseline` tracks known-clean state. To update after a legitimate change: `detect-secrets scan --update .detect-secrets.baseline`.
