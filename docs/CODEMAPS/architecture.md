<!-- Generated: 2026-06-02 | Files scanned: 32 | Token estimate: ~500 -->

# Architecture

## Type
Single Streamlit app — internal team dashboard for Claude API usage monitoring.

## System Diagram

```
Browser
  └── Streamlit (app.py)
        ├── lib/sidebar.py        admin key, org switcher, date range, budget, auto-refresh
        └── Pages (multipage)
              ├── 1_team_overview.py  ─┐
              ├── 2_individual.py      │
              ├── 3_claude_code.py     │
              ├── 4_csv_import.py      ├── lib/data.py  (5-min session memo + @st.cache_data)
              ├── 5_cache_roi.py       │     ├── lib/admin_api.py      → api.anthropic.com
              ├── 6_anomaly.py         │     └── lib/claude_code_api.py → api.anthropic.com
              ├── 7_people.py          │
              ├── 8_settings.py       ─┤
              └── 9_health.py        ─┘

lib/anomaly.py       rolling z-score anomaly detection
lib/identity.py      identity_map.yaml → unified person view
lib/forecast.py      linear regression, 30-day horizon
lib/notify.py        Slack Block Kit / webhook / email
lib/settings.py  ←→  .dashboard_settings.json  (read/write)
lib/alert_log.py ←→  .alert_history.jsonl       (append/read)
lib/pricing.py       static token pricing table
lib/theme.py         CSS injection + chart defaults
lib/utils.py         display helpers

scripts/digest.py    cron entry point → notify.py
scripts/summary.py   CLI quick-view

.github/workflows/digest.yml  → cron weekdays 07:00 UTC
```

## Data Flow

```
User sets admin key + date range in sidebar
  → st.session_state["admin_key"], ["start_date"], ["end_date"]
  → page calls fetch_*(admin_key, start, end)
      → _session_memo checks 5-min in-process cache (session_state)
      → on miss: @st.cache_data (cross-session TTL=300s)
      → lib fetches from Anthropic Admin API via httpx
      → returns pd.DataFrame
  → aggregation helpers (build_*) produce chart-ready DataFrames
  → anomaly detection (lib/anomaly.py) on daily cost series
  → identity merge (lib/identity.py) joins API+CC+web rows by person
  → pages render with plotly.express / plotly.graph_objects

Settings flow:
  lib/settings.py loads .dashboard_settings.json on startup
  → lib/sidebar.py seeds all settings keys into st.session_state
  → pages read settings from session_state
  → 8_settings.py writes back via save_settings()

Alert flow:
  6_anomaly.py / 1_team_overview.py detect threshold breach
  → lib/notify.py sends Slack / webhook / email
  → lib/alert_log.py appends to .alert_history.jsonl
```

## Entry Point
`app.py` — run with `streamlit run app.py`
