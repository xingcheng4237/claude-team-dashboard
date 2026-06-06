# claude-team-dashboard

A Streamlit dashboard for monitoring Claude API team usage, costs, anomaly detection, forecasting, billing, and notifications. Uses the Anthropic Admin API to give engineering and finance teams full visibility into org-wide Claude spend.

## Problem

The Anthropic Console shows workspace-level totals — you can see the org's monthly bill, but not which team, project, or API key is responsible for it. When you have multiple teams sharing API keys or a dozen keys across different products, there's no built-in way to answer "who spent what, and why did costs spike on Tuesday?"

This dashboard fills that gap by combining per-key usage data, a team identity map, anomaly detection, and automated alerts — so you can move from "we got a big bill" to "team X switched to Opus on this project" in seconds.

## Who is this for

- **Engineering leads** tracking token consumption across projects and API keys
- **Finance teams** who need monthly cost allocation per team or business unit
- **Platform/DevOps teams** who want automated Slack alerts when spend spikes
- **Any org** using the Anthropic API with more than one API key

One Anthropic Admin API key is all that's required to get started.

## Features

- **Team Overview** — 7-card KPI panel, daily token/cost trend, 30-day linear forecast with confidence band, budget alerts, model usage trend, and scenario modeler
- **Per-Key Breakdown** — individual API key usage ranked by consumption, model distribution, allowlist warnings, and key annotations
- **Claude Code Usage** — per-developer Claude Code CLI utilization tracked via the Admin API
- **Web Usage Import** — import Claude.ai chat usage from a CSV export
- **Cache ROI Analysis** — cache savings, write overhead, and efficiency gaps by model
- **Spend Anomaly Detection** — rolling z-score flagging with configurable sigma threshold and minimum-spend filter
- **Budget Quotas & Alerts** — per-key monthly quota enforcement with Slack/email notifications
- **Cost Optimisation Recommendations** — model downgrade, cache adoption, and inactive-key heuristics with CSV export
- **Billing & Finance** — monthly trend, MoM delta, model breakdown, invoice reconciliation, workspace comparison
- **People View** — unified identity map across API keys, Claude Code, and web usage; week-over-week delta; team grouping
- **Notifications** — Slack incoming webhooks, SMTP email digest, outbound webhooks, scheduled GitHub Actions cron
- **Exports** — Google Sheets, S3 CSV, BigQuery, Redshift
- **Health Diagnostics** — 8-check panel covering key validity, env config, identity map, Slack, webhooks, and alert log
- **Settings UI** — all thresholds, annotations, integrations, and budgets configurable in-browser without restarting

## Screenshots

_Screenshots coming soon. Run the app locally and navigate the sidebar to explore all pages._

## Quick Start

```bash
git clone https://github.com/xingcheng4237/claude-team-dashboard.git
cd claude-team-dashboard
cp .env.example .env
```

Edit `.env` and set your `ANTHROPIC_ADMIN_KEY`, then:

```bash
streamlit run app.py
```

Open [http://localhost:8501](http://localhost:8501) in your browser.

Or use the one-command bootstrap (creates a virtualenv, installs all dependencies, copies `.env.example`):

```bash
./setup.sh
```

## Prerequisites

- Python 3.11+
- pip

An **Anthropic Admin API key** (`sk-ant-admin...`) is required. Create one at [console.anthropic.com](https://console.anthropic.com). All other configuration is optional.

## Configuration

```bash
cp .env.example .env
# Edit .env — only ANTHROPIC_ADMIN_KEY is required to run the dashboard
```

Full configuration reference:

| Variable | Required | Default | Description |
|---|---|---|---|
| `ANTHROPIC_ADMIN_KEY` | Yes | — | Admin API key from console.anthropic.com |
| `SLACK_WEBHOOK_URL` | No | — | Slack incoming webhook for budget/anomaly alerts |
| `DIGEST_TO_EMAIL` | No | — | Comma-separated recipients for daily digest |
| `SMTP_HOST` | No | — | SMTP host for outbound email |
| `SMTP_PORT` | No | 587 | SMTP port |
| `SMTP_USER` | No | — | SMTP username |
| `SMTP_PASS` | No | — | SMTP password |
| `SMTP_FROM` | No | — | From address for digest/report emails |
| `MONTHLY_BUDGET_USD` | No | 500 | Monthly spend budget shown as a reference line |
| `ANOMALY_LOOKBACK_DAYS` | No | 30 | Days of history to analyse in the digest script |
| `ANOMALY_SIGMA` | No | 2.0 | Z-score threshold for flagging anomalous days |
| `ANOMALY_WINDOW_DAYS` | No | 7 | Rolling window for z-score baseline |
| `ANOMALY_THRESHOLD_USD` | No | 5.0 | Minimum USD spend to flag as anomaly |
| `DIGEST_MIN_SPEND_USD` | No | 1.0 | Suppress digest when spend is below threshold (unless anomalies exist) |
| `BQ_PROJECT_ID` | No | — | GCP project for BigQuery export |
| `BQ_DATASET_ID` | No | claude_usage | BigQuery dataset |
| `BQ_TABLE_ID` | No | daily_facts | BigQuery table |
| `REDSHIFT_HOST` | No | — | Redshift cluster hostname |
| `REDSHIFT_DATABASE` | No | analytics | Redshift database name |
| `REDSHIFT_USER` | No | — | Redshift username |
| `REDSHIFT_PASSWORD` | No | — | Redshift password |
| `REDSHIFT_PORT` | No | 5439 | Redshift port |
| `REDSHIFT_SCHEMA` | No | public | Redshift schema |
| `REDSHIFT_TABLE` | No | claude_daily_facts | Redshift table |
| `GOOGLE_SHEETS_SPREADSHEET_ID` | No | — | Google Sheets spreadsheet ID |
| `GOOGLE_SHEETS_CREDENTIALS_PATH` | No | — | Path to service account JSON key |
| `GOOGLE_SHEETS_TAB_NAME` | No | Claude Usage | Sheet tab name |
| `AWS_ACCESS_KEY_ID` | No | — | AWS credentials for S3 export |
| `AWS_SECRET_ACCESS_KEY` | No | — | AWS secret key |
| `S3_BUCKET` | No | — | S3 bucket name |
| `S3_KEY_PREFIX` | No | claude-usage/ | S3 key prefix |
| `S3_REGION` | No | us-east-1 | AWS region |
| `REPORT_LOOKBACK_DAYS` | No | 7 | Days covered in the weekly report |
| `STREAMLIT_SERVER_ADDRESS` | No | localhost | Streamlit bind address — see security notes |

## Development

```bash
# Install all dependencies
pip install -r requirements.txt
pip install -r requirements-dev.txt

# Install pre-commit hooks (secret scanning)
pre-commit install

# Run the app
streamlit run app.py

# Run tests (no API key required)
python3 -m pytest tests/ -q

# Run tests with coverage
python3 -m pytest tests/ --cov=lib --cov-report=term-missing -q

# Run live API smoke tests (requires ANTHROPIC_ADMIN_KEY in .env)
RUN_LIVE_TESTS=1 python3 -m pytest tests/ -q

# CLI quick-view of recent usage
python3 scripts/summary.py --days 7
```

## Automated Digests

The `scripts/digest.py` script fetches usage and cost data, detects anomalies, checks quotas, and sends Slack/email notifications. Run it on a schedule via GitHub Actions (`.github/workflows/digest.yml` runs weekdays at 07:00 UTC).

To enable: add the required secrets in **Settings → Secrets and variables → Actions** in your GitHub fork. At minimum: `ANTHROPIC_ADMIN_KEY` plus either `SLACK_WEBHOOK_URL` or SMTP credentials.

You can also trigger it manually from the **Actions** tab with an optional `lookback_days` override.

## Identity Mapping

To map API key IDs to human names and teams, create `identity_map.yaml` in the project root:

```yaml
api_keys:
  key_abc123:
    name: "Jane Smith"
    email: "jane@example.com"
    team: "Engineering"
```

The Settings page (page 8) includes an in-browser YAML editor and viewer.

## Architecture

```
app.py                  Entry point — home page + shared sidebar
lib/
  admin_api.py          Anthropic Admin API client (usage, cost, validate, retry)
  claude_code_api.py    Claude Code usage API client
  data.py               Cached fetch/aggregation: usage, cost, cache ROI, daily trend
  anomaly.py            Rolling z-score anomaly detection
  forecast.py           Linear regression forecast, 30-day horizon with CI band
  identity.py           Identity map: YAML load, unified API+CC+web view
  notify.py             Slack Block Kit, outbound webhook, SMTP email
  budgets.py            Per-key quota enforcement
  recommendations.py    Cost optimisation heuristics
  exports.py            Google Sheets + S3 CSV export
  warehouse.py          BigQuery + Redshift export
  pricing.py            Static token pricing table (per model: input/output/cache)
  settings.py           Persistent settings: load/save .dashboard_settings.json
  alert_log.py          Alert history: append to .alert_history.jsonl
  sidebar.py            Shared sidebar: key seed, date range, org switcher, refresh
  theme.py              CSS injection, chart layout defaults, color constants
  utils.py              Display helpers, localhost guard
pages/
  1_team_overview.py    KPIs, daily trend, forecast, budget alerts, model trend
  2_individual.py       Per-key breakdown, model distribution, annotations
  3_claude_code.py      Per-developer Claude Code usage
  4_csv_import.py       Claude.ai web usage via CSV
  5_cache_roi.py        Cache savings ROI and efficiency gaps
  6_anomaly.py          Spend anomaly detection and spike breakdown
  7_people.py           Unified people view, WoW delta, team grouping
  8_settings.py         All settings: Slack, thresholds, exports, budgets
  9_health.py           Health diagnostics: 8 checks
  10_billing.py         Billing & Finance: monthly trend, invoice reconciliation
  11_recommendations.py Cost optimisation recommendations
scripts/
  digest.py             Cron digest: fetch, detect, notify, export
  report.py             Weekly stakeholder report via SMTP (Mondays 08:00 UTC)
  summary.py            CLI quick-view
tests/
  test_dashboard.py     Unit tests + live API smoke tests (opt-in)
```

Data flows from the Anthropic Admin API through `lib/data.py` (5-minute session cache + `@st.cache_data`) into pandas DataFrames, then through aggregation helpers (`build_*`) to Plotly charts rendered by each page module. Settings persist to `.dashboard_settings.json`; alerts append to `.alert_history.jsonl`.

## Security

- **Never commit `.env`** — it contains your Admin API key. `.env` is gitignored.
- **Rotate immediately** if the Admin key is ever committed or otherwise exposed — do this manually in [console.anthropic.com](https://console.anthropic.com).
- **Localhost only** — the Admin key is loaded into browser session state. Do not expose this app on a public or shared network address without additional authentication in front of it.
- **Secret scanning** — a `detect-secrets` pre-commit hook is configured in `.pre-commit-config.yaml`. Run `pre-commit install` after cloning.

## Using with Claude Code

This project includes a `CLAUDE.md` that gives Claude Code full context on the codebase — stack, commands, architecture, and API conventions.

```bash
claude    # Start Claude Code — reads CLAUDE.md automatically
```

## FAQ

**Does this work with multiple Anthropic workspaces?**
Yes. The sidebar includes an org switcher. Configure one Admin API key per workspace in Settings; the dashboard switches context without a restart.

**Can I run this without committing secrets?**
Yes. The `.env` file is gitignored. The Admin key loads into browser session state at startup and never writes to disk.

**Is there a hosted/cloud version?**
No — by design. The Admin key grants read access to your entire org's usage data. The app should only run on `localhost`. See the Security section for details.

**How is this different from the Anthropic Console?**
The Console shows workspace totals. This dashboard adds: per-key breakdowns, team cost allocation (via identity map), rolling anomaly detection, 30-day spend forecasting, budget quota enforcement per key, and automated Slack/email notifications.

**How often does data refresh?**
The auto-refresh interval is configurable in the sidebar (30 s / 60 s / 120 s). Underlying API data has a few minutes of natural lag from the Anthropic API.

**Does it support Claude Code CLI usage tracking?**
Yes. Page 3 shows per-developer Claude Code usage fetched from the Admin API's Claude Code endpoint.

**Can I export data to my data warehouse?**
Yes — BigQuery, Redshift, S3 CSV, and Google Sheets exports are all supported from the Settings page and the daily digest cron script.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). All contributions are welcome — bug fixes, new export integrations, additional chart types, or documentation improvements.

## License

Apache-2.0 — see [LICENSE](LICENSE)
