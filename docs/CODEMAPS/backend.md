<!-- Generated: 2026-06-02 | Files scanned: 32 | Token estimate: ~600 -->

# Backend (API + Support Layer)

## lib/admin_api.py

### Endpoints called
```
GET /v1/organizations/usage_report/messages
  params: starting_at, ending_at, group_by[] (model|api_key_id|workspace_id)
  → get_usage(admin_key, start, end, group_by?) → list[dict]

GET /v1/organizations/cost_report
  params: starting_at, ending_at
  → get_cost(admin_key, start, end) → list[dict]

GET /v1/organizations/usage_report/messages  [1-day window]
  → validate_key(admin_key) → (bool, str)
```

### Internal helpers
```
_get_with_retry(client, url, params, headers, retries=3) → httpx.Response
  exponential backoff on 429 / 5xx

_headers(admin_key)       → {"x-api-key": ..., "anthropic-version": "2023-06-01"}
_iso(dt)                  → "YYYY-MM-DDTHH:MM:SSZ"
_flatten_buckets(data)    → flat list with "timestamp" stamped per row
_paginate(client, url, base_params, headers) → list[dict]  [cursor param: "page"]
_raise_with_detail(resp)  → raises httpx.HTTPStatusError with JSON body
```

### Pagination
Response shape: `{data: [{starting_at, ending_at, results: [...]}], has_more, next_page}`
Cursor sent back as `?page=<token>` on subsequent requests.

---

## lib/claude_code_api.py

### Endpoint called
```
GET /v1/organizations/usage_report/claude_code
  params: starting_at (YYYY-MM-DD only; ending_at not supported)
  → get_claude_code_usage(admin_key, start, end) → list[dict]
```

### Notes
- Date format is date-only (`%Y-%m-%d`), not full ISO datetime
- `end` parameter accepted by function but unused (API limitation)

---

## lib/notify.py

```
send_slack(webhook_url, text)                  POST plain text to Slack
send_slack_blocks(webhook_url, blocks)         POST Block Kit payload to Slack
send_webhook(url, payload)                     POST JSON to arbitrary outbound webhook
send_email(to, subject, body, html?)           SMTP send (plain + optional HTML)

format_digest(summary, anomalies) → str        plain-text digest
format_summary_digest(summary) → str           short usage/cost summary string
format_slack_blocks(summary, anomalies) → list Slack Block Kit blocks
format_html_digest(summary, anomalies) → str   HTML email body
```

SMTP config from env: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, SMTP_FROM

---

## lib/settings.py

```
load_settings() → dict          reads .dashboard_settings.json; returns defaults if missing
save_settings(d)                writes dict to .dashboard_settings.json
get_slack_url() → str           convenience: settings["slack_webhook_url"]
seed_to_session(settings)       copies all settings keys into st.session_state
```

Persisted keys: slack_webhook_url, anomaly_sigma, anomaly_window_days,
anomaly_threshold_usd, allowed_models, key_annotations, orgs,
auto_refresh_secs, alert_retention_days, webhook_url

---

## lib/alert_log.py

```
log_alert(entry: dict)          appends JSON line to .alert_history.jsonl
load_alert_history() → list     reads all lines; returns list of dicts
prune_alert_history(days)       removes entries older than `days` days
```

---

## lib/sidebar.py

```
render_sidebar()
  - loads .env → seeds admin_key into session_state on first load
  - calls seed_to_session(load_settings())
  - renders org switcher (orgs from settings)
  - renders date range picker → start_date, end_date, _start_d, _end_d
  - renders monthly budget input → monthly_budget_usd
  - renders auto-refresh toggle (streamlit-autorefresh)
  - prunes alert history once per session (_alerts_pruned)
```
