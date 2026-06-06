from __future__ import annotations

import httpx
import logging
from datetime import datetime

from lib.admin_api import (
    BASE_URL, _headers, _raise_with_detail, _get_with_retry,
)

logger = logging.getLogger(__name__)


def get_claude_code_usage(
    admin_key: str,
    start: datetime,
    end: datetime,
) -> list[dict]:
    # Endpoint only accepts starting_at in YYYY-MM-DD format; ending_at is not supported.
    params = [("starting_at", start.strftime("%Y-%m-%d"))]

    results = []
    page = None
    with httpx.Client(timeout=30) as client:
        while True:
            p = params[:]
            if page:
                p.append(("page", page))
            url = f"{BASE_URL}/usage_report/claude_code"
            hdrs = _headers(admin_key)
            resp = _get_with_retry(client, url, p, hdrs)
            if not resp.is_success:
                _raise_with_detail(resp)
            body = resp.json()
            data = body.get("data", [])
            for item in data:
                if "results" in item:
                    ts = item.get("starting_at")
                    for r in item["results"]:
                        results.append({"timestamp": ts, **r})
                else:
                    results.append({"timestamp": item.get("starting_at"), **item})
            if not body.get("has_more"):
                break
            page = body.get("next_page")
            if not page:
                break

    return results
