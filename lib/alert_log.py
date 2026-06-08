"""Alert history log — appends alert events to .alert_history.jsonl.

Each line: {"ts": "2026-06-02T07:00:00Z", "type": "budget_80", "dedupe_key": "...", "details": {...}}

Alert types:
  budget_80     — MTD spend crossed 80% of monthly budget
  budget_100    — MTD spend crossed 100% of monthly budget
  anomaly       — spend anomaly detected on a given date
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

_LOG_PATH = Path(__file__).parent.parent / ".alert_history.jsonl"


def log_alert(alert_type: str, details: dict, dedupe_key: str = "") -> None:
    """Append one alert event to the log file."""
    record = {
        "ts": datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "type": alert_type,
        "dedupe_key": dedupe_key,
        "details": details,
    }
    with _LOG_PATH.open("a") as f:
        f.write(json.dumps(record) + "\n")


def is_duplicate(alert_type: str, dedupe_key: str, hours: float) -> bool:
    """Return True if an alert with the same type+dedupe_key fired within the last `hours`."""
    if not _LOG_PATH.exists() or hours <= 0 or not dedupe_key:
        return False
    cutoff = datetime.now(tz=timezone.utc) - timedelta(hours=hours)
    try:
        for line in _LOG_PATH.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                if rec.get("type") != alert_type or rec.get("dedupe_key") != dedupe_key:
                    continue
                ts = datetime.fromisoformat(rec["ts"].replace("Z", "+00:00"))
                if ts >= cutoff:
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def prune_alert_history(retention_days: int) -> int:
    """Remove entries older than retention_days. Returns number of lines removed."""
    if not _LOG_PATH.exists() or retention_days <= 0:
        return 0
    import datetime as _dt
    cutoff = datetime.now(tz=_dt.timezone.utc) - _dt.timedelta(days=retention_days)
    kept, removed = [], 0
    try:
        for line in _LOG_PATH.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ts_str = json.loads(line).get("ts", "")
                ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                if ts >= cutoff:
                    kept.append(line)
                else:
                    removed += 1
            except Exception:
                kept.append(line)
        _LOG_PATH.write_text("\n".join(kept) + ("\n" if kept else ""))
    except Exception:
        pass
    return removed


def load_alert_history(n: int = 200) -> pd.DataFrame:
    """Return last n alert records as a DataFrame (newest first)."""
    if not _LOG_PATH.exists():
        return pd.DataFrame(columns=["ts", "type", "details"])
    records = []
    try:
        lines = _LOG_PATH.read_text().splitlines()
        for line in reversed(lines[-n:]):
            line = line.strip()
            if line:
                records.append(json.loads(line))
    except Exception:
        pass
    if not records:
        return pd.DataFrame(columns=["ts", "type", "details"])
    df = pd.DataFrame(records)
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df
