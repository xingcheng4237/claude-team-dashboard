# Claude Team Dashboard

**Port:** 8501 | **Stack:** Python 3.11 + Streamlit + Plotly + httpx + pandas

## What

Streamlit multipage dashboard for monitoring Anthropic Claude API usage, cost, anomaly detection, forecasting, billing, and notifications across a team. Uses the Anthropic Admin API.

## Quick Start

```bash
./setup.sh                          # First-time setup: venv + deps + .env
source .venv/bin/activate           # Activate virtualenv
streamlit run app.py                # Start dashboard at http://localhost:8501
python3 -m pytest tests/ -q        # Run tests
```

## Commands

```bash
# Development
pip install -r requirements.txt           # Install main dependencies
pip install -r requirements-dev.txt       # Install dev/test dependencies
streamlit run app.py                      # Start dev server (port 8501)
pre-commit install                        # Enable secret scanning hook

# Testing
python3 -m pytest tests/ -q              # Run unit tests (no API key needed)
python3 -m pytest tests/ --cov=lib --cov-report=term-missing -q   # With coverage
RUN_LIVE_TESTS=1 python3 -m pytest tests/ -q  # Live API smoke tests (needs key)

# CLI tools
python3 scripts/summary.py --days 7      # Quick CLI usage view
python3 scripts/digest.py                # Run daily digest manually
```

## Architecture

```
app.py                  Entry point — home page + shared sidebar
lib/
  admin_api.py          Anthropic Admin API client (usage, cost, validate, retry)
  claude_code_api.py    Claude Code usage API client
  data.py               Cached fetch/aggregation helpers (build_*)
  anomaly.py            Rolling z-score anomaly detection
  forecast.py           Linear regression forecast, 30-day horizon
  identity.py           Identity map: YAML load, unified API+CC+web view
  notify.py             Slack Block Kit, outbound webhook, SMTP email
  budgets.py            Per-key quota enforcement
  recommendations.py    Cost optimisation heuristics
  exports.py            Google Sheets + S3 CSV export
  warehouse.py          BigQuery + Redshift export
  pricing.py            Static token pricing table (per model)
  settings.py           Persistent settings: .dashboard_settings.json
  alert_log.py          Alert history: .alert_history.jsonl
  sidebar.py            Shared sidebar: key seed, date range, refresh
  theme.py              CSS injection, chart layout defaults
  utils.py              Display helpers, localhost guard
pages/
  1_team_overview.py    KPIs, daily trend, forecast, budget alerts
  2_individual.py       Per-key breakdown, model distribution
  3_claude_code.py      Per-developer Claude Code usage
  4_csv_import.py       Claude.ai web usage via CSV
  5_cache_roi.py        Cache savings ROI
  6_anomaly.py          Spend anomaly detection
  7_people.py           Unified people view, WoW delta, team grouping
  8_settings.py         All settings: Slack, thresholds, exports, budgets
  9_health.py           Health diagnostics: 8 checks
  10_billing.py         Billing & Finance: monthly trend, invoice reconciliation
  11_recommendations.py Cost optimisation recommendations
scripts/
  digest.py             Cron digest: fetch, detect, notify, export
  report.py             Weekly stakeholder report via SMTP
  summary.py            CLI quick-view
tests/
  test_dashboard.py     Unit tests + live API smoke tests
```

Pages are thin render wrappers. Business logic lives in `lib/`. Data flows: Admin API → `lib/data.py` (5-min session cache + `@st.cache_data`) → `build_*` aggregators → Plotly charts.

## Key Files

```
app.py                           Streamlit entry point
lib/admin_api.py                 All Admin API calls — usage, cost, validate
lib/data.py                      fetch_usage, fetch_cost, fetch_claude_code + build_*
lib/pricing.py                   PRICING_USD_PER_M_TOKENS dict — token rate table
lib/anomaly.py                   detect_anomalies(df, window, sigma, threshold)
lib/notify.py                    send_slack, send_email, send_webhook
lib/settings.py                  load_settings(), save_settings()
tests/test_dashboard.py          All unit tests — start here when debugging
.env.example                     Full configuration reference with comments
```

## Configuration

All configuration via environment variables. See `.env.example`.

| Variable | Required | Description |
|---|---|---|
| `ANTHROPIC_ADMIN_KEY` | Yes | Admin key from console.anthropic.com (sk-ant-admin...) |
| `SLACK_WEBHOOK_URL` | No | Slack incoming webhook for alerts |
| `DIGEST_TO_EMAIL` | No | Comma-separated email recipients |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASS` / `SMTP_FROM` | No | SMTP for email digest |
| `MONTHLY_BUDGET_USD` | No | Monthly budget reference line (default: 500) |
| `ANOMALY_SIGMA` | No | Z-score threshold (default: 2.0) |
| `ANOMALY_WINDOW_DAYS` | No | Rolling baseline window (default: 7) |
| `BQ_PROJECT_ID` / `BQ_DATASET_ID` / `BQ_TABLE_ID` | No | BigQuery export |
| `REDSHIFT_HOST` / `REDSHIFT_DATABASE` / `REDSHIFT_USER` / `REDSHIFT_PASSWORD` | No | Redshift export |
| `GOOGLE_SHEETS_SPREADSHEET_ID` / `GOOGLE_SHEETS_CREDENTIALS_PATH` | No | Google Sheets export |
| `S3_BUCKET` / `S3_KEY_PREFIX` / `S3_REGION` | No | S3 CSV export |

## Key Conventions

### API date formats
- Usage/cost endpoints: full ISO datetime `YYYY-MM-DDTHH:MM:SSZ`
- Claude Code endpoint: date only `YYYY-MM-DD` (no `ending_at` supported)

### Cost units
- API returns cost in **cents** — divide by 100 for USD (`cost_usd = cost / 100`)

### Pagination
- Cursor param is `page` (not `next_page` — the API rejects that)
- Response shape: `{data: [{starting_at, ending_at, results:[...]}], has_more, next_page}`

### Known API limitations
- Cost report does not support `group_by api_key_id` — per-key cost is unavailable from the API
- Claude Code endpoint accepts `starting_at` only; `ending_at` is rejected
- Valid cost `group_by[]` values: `description`, `workspace_id`

## Local State Files (gitignored)

```
.env                        API key and all feature configuration
.dashboard_settings.json    Persisted settings (Slack URL, thresholds, annotations, orgs)
.alert_history.jsonl        Alert history log (one JSON object per line)
identity_map.yaml           Team identity mapping (api_key_id → name/email/team)
```

## Security

- **Never commit `.env`** — it contains the Admin API key.
- **Admin key exposure** — if committed, rotate it immediately at console.anthropic.com.
- **Localhost only** — the Admin key is loaded into browser session state; do not run on a non-localhost address without additional authentication.
- **Secret scanning** — `pre-commit install` enables detect-secrets before each commit.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).
