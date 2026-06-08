#!/usr/bin/env python3
"""Standalone spend-anomaly digest script for cron / GitHub Actions.

Usage:
    python3 scripts/digest.py

Required env vars (set in .env or CI secrets):
    ANTHROPIC_ADMIN_KEY    — Admin API key
    SLACK_WEBHOOK_URL      — Slack incoming webhook (optional; omit to skip Slack)
    DIGEST_TO_EMAIL        — comma-separated email recipients (optional; omit to skip email)
    ANOMALY_THRESHOLD_USD  — minimum cost to flag (default: 0)
    ANOMALY_SIGMA          — sigma multiplier (default: 2.0)
    ANOMALY_WINDOW_DAYS    — rolling window in days (default: 7)
    ANOMALY_LOOKBACK_DAYS  — how many days of history to analyse (default: 30)

Exit codes:
    0 — completed without errors (anomalies may or may not have been found)
    1 — fatal error (API failure, missing key, notification failure)
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone

# Allow running from repo root without installing the package
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from lib.data import fetch_usage, fetch_cost, build_daily_trend, build_by_model, build_by_key
from lib.anomaly import detect_anomalies, anomalies_to_df
from lib.notify import (
    send_slack, send_slack_blocks, send_email,
    send_routed_alert,
    format_summary_digest, format_slack_blocks, format_html_digest,
)


def main() -> None:
    admin_key = os.environ.get("ANTHROPIC_ADMIN_KEY", "").strip()
    if not admin_key:
        print("ERROR: ANTHROPIC_ADMIN_KEY is not set.", file=sys.stderr)
        sys.exit(1)

    lookback = int(os.environ.get("ANOMALY_LOOKBACK_DAYS") or "30")
    sigma = float(os.environ.get("ANOMALY_SIGMA") or "2.0")
    window = int(os.environ.get("ANOMALY_WINDOW_DAYS") or "7")
    threshold = float(os.environ.get("ANOMALY_THRESHOLD_USD") or "0")
    min_spend = float(os.environ.get("DIGEST_MIN_SPEND_USD") or "0")

    end = datetime.now(tz=timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=lookback)

    print(f"Fetching usage {start.date()} → {end.date()} ...")
    try:
        usage_df = fetch_usage(admin_key, start, end)
        cost_df = fetch_cost(admin_key, start, end)
    except Exception as exc:
        print(f"ERROR: API fetch failed: {exc}", file=sys.stderr)
        sys.exit(1)

    daily = build_daily_trend(usage_df, cost_df)
    if daily.empty or daily["cost_usd"].sum() == 0:
        print("No cost data available. Cost data may lag up to 24 hours.")
        return

    events = detect_anomalies(daily, window=window, sigma=sigma, threshold_usd=threshold)
    anomaly_df = anomalies_to_df(events)
    print(f"Anomalies detected: {len(events)}")

    period_spend = float(daily["cost_usd"].sum()) if not daily.empty else 0.0
    if min_spend > 0 and period_spend < min_spend and not events:
        print(f"Skipping digest: spend ${period_spend:.2f} < threshold ${min_spend:.2f} and no anomalies.")
        return

    from lib.pricing import PRICING_USD_PER_M_TOKENS
    by_model = build_by_model(usage_df)
    by_key = build_by_key(usage_df, pricing=PRICING_USD_PER_M_TOKENS)
    digest = format_summary_digest(daily, by_model, by_key, anomaly_df, start.date(), end.date())
    print("\n--- Digest ---")
    print(digest)
    print("--------------\n")

    errors: list[str] = []

    slack_url = os.environ.get("SLACK_WEBHOOK_URL", "").strip()
    if slack_url:
        try:
            blocks_payload = format_slack_blocks(daily, by_model, by_key, anomaly_df, start.date(), end.date())
            send_slack_blocks(slack_url, blocks_payload)
            print("Slack: sent (Block Kit).")
        except Exception as exc:
            errors.append(f"Slack failed: {exc}")
            print(f"Slack: FAILED — {exc}", file=sys.stderr)

    to_emails = [e.strip() for e in os.environ.get("DIGEST_TO_EMAIL", "").split(",") if e.strip()]
    if to_emails:
        try:
            html_digest = format_html_digest(daily, by_model, by_key, anomaly_df, start.date(), end.date())
            send_email(
                to=to_emails,
                subject=f"Claude API Spend Digest — {len(events)} anomaly(s) · {start.date()} – {end.date()}",
                body=digest,
                html_body=html_digest,
            )
            print(f"Email: sent to {to_emails}.")
        except Exception as exc:
            errors.append(f"Email failed: {exc}")
            print(f"Email: FAILED — {exc}", file=sys.stderr)

    # Quota enforcement
    from lib.settings import load_settings
    from lib.budgets import load_key_budgets, check_key_budgets, format_quota_alerts
    _settings = load_settings()
    _budgets = load_key_budgets(_settings)
    _warn_pct = float(_settings.get("quota_warn_pct", 70.0))
    _critical_pct = float(_settings.get("quota_critical_pct", 90.0))
    _alert_routes = _settings.get("alert_routes", {})
    _quiet = _settings.get("alert_quiet_hours", {"start": 22, "end": 7})
    _dedupe_h = float(_settings.get("alert_dedupe_hours", 4))
    if _budgets and not by_key.empty:
        _quota_alerts = check_key_budgets(by_key, _budgets, warn_pct=_warn_pct, critical_pct=_critical_pct)
        if _quota_alerts:
            _quota_text = format_quota_alerts(_quota_alerts)
            print(_quota_text)
            if slack_url:
                try:
                    send_routed_alert(
                        _quota_text,
                        alert_type="quota_alert",
                        dedupe_key=f"quota-{end.date()}",
                        default_url=slack_url,
                        routes=_alert_routes,
                        quiet_start=_quiet.get("start", 22),
                        quiet_end=_quiet.get("end", 7),
                        dedupe_hours=_dedupe_h,
                    )
                except Exception as exc:
                    print(f"Quota Slack alert: FAILED — {exc}", file=sys.stderr)

    # Custom alert rules (S21)
    _custom_rules = _settings.get("custom_alert_rules", [])
    if _custom_rules:
        try:
            from lib.alert_rules import evaluate_rules, format_rule_alerts
            _rule_alerts = evaluate_rules(daily, by_key, _custom_rules)
            if _rule_alerts:
                _rule_text = format_rule_alerts(_rule_alerts)
                print(_rule_text)
                if slack_url:
                    try:
                        send_routed_alert(
                            _rule_text,
                            alert_type="custom_rule",
                            dedupe_key=f"custom-rules-{end.date()}",
                            default_url=slack_url,
                            routes=_alert_routes,
                            quiet_start=_quiet.get("start", 22),
                            quiet_end=_quiet.get("end", 7),
                            dedupe_hours=_dedupe_h,
                        )
                    except Exception as exc:
                        print(f"Custom rule Slack alert: FAILED — {exc}", file=sys.stderr)
        except Exception as exc:
            print(f"Custom rules skipped: {exc}", file=sys.stderr)

    # Per-team cost summary (requires identity_map.yaml with team fields)
    try:
        from lib.identity import load_identity_map, build_unified_view
        import pandas as _pd
        _idmap = load_identity_map()
        if _idmap:
            _unified = build_unified_view(by_key, _pd.DataFrame(), _pd.DataFrame(), _idmap)
            if "team" in _unified.columns and "api_cost_usd_est" in _unified.columns:
                _team_costs = (
                    _unified.groupby("team")["api_cost_usd_est"]
                    .sum()
                    .sort_values(ascending=False)
                )
                if not _team_costs.empty:
                    for _team_name, _team_spend in _team_costs.items():
                        _team_msg = f"Team cost summary ({_team_name}): ${_team_spend:,.2f}"
                        print(_team_msg)
                        if slack_url or _alert_routes.get(_team_name):
                            try:
                                send_routed_alert(
                                    _team_msg,
                                    alert_type="team_cost_summary",
                                    dedupe_key=f"team-summary-{_team_name}-{end.date()}",
                                    team=_team_name,
                                    routes=_alert_routes,
                                    default_url=slack_url,
                                    quiet_start=_quiet.get("start", 22),
                                    quiet_end=_quiet.get("end", 7),
                                    dedupe_hours=_dedupe_h,
                                )
                            except Exception:
                                pass
    except Exception as _exc:
        print(f"Team summary skipped: {_exc}", file=sys.stderr)

    # BigQuery push
    bq_project = os.environ.get("BQ_PROJECT_ID") or _settings.get("bq_project_id", "")
    bq_dataset = os.environ.get("BQ_DATASET_ID") or _settings.get("bq_dataset_id", "claude_usage")
    bq_table = os.environ.get("BQ_TABLE_ID") or _settings.get("bq_table_id", "daily_facts")
    if bq_project.strip():
        try:
            from lib.warehouse import push_to_bigquery
            n = push_to_bigquery(daily, bq_project.strip(), bq_dataset.strip(), bq_table.strip())
            print(f"BigQuery: {n} rows written to {bq_project}.{bq_dataset}.{bq_table}")
        except Exception as exc:
            errors.append(f"BigQuery failed: {exc}")
            print(f"BigQuery: FAILED — {exc}", file=sys.stderr)

    # Redshift push
    rs_host = os.environ.get("REDSHIFT_HOST") or _settings.get("redshift_host", "")
    if rs_host.strip():
        try:
            from lib.warehouse import push_to_redshift
            n = push_to_redshift(
                daily,
                host=rs_host.strip(),
                database=os.environ.get("REDSHIFT_DATABASE") or _settings.get("redshift_database", ""),
                table=os.environ.get("REDSHIFT_TABLE") or _settings.get("redshift_table", "claude_daily_facts"),
                user=os.environ.get("REDSHIFT_USER") or _settings.get("redshift_user", ""),
                password=os.environ.get("REDSHIFT_PASSWORD", ""),
                port=int(os.environ.get("REDSHIFT_PORT") or _settings.get("redshift_port", 5439)),
                schema=os.environ.get("REDSHIFT_SCHEMA") or _settings.get("redshift_schema", "public"),
            )
            print(f"Redshift: {n} rows written.")
        except Exception as exc:
            errors.append(f"Redshift failed: {exc}")
            print(f"Redshift: FAILED — {exc}", file=sys.stderr)

    # Google Sheets push
    sheets_id = os.environ.get("GOOGLE_SHEETS_SPREADSHEET_ID", "").strip()
    sheets_creds = os.environ.get("GOOGLE_SHEETS_CREDENTIALS_PATH", "").strip()
    sheets_tab = os.environ.get("GOOGLE_SHEETS_TAB_NAME") or "Claude Usage"
    if sheets_id and sheets_creds:
        try:
            from lib.exports import push_row_to_sheets
            top_model = str(by_model.iloc[0]["model"]) if not by_model.empty else "—"
            total_tokens = int(usage_df["total_tokens"].sum()) if not usage_df.empty else 0
            row = [str(end.date()), round(period_spend, 4), total_tokens, top_model]
            push_row_to_sheets(sheets_id, sheets_creds, row, tab_name=sheets_tab)
            print("Google Sheets: row appended.")
        except Exception as exc:
            errors.append(f"Google Sheets failed: {exc}")
            print(f"Google Sheets: FAILED — {exc}", file=sys.stderr)

    # S3 CSV export
    s3_bucket = os.environ.get("S3_BUCKET", "").strip() or _settings.get("s3_bucket", "")
    s3_prefix = os.environ.get("S3_KEY_PREFIX") or _settings.get("s3_key_prefix", "claude-usage/")
    s3_region = os.environ.get("S3_REGION") or _settings.get("s3_region", "us-east-1")
    if s3_bucket:
        try:
            from lib.exports import upload_csv_to_s3
            from lib.data import df_to_csv_bytes
            csv_bytes = df_to_csv_bytes(daily)
            s3_key = f"{s3_prefix}{end.date()}-usage.csv"
            upload_csv_to_s3(csv_bytes, s3_bucket, s3_key, s3_region)
            print(f"S3: uploaded to s3://{s3_bucket}/{s3_key}")
        except Exception as exc:
            errors.append(f"S3 upload failed: {exc}")
            print(f"S3: FAILED — {exc}", file=sys.stderr)

    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
