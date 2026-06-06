from __future__ import annotations

"""Shared utility helpers used by app.py and pages/."""

import os
import pandas as pd
from typing import Optional


# ── P1-B: Localhost exposure guard ────────────────────────────────────────────

_WARNING_MSG = (
    "⚠️ Warning: This app is running on a non-localhost address. "
    "Your Anthropic Admin API key is exposed to anyone who can reach this server."
)

_SAFE_ADDRESSES = {"", "localhost", "127.0.0.1"}


def check_localhost_exposure(st) -> None:
    """Show a persistent st.warning if the Streamlit server is bound to a non-localhost address.

    Checks both st.get_option('server.address') and the STREAMLIT_SERVER_ADDRESS
    environment variable so that Docker / systemd deployments are also caught.
    """
    option_addr = (st.get_option("server.address") or "").strip().lower()
    env_addr = os.environ.get("STREAMLIT_SERVER_ADDRESS", "").strip().lower()

    exposed = (
        option_addr not in _SAFE_ADDRESSES
        or env_addr not in _SAFE_ADDRESSES
    )
    if exposed:
        st.warning(_WARNING_MSG)


# ── P1-C: Page logic helpers ──────────────────────────────────────────────────

def resolve_column(df: pd.DataFrame, keywords: list[str]) -> Optional[str]:
    """Return the first column name whose lowercase value contains any of the given keywords.

    Used by pages to discover user/token/days columns without hard-coding names.

    Args:
        df: DataFrame whose columns to search.
        keywords: Substrings to look for (e.g. ["user", "email"]).

    Returns:
        The first matching column name, or None if no match.
    """
    for col in df.columns:
        if any(kw in col.lower() for kw in keywords):
            return col
    return None


def model_color(model: str) -> str:
    """Return a hex colour for a Claude model name (opus/sonnet/haiku palette).

    Mirrors the inline ``_model_color`` helper previously embedded in
    ``pages/1_team_overview.py``.
    """
    m = model.lower()
    if "opus" in m:
        return "#7C3AED"   # purple
    if "sonnet" in m:
        return "#2563EB"   # blue
    if "haiku" in m:
        return "#059669"   # green
    return "#6B7280"        # gray fallback


def build_display_cols(df: pd.DataFrame) -> list[str]:
    """Return an ordered list of columns suitable for the individual-usage table.

    Column order: [name?, email?, api_key_id?, input_tokens?, output_tokens?, total_tokens?]
    Only columns that actually exist in *df* are included.

    Mirrors the display-column assembly logic previously inline in
    ``pages/2_individual.py``.
    """
    candidates = ["api_key_id"]
    if "name" in df.columns:
        candidates.insert(0, "name")
    if "email" in df.columns:
        pos = candidates.index("name") + 1 if "name" in candidates else 0
        candidates.insert(pos, "email")
    candidates += ["input_tokens", "output_tokens", "total_tokens"]
    return [c for c in candidates if c in df.columns]


def csv_identify_columns(df: pd.DataFrame) -> dict:
    """Identify user, token, and model columns in a CSV-export DataFrame.

    Returns a dict with keys:
        user_col  -- first column containing "email", "user", or "name" (or None)
        token_cols -- list of columns containing "token"
        model_col  -- first column containing "model" (or None)

    Mirrors the column-sniffing logic previously inline in ``pages/4_csv_import.py``.
    """
    # Match "email" or "user" anywhere in the column name.
    # Match "name" only when the column literally equals "name" or starts with "name"
    # (e.g. "name", "name_first") — NOT for "model_name", "display_name", etc.
    def _is_user_col(col: str) -> bool:
        c = col.lower()
        if "email" in c or "user" in c:
            return True
        return c == "name" or c.startswith("name_")

    user_col = next((c for c in df.columns if _is_user_col(c)), None)
    token_cols = [c for c in df.columns if "token" in c]
    model_col = next((c for c in df.columns if "model" in c), None)
    return {"user_col": user_col, "token_cols": token_cols, "model_col": model_col}


# ── date_range_caption ─────────────────────────────────────────────────────────

def date_range_caption(start, end, fetched_at: Optional[str] = None) -> str:
    """Return a human-readable date range string for use as a st.caption()."""
    s = start.strftime("%b %-d")
    e = end.strftime("%b %-d, %Y")
    base = f"Showing {s} – {e}"
    if fetched_at:
        return f"Last refreshed: {fetched_at} · Cache TTL: 5 min · {base}"
    return base
