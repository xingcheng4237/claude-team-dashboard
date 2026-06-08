# Data Dictionary

Canonical reference for all data structures, DataFrame schemas, and persistent files in the claude-dashboard project.

> **Cost unit rule:** The Anthropic Admin API returns cost in **cents**. All internal DataFrames and files store cost in **USD** (`cost_usd = raw_cost / 100`). Never store cents.

---

## 1. Usage DataFrame
**Source:** `lib/data.py:fetch_usage` → Anthropic Admin API `/usage`
**Date format:** Full ISO datetime `YYYY-MM-DDTHH:MM:SSZ` (not date-only)

| Column | Type | Notes |
|--------|------|-------|
| `api_key_id` | str | Anthropic API key identifier |
| `model` | str | Full model name, e.g. `claude-sonnet-4-6` |
| `timestamp` | datetime (UTC, tz-naive) | Bucket start time |
| `input_tokens` | int | Raw prompt tokens |
| `output_tokens` | int | Completion tokens |
| `cache_creation_input_tokens` | int | Tokens written to prompt cache |
| `cache_read_input_tokens` | int | Tokens served from prompt cache |
| `total_tokens` | int | Derived: `input_tokens + output_tokens` |

---

## 2. Cost DataFrame
**Source:** `lib/data.py:fetch_cost` → Anthropic Admin API `/cost`
**Limitation:** Cannot be grouped by `api_key_id` — API rejects that `group_by` value. Valid values: `description`, `workspace_id`.

| Column | Type | Notes |
|--------|------|-------|
| `description` | str | Free-text workspace/key label |
| `workspace_id` | str | Workspace identifier |
| `timestamp` | datetime (UTC, tz-naive) | Period start |
| `cost` | float | Raw cents from API (do not use directly) |
| `cost_usd` | float | USD: `cost / 100` |

---

## 3. Claude Code Usage DataFrame
**Source:** `lib/claude_code_api.py:get_claude_code_usage` → Admin API Claude Code endpoint
**Date format:** Date-only `YYYY-MM-DD` — `ending_at` is not supported by this endpoint.

| Column | Type | Notes |
|--------|------|-------|
| `user_id` | str | Developer identifier (email or ID) |
| `input_tokens` | int | |
| `output_tokens` | int | |
| `cache_creation_input_tokens` | int | |
| `cache_read_input_tokens` | int | |

---

## 4. Daily Trend DataFrame
**Source:** `lib/data.py:build_daily_trend`

| Column | Type | Notes |
|--------|------|-------|
| `date` | date | Calendar date |
| `input_tokens` | int | Daily sum |
| `output_tokens` | int | Daily sum |
| `total_tokens` | int | Daily sum |
| `cost_usd` | float | Daily sum (0.0 if no cost data) |

---

## 5. By-Key DataFrame
**Source:** `lib/data.py:build_by_key`

| Column | Type | Notes |
|--------|------|-------|
| `api_key_id` | str | |
| `input_tokens` | int | Period sum |
| `output_tokens` | int | Period sum |
| `total_tokens` | int | Period sum |
| `cache_creation_input_tokens` | int | Period sum (if present in source) |
| `cache_read_input_tokens` | int | Period sum (if present in source) |
| `cost_usd_est` | float\|None | Pricing-estimated cost; `None` if any model SKU is unknown |

---

## 6. Monthly Trend DataFrame
**Source:** `lib/data.py:build_monthly_trend`

| Column | Type | Notes |
|--------|------|-------|
| `month_str` | str | `YYYY-MM` format |
| `total_tokens` | int | Monthly sum |
| `input_tokens` | int | Monthly sum |
| `output_tokens` | int | Monthly sum |
| `cost_usd` | float | Monthly sum |

---

## 7. Cache ROI DataFrame
**Source:** `lib/data.py:build_cache_roi`

| Column | Type | Notes |
|--------|------|-------|
| `model` | str | Claude model name |
| `cache_write_tokens` | int | `cache_creation_input_tokens` sum |
| `cache_read_tokens` | int | `cache_read_input_tokens` sum |
| `read_savings_usd` | float | Savings from cache reads vs full input price |
| `write_overhead_usd` | float | Extra cost of cache writes over input price |
| `net_savings_usd` | float | `read_savings_usd - write_overhead_usd` |

---

## 8. Cache Efficiency Gaps DataFrame
**Source:** `lib/data.py:build_cache_efficiency_gaps`
Keys that use cache-capable models but have <10% cache hit rate.

| Column | Type | Notes |
|--------|------|-------|
| `api_key_id` | str | |
| `model` | str | |
| `uncached_input_tokens` | int | Total input tokens without caching |
| `estimated_missed_savings_usd` | float | Estimated savings at 50% cache hit rate |

---

## 9. Model Weekly Trend DataFrame
**Source:** `lib/data.py:build_model_weekly_trend`

| Column | Type | Notes |
|--------|------|-------|
| `week_start` | date | Monday of the week |
| `model` | str | |
| `total_tokens` | int | Weekly sum for this model |
| `week_total` | int | Total tokens across all models that week |
| `pct_share` | float | `total_tokens / week_total * 100`, 1 d.p. |

---

## 10. Unified People View DataFrame
**Source:** `lib/identity.py:build_unified_view`
Merges API key usage + Claude Code + CSV web usage per person.

| Column | Type | Notes |
|--------|------|-------|
| `display_name` | str | From identity map; falls back to `api_key_id` |
| `email` | str | Canonical email |
| `team` | str | Team/group from `identity_map.yaml` |
| `total_tokens` | int | Sum across all sources |
| `cost_usd_est` | float | Pricing-estimated cost |
| `api_tokens` | int | Tokens from API key usage |
| `cc_tokens` | int | Tokens from Claude Code |
| `web_tokens` | int | Tokens from CSV web import |

---

## 11. AnomalyEvent Dataclass
**Source:** `lib/anomaly.py`

| Field | Type | Notes |
|-------|------|-------|
| `date` | date | Day of the detected spike |
| `cost_usd` | float | Actual cost that day |
| `rolling_mean` | float | Mean of prior `window` days |
| `rolling_std` | float | Std dev of prior `window` days |
| `z_score` | float | `(cost_usd - mean) / std`; `99.0` when std == 0 |
| `threshold_usd` | float | Minimum cost to trigger (configured) |

---

## 12. Pricing Table
**Source:** `lib/pricing.py:PRICING_USD_PER_M_TOKENS`
Static dict keyed by canonical model name. All rates are USD per million tokens.

| Field | Type | Notes |
|-------|------|-------|
| `input_tokens` | float | USD / 1M input tokens |
| `output_tokens` | float | USD / 1M output tokens |
| `cache_creation_input_tokens` | float | USD / 1M cache-write tokens (default: 1.25× input rate) |
| `cache_read_input_tokens` | float | USD / 1M cache-read tokens (default: 0.1× input rate) |

**Cache note:** The API does not distinguish 5-min vs 1-hour cache writes. The 5-minute rate (1.25× base) is assumed. Teams using 1-hour caching heavily will see underestimated costs.

---

## 13. Settings (`/.dashboard_settings.json`)
**Source:** `lib/settings.py:DEFAULTS`
Persisted locally; never committed to git.

| Key | Type | Default | Notes |
|-----|------|---------|-------|
| `slack_webhook_url` | str | `""` | Overrides `SLACK_WEBHOOK_URL` env var |
| `anomaly_sigma` | float | `2.0` | Z-score threshold for anomaly detection |
| `anomaly_window_days` | int | `7` | Rolling window size in days |
| `anomaly_threshold_usd` | float | `0.0` | Min daily cost (USD) to trigger anomaly |
| `allowed_models` | list[str] | `[]` | Approved model substrings; empty = all allowed |
| `key_annotations` | dict | `{}` | `api_key_id_prefix → human label` |
| `orgs` | list[dict] | `[]` | `[{"name": str, "admin_key": str}]` multi-org |
| `org_budgets` | dict | `{}` | `{"Workspace Name": monthly_limit_usd}` |
| `alert_routes` | dict | `{}` | `{"Team Name": "https://hooks.slack.com/..."}` |
| `alert_quiet_hours` | dict | `{"start": 22, "end": 7}` | UTC hours to suppress alerts |
| `alert_dedupe_hours` | int | `4` | Suppress duplicate alert within this window |
| `auto_refresh_secs` | int | `0` | 0 = disabled |
| `alert_retention_days` | int | `90` | Days to keep alert history |
| `webhook_url` | str | `""` | Generic outbound webhook |
| `google_sheets_spreadsheet_id` | str | `""` | |
| `google_sheets_credentials_path` | str | `""` | Path to service account JSON |
| `google_sheets_tab_name` | str | `"Claude Usage"` | |
| `s3_bucket` | str | `""` | |
| `s3_key_prefix` | str | `"claude-usage/"` | |
| `s3_region` | str | `"us-east-1"` | |
| `key_budgets` | dict | `{}` | `{api_key_id_prefix: monthly_limit_usd}` |
| `quota_warn_pct` | float | `70.0` | Alert at this % of budget |
| `bq_project_id` | str | `""` | BigQuery project |
| `bq_dataset_id` | str | `"claude_usage"` | |
| `bq_table_id` | str | `"daily_facts"` | |
| `redshift_host` | str | `""` | |
| `redshift_database` | str | `""` | |
| `redshift_table` | str | `"claude_daily_facts"` | |
| `redshift_schema` | str | `"public"` | |
| `redshift_port` | int | `5439` | |
| `redshift_user` | str | `""` | |

---

## 14. Alert History (`/.alert_history.jsonl`)
**Source:** `lib/alert_log.py`
One JSON object per line. Never committed to git.

| Field | Type | Notes |
|-------|------|-------|
| `ts` | str | ISO 8601 UTC, e.g. `2026-06-02T07:00:00Z` |
| `type` | str | `budget_80`, `budget_100`, or `anomaly` |
| `dedupe_key` | str | Composite key used for deduplication within `alert_dedupe_hours` |
| `details` | dict | Alert payload (varies by type) |

---

## 15. Identity Map (`/identity_map.yaml`)
**Source:** `lib/identity.py:load_identity_map`
Optional file; if absent, the unified view falls back to raw API key IDs.

```yaml
- name: "Alice Smith"
  email: "alice@example.com"       # canonical display identity
  api_key_ids:                      # one or more Admin API key IDs
    - "key_01abc123"
  cc_email: "alice@example.com"    # Claude Code API email (omit if same as email)
  web_email: "alice@example.com"   # claude.ai CSV email (omit if same as email)
  team: "Engineering"              # used for chargeback grouping
```

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `name` | str | yes | Display name |
| `email` | str | yes | Canonical email |
| `api_key_ids` | list[str] | no | Admin API key IDs for this person |
| `cc_email` | str | no | Override email for Claude Code join |
| `web_email` | str | no | Override email for CSV web import join |
| `team` | str | no | Team/group label for chargeback |

---

## Key Gotchas

| Issue | Detail |
|-------|--------|
| **Cents vs USD** | Admin API `/cost` returns cents. `fetch_cost()` divides by 100 into `cost_usd`. Never store the raw `cost` column. |
| **Date format mismatch** | Usage/cost endpoints use full ISO datetime (`YYYY-MM-DDTHH:MM:SSZ`). Claude Code endpoint uses date-only (`YYYY-MM-DD`) and ignores `ending_at`. |
| **No per-key cost from API** | The cost endpoint does not support `group_by=api_key_id`. Per-key cost (`cost_usd_est`) is always pricing-imputed, not from the API. |
| **Cache write rate ambiguity** | API does not distinguish 5-min vs 1-hour cache writes. Dashboard assumes 5-min rate (1.25× input). |
| **Pagination cursor** | Cursor param is `page` — not `next_page`. The API rejects `next_page`. |
| **`total_tokens` is derived** | Not returned by the API. Computed as `input_tokens + output_tokens` in `fetch_usage()`. |
