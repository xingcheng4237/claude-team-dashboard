#!/usr/bin/env python3
"""Weekly stakeholder spend report — emails a clean summary to finance/leadership.

Usage:
    python3 scripts/report.py

Required env vars:
    ANTHROPIC_ADMIN_KEY    — Admin API key
    DIGEST_TO_EMAIL        — comma-separated recipients
    SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASS / SMTP_FROM

Optional:
    REPORT_LOOKBACK_DAYS   — days to cover (default: 7)
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from lib.data import fetch_usage, fetch_cost, build_daily_trend, build_by_model
from lib.notify import send_email, format_weekly_report, format_weekly_report_html


def main() -> None:
    admin_key = os.environ.get("ANTHROPIC_ADMIN_KEY", "").strip()
    if not admin_key:
        print("ERROR: ANTHROPIC_ADMIN_KEY is not set.", file=sys.stderr)
        sys.exit(1)

    to_emails = [e.strip() for e in os.environ.get("DIGEST_TO_EMAIL", "").split(",") if e.strip()]
    if not to_emails:
        print("ERROR: DIGEST_TO_EMAIL is not set.", file=sys.stderr)
        sys.exit(1)

    lookback = int(os.environ.get("REPORT_LOOKBACK_DAYS") or "7")
    end = datetime.now(tz=timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=lookback)
    prior_start = start - timedelta(days=lookback)

    print(f"Fetching {start.date()} → {end.date()} (prior: {prior_start.date()} → {start.date()}) ...")
    try:
        usage_df = fetch_usage(admin_key, start, end)
        cost_df = fetch_cost(admin_key, start, end)
        prior_cost_df = fetch_cost(admin_key, prior_start, start)
    except Exception as exc:
        print(f"ERROR: API fetch failed: {exc}", file=sys.stderr)
        sys.exit(1)

    daily = build_daily_trend(usage_df, cost_df)
    period_spend = float(cost_df["cost_usd"].sum()) if not cost_df.empty else 0.0
    prior_spend = float(prior_cost_df["cost_usd"].sum()) if not prior_cost_df.empty else 0.0
    by_model = build_by_model(usage_df)

    report = format_weekly_report(daily, by_model, period_spend, prior_spend, start.date(), end.date())
    print("\n--- Weekly Report ---")
    print(report)
    print("---------------------\n")

    html = format_weekly_report_html(daily, by_model, period_spend, prior_spend, start.date(), end.date())
    try:
        send_email(
            to=to_emails,
            subject=f"Claude API Weekly Report — ${period_spend:,.2f} — {start.date()} – {end.date()}",
            body=report,
            html_body=html,
        )
        print(f"Email sent to {to_emails}.")
    except Exception as exc:
        print(f"Email: FAILED — {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
