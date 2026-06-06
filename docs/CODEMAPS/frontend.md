<!-- Generated: 2026-06-02 | Files scanned: 32 | Token estimate: ~500 -->

# Frontend (Streamlit Pages)

## Page Tree
```
app.py                      Home + sidebar (entry point)
pages/
  1_team_overview.py        7-card KPIs (velocity + cache efficiency), daily trend,
                            forecast chart, budget alerts, month-end forecast,
                            model trend, budget scenario modeler
  2_individual.py           Per-key breakdown, model distribution, allowlist warning,
                            key annotations
  3_claude_code.py          Per-developer Claude Code usage
  4_csv_import.py           Claude.ai web usage via manually exported CSV
  5_cache_roi.py            Cache savings ROI, efficiency gaps by model
  6_anomaly.py              Spend anomaly detection, spike breakdown, per-key anomaly
  7_people.py               Unified people view (API+CC+web), WoW delta,
                            team grouping, cost allocation
  8_settings.py             Slack webhook, anomaly thresholds, model allowlist,
                            key annotations, orgs, auto-refresh, data retention,
                            outbound webhook, identity map viewer, alert history
  9_health.py               Health diagnostics: 8 checks (admin key, .env,
                            identity map, settings file, Slack, webhook,
                            autorefresh pkg, alert log)
```

## Shared State (st.session_state)
```
# Set by sidebar
admin_key              str        Stripped admin API key
start_date             datetime   UTC-aware start of selected range
end_date               datetime   UTC-aware end of selected range (23:59:59)
_start_d               date       date-only start (for Claude Code API)
_end_d                 date       date-only end
monthly_budget_usd     float      Optional monthly budget
_selected_org_idx      int        Active org switcher index
_budget_alerted        set[int]   Debounce set for budget alert days
_alerts_pruned         bool       Once-per-session pruning flag

# Set by pages / uploads
csv_df                 DataFrame  Uploaded CSV (optional, persists across pages)

# Set by settings (seeded from .dashboard_settings.json)
slack_webhook_url      str
anomaly_sigma          float
anomaly_window_days    int
anomaly_threshold_usd  float
allowed_models         list[str]
key_annotations        dict
orgs                   list[dict]
auto_refresh_secs      int
alert_retention_days   int
webhook_url            str
```

## Page → Data mapping
```
1_team_overview   fetch_usage_shared + fetch_cost_shared
                  → build_team_summary, build_daily_trend, build_by_model
                  → forecast_daily_cost, detect_anomalies
2_individual      fetch_usage_shared → build_by_key (with pricing)
3_claude_code     fetch_claude_code → developer bar charts
4_csv_import      CSV upload → preview + usage-per-user; saves csv_df
5_cache_roi       fetch_usage_shared → build_cache_roi, build_cache_efficiency_gaps
6_anomaly         fetch_usage_shared + fetch_cost_shared
                  → detect_anomalies, detect_anomalies_by_group
7_people          fetch_usage_shared + fetch_claude_code + csv_df
                  → build_unified_view, build_person_model_breakdown
8_settings        load_settings / save_settings; renders alert history
9_health          passive checks only; no API calls
```

## Charts (plotly.express / plotly.graph_objects)
```
px.bar    — daily tokens (stacked), by-model, by-key, by-developer, cache ROI
px.line   — daily cost trend, forecast with CI band, model weekly trend
px.pie    — workspace token share
go.Bar    — anomaly spike breakdown
```
