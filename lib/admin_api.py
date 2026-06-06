from __future__ import annotations

import httpx
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

BASE_URL = "https://api.anthropic.com/v1/organizations"
API_VERSION = "2023-06-01"

logger = logging.getLogger(__name__)

_RETRY_STATUSES = {429, 500, 502, 503, 504}
_MAX_RETRIES = 3
_BACKOFF_SECONDS = [1, 2, 4]  # sleep before attempt 2, 3, 4


def _get_with_retry(client: httpx.Client, url: str, params, headers: dict) -> httpx.Response:
    """Execute a GET request with exponential backoff retry on 429/5xx."""
    for attempt in range(_MAX_RETRIES + 1):
        resp = client.get(url, params=params, headers=headers)
        if resp.status_code not in _RETRY_STATUSES:
            return resp
        if attempt < _MAX_RETRIES:
            wait = _BACKOFF_SECONDS[attempt]
            logger.warning(
                "HTTP %s on %s — retrying in %ss (attempt %d/%d)",
                resp.status_code, url, wait, attempt + 1, _MAX_RETRIES,
            )
            time.sleep(wait)
        else:
            logger.error(
                "HTTP %s on %s — max retries (%d) exhausted",
                resp.status_code, url, _MAX_RETRIES,
            )
    return resp


def _headers(admin_key: str) -> dict[str, str]:
    return {
        "x-api-key": admin_key,
        "anthropic-version": API_VERSION,
    }


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _raise_with_detail(resp: httpx.Response) -> None:
    try:
        detail = resp.json()
    except Exception:
        detail = resp.text
    msg = f"{resp.status_code} {resp.reason_phrase} - {detail}"
    msg = msg.encode("utf-8", errors="replace").decode("utf-8")
    raise httpx.HTTPStatusError(msg, request=resp.request, response=resp)


def _flatten_buckets(data: list[dict]) -> list[dict]:
    """Flatten [{starting_at, ending_at, results: [...]}] into a flat list,
    stamping each result row with the bucket's starting_at timestamp."""
    rows = []
    for bucket in data:
        ts = bucket.get("starting_at")
        for result in bucket.get("results", []):
            rows.append({"timestamp": ts, **result})
    return rows


def _paginate(client: httpx.Client, url: str, base_params: list[tuple[str, str]], headers: dict[str, str]) -> list[dict]:
    """Fetch all pages from a paginated endpoint using the 'page' cursor param."""
    results = []
    page = None
    while True:
        params = base_params[:]
        if page:
            params.append(("page", page))
        resp = _get_with_retry(client, url, params, headers)
        if not resp.is_success:
            _raise_with_detail(resp)
        body = resp.json()
        results.extend(_flatten_buckets(body.get("data", [])))
        if not body.get("has_more"):
            break
        page = body.get("next_page")
        if not page:
            break
    return results


def validate_key(admin_key: str) -> tuple[bool, str]:
    """Quick check that the key is accepted by the API. Returns (ok, message)."""
    now = datetime.now(tz=timezone.utc)
    params = [
        ("starting_at", _iso(now - timedelta(days=1))),
        ("ending_at", _iso(now)),
    ]
    try:
        with httpx.Client(timeout=10) as client:
            resp = _get_with_retry(
                client,
                f"{BASE_URL}/usage_report/messages",
                params,
                _headers(admin_key),
            )
        if resp.status_code == 401:
            return False, "Invalid key (401 Unauthorized)."
        if resp.status_code == 403:
            return False, "Key lacks Admin permissions (403 Forbidden)."
        if resp.is_success:
            return True, "Admin key validated successfully."
        return False, f"Unexpected response: {resp.status_code}"
    except httpx.TransportError as e:
        return False, f"Connection error: {e}"


def get_usage(
    admin_key: str,
    start: datetime,
    end: datetime,
    group_by: Optional[list[str]] = None,
) -> list[dict]:
    if group_by is None:
        group_by = ["model", "api_key_id", "workspace_id"]

    base_params = [
        ("starting_at", _iso(start)),
        ("ending_at", _iso(end)),
    ]
    for dim in group_by:
        base_params.append(("group_by[]", dim))

    with httpx.Client(timeout=30) as client:
        return _paginate(client, f"{BASE_URL}/usage_report/messages", base_params, _headers(admin_key))


def get_cost(
    admin_key: str,
    start: datetime,
    end: datetime,
) -> list[dict]:
    base_params = [
        ("starting_at", _iso(start)),
        ("ending_at", _iso(end)),
    ]
    with httpx.Client(timeout=30) as client:
        return _paginate(client, f"{BASE_URL}/cost_report", base_params, _headers(admin_key))
