#!/usr/bin/env python3
"""Terminal quick-view: today's spend, top model, active keys, anomalies.

Usage:
    python3 scripts/summary.py
    python3 scripts/summary.py --days 7

Exit codes:
    0 — completed (anomalies may or may not be present)
    1 — fatal error (missing key, API failure)
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from lib.data import fetch_usage, fetch_cost, build_daily_trend, build_by_model, build_by_key, fmt_tokens
from lib.anomaly import detect_anomalies
from lib.pricing import PRICING_USD_PER_M_TOKENS


def main() -> None:
    parser = argparse.ArgumentParser(description="Claude API spend summary")
    parser.add_argument("--days", type=int, default=1, help="Lookback window in days (default: 1 = today)")
    args = parser.parse_args()

    admin_key = os.environ.get("ANTHROPIC_ADMIN_KEY", "").strip()
    if not admin_key:
        print("ERROR: ANTHROPIC_ADMIN_KEY is not set.", file=sys.stderr)
        sys.exit(1)

    end = datetime.now(tz=timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=args.days)

    print(f"Claude API Summary — {start.date()} → {end.date()}")
    print("=" * 50)

    try:
        usage_df = fetch_usage(admin_key, start, end)
        cost_df = fetch_cost(admin_key, start, end)
    except Exception as exc:
        print(f"ERROR: API fetch failed: {exc}", file=sys.stderr)
        sys.exit(1)

    if usage_df.empty:
        print("No usage data for period.")
        return

    daily = build_daily_trend(usage_df, cost_df)
    total_cost = float(daily["cost_usd"].sum()) if not daily.empty and "cost_usd" in daily.columns else 0.0
    total_tokens = int(usage_df["total_tokens"].sum()) if "total_tokens" in usage_df.columns else 0
    active_keys = int(usage_df["api_key_id"].nunique()) if "api_key_id" in usage_df.columns else 0

    print(f"  Spend:       ${total_cost:,.4f}")
    print(f"  Tokens:      {fmt_tokens(total_tokens)}")
    print(f"  Active keys: {active_keys}")

    by_model = build_by_model(usage_df)
    if not by_model.empty:
        top = by_model.iloc[0]
        print(f"  Top model:   {top['model']} ({fmt_tokens(int(top['total_tokens']))})")

    by_key = build_by_key(usage_df, pricing=PRICING_USD_PER_M_TOKENS)
    if not by_key.empty:
        top_key = by_key.iloc[0]
        print(f"  Top key:     {top_key['api_key_id']} ({fmt_tokens(int(top_key['total_tokens']))})")

    if not daily.empty and len(daily) >= 3:
        anomalies = detect_anomalies(daily, window=min(7, len(daily)), sigma=2.0)
        if anomalies:
            print(f"\n  ⚠️  Anomalies: {len(anomalies)} day(s)")
            for ev in anomalies:
                print(f"     • {ev.date}  ${ev.cost_usd:.2f} ({ev.z_score:.1f}σ)")
        else:
            print("  ✅ No anomalies.")

    print()


if __name__ == "__main__":
    main()
