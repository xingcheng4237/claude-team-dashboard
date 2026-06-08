"""Persistent dashboard settings stored in .dashboard_settings.json.

Keys stored:
  slack_webhook_url     — Slack incoming webhook (overrides SLACK_WEBHOOK_URL env var)
  anomaly_sigma         — z-score threshold (default 2.0)
  anomaly_window_days   — rolling window in days (default 7)
  anomaly_threshold_usd — minimum USD cost to flag (default 0)
  allowed_models        — list of approved model name substrings; empty = all allowed
  key_annotations       — dict mapping api_key_id prefix → human note
"""
from __future__ import annotations

import json
import os
from pathlib import Path

_SETTINGS_PATH = Path(__file__).parent.parent / ".dashboard_settings.json"

DEFAULTS: dict = {
    "slack_webhook_url": "",
    "anomaly_sigma": 2.0,
    "anomaly_window_days": 7,
    "anomaly_threshold_usd": 0.0,
    "allowed_models": [],
    "key_annotations": {},
    "orgs": [],               # list of {"name": str, "admin_key": str}
    "org_budgets": {},        # {"Workspace Name": monthly_limit_usd}
    # Alert routing & noise reduction
    "alert_routes": {},       # {"Team Name": "https://hooks.slack.com/..."} per-team webhook
    "alert_quiet_hours": {"start": 22, "end": 7},  # suppress alerts outside UTC working hours
    "alert_dedupe_hours": 4,  # suppress duplicate alert (same type+key) within this window
    "auto_refresh_secs": 0,   # 0 = disabled; e.g. 300 for 5-min auto-refresh
    "alert_retention_days": 90,
    "webhook_url": "",         # generic outbound webhook URL
    # Google Sheets export
    "google_sheets_spreadsheet_id": "",
    "google_sheets_credentials_path": "",
    "google_sheets_tab_name": "Claude Usage",
    # S3 export
    "s3_bucket": "",
    "s3_key_prefix": "claude-usage/",
    "s3_region": "us-east-1",
    # Per-key budget quotas
    "key_budgets": {},            # {api_key_id_prefix: monthly_limit_usd}
    "quota_warn_pct": 70.0,       # alert when key hits this % of its budget
    "quota_critical_pct": 90.0,   # escalate to critical level at this %
    # Custom alert rules (S21)
    "custom_alert_rules": [],  # list of {metric, op, threshold, description}
    # BigQuery export
    "bq_project_id": "",
    "bq_dataset_id": "claude_usage",
    "bq_table_id": "daily_facts",
    # Redshift export
    "redshift_host": "",
    "redshift_database": "",
    "redshift_table": "claude_daily_facts",
    "redshift_schema": "public",
    "redshift_port": 5439,
    "redshift_user": "",
}


def load_settings() -> dict:
    """Return merged settings: file values overlaid on DEFAULTS."""
    if not _SETTINGS_PATH.exists():
        return dict(DEFAULTS)
    try:
        stored = json.loads(_SETTINGS_PATH.read_text())
    except json.JSONDecodeError as e:
        logger.warning("Could not parse .dashboard_settings.json (%s); using defaults", e)
        return dict(DEFAULTS)
    merged = dict(DEFAULTS)
    merged.update({k: v for k, v in stored.items() if k in DEFAULTS})
    return merged


def save_settings(settings: dict) -> None:
    """Persist settings to disk (only keys in DEFAULTS are written)."""
    clean = {k: settings[k] for k in DEFAULTS if k in settings}
    try:
        _SETTINGS_PATH.write_text(json.dumps(clean, indent=2))
    except OSError as e:
        raise RuntimeError(f"Failed to save settings to {_SETTINGS_PATH}: {e}") from e


def get_slack_url(session_state=None) -> str:
    """Resolve Slack webhook URL: session_state → settings file → env var."""
    if session_state is not None:
        url = session_state.get("slack_webhook_url", "")
        if url:
            return url.strip()
    s = load_settings()
    if s.get("slack_webhook_url"):
        return s["slack_webhook_url"].strip()
    return os.environ.get("SLACK_WEBHOOK_URL", "").strip()


def seed_to_session(session_state) -> None:
    """Populate session_state from settings file (only if key not already set)."""
    s = load_settings()
    for key, val in s.items():
        if key not in session_state:
            session_state[key] = val
