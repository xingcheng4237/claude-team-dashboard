<!-- Generated: 2026-06-02 | Files scanned: 32 | Token estimate: ~600 -->

# Data Layer

## lib/data.py

### Caching
```
_session_memo(key, fn, *args)   5-min in-process fast path via st.session_state;
                                falls back to @st.cache_data (TTL=300s, cross-session)

fetch_usage_shared(admin_key, start, end)   deduplicated fetch wrapper (session memo)
fetch_cost_shared(admin_key, start, end)    deduplicated fetch wrapper (session memo)
```

### Fetch functions
```
fetch_usage(admin_key, start, end) → pd.DataFrame
  columns: timestamp, model, api_key_id, workspace_id,
           input_tokens, output_tokens, cache_creation_input_tokens,
           cache_read_input_tokens, total_tokens

fetch_cost(admin_key, start, end) → pd.DataFrame
  columns: timestamp, cost (cents), cost_usd (dollars)

fetch_claude_code(admin_key, start, end) → pd.DataFrame
  columns: vary by API response (user/email, tokens, active_days)
```

### Aggregation functions
```
build_team_summary(usage_df, cost_df) → dict
  keys: input_tokens, output_tokens, total_tokens, cost_usd, active_keys

build_daily_trend(usage_df, cost_df) → pd.DataFrame
  columns: date, input_tokens, output_tokens, total_tokens, cost_usd

build_by_model(usage_df) → pd.DataFrame
  columns: model, input_tokens, output_tokens, total_tokens

build_by_key(usage_df, pricing?) → pd.DataFrame
  columns: api_key_id, input_tokens, output_tokens, total_tokens, cost_usd (imputed)
  note: cost imputed from pricing table; API does not provide per-key cost

build_by_workspace(usage_df) → pd.DataFrame
  columns: workspace_id, input_tokens, output_tokens, total_tokens

build_cache_roi(usage_df) → pd.DataFrame
  cache savings per model: cache_read_tokens, estimated_savings_usd

build_daily_cache_roi(usage_df) → pd.DataFrame
  daily cache savings trend

build_cache_efficiency_gaps(usage_df) → pd.DataFrame
  models with low cache hit ratio vs peers (candidates for prompt caching)

build_model_weekly_trend(usage_df) → pd.DataFrame
  weekly token totals per model

build_person_model_breakdown(unified_df) → pd.DataFrame
  per-person cost split by model

build_person_weekly_trend(unified_df) → pd.DataFrame
  weekly cost per person

fmt_tokens(n) → str              human-readable token count (K / M / B)
df_to_csv_bytes(df) → bytes      UTF-8 CSV for st.download_button
```

### Key facts
- `cost` from API is in **cents** → divided by 100 → `cost_usd`
- All timestamps parsed as UTC-aware via `pd.to_datetime(..., utc=True)`
- Cache keyed by `(admin_key, start, end)` — changing any value invalidates after TTL

---

## lib/anomaly.py

```
detect_anomalies(daily_df, sigma?, window_days?) → pd.DataFrame
  rolling z-score on daily cost_usd; flags rows where |z| > sigma

anomalies_to_df(anomalies) → pd.DataFrame
  formats anomaly rows for display

detect_anomalies_by_group(usage_df, group_col, sigma?, window_days?) → pd.DataFrame
  per-key or per-model anomaly detection

compute_row_cost(row, pricing_dict) → float
  imputes cost for a single usage row using lib/pricing.py rates
```

---

## lib/identity.py

```
IDENTITY_MAP_TEMPLATE   YAML template string for bootstrapping identity_map.yaml

load_identity_map(path?) → dict
  loads identity_map.yaml; maps api_key_id → {name, email, team}

build_unified_view(usage_df, cc_df, csv_df, identity_map) → pd.DataFrame
  merges API usage + Claude Code + CSV web usage rows per person
  output columns: person, email, team, source, cost_usd, tokens, ...
```

---

## lib/forecast.py

```
forecast_daily_cost(daily_df, horizon_days=30) → pd.DataFrame
  linear regression on historical daily cost_usd
  returns forecast + lower/upper CI columns (±1.5σ band)
  columns: date, forecast, lower, upper
```

---

## lib/pricing.py

```
PRICING_USD_PER_M_TOKENS  dict[model_name, dict]
  keys per model: input_tokens, output_tokens,
                  cache_read_input_tokens, cache_write_input_tokens
  values: USD per million tokens
```
