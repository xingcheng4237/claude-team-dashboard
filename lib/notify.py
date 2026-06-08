"""Outbound notifications: Slack webhook + SMTP email + generic webhook.

Configuration via environment variables (loaded from .env):
  SLACK_WEBHOOK_URL       — Slack incoming webhook URL
  SMTP_HOST               — e.g. smtp.gmail.com
  SMTP_PORT               — default 587
  SMTP_USER               — login username
  SMTP_PASS               — login password
  SMTP_FROM               — sender address
  DIGEST_TO_EMAIL         — comma-separated recipient addresses
"""
from __future__ import annotations

import json
import logging
import math
import os
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)


def send_slack(webhook_url: str, text: str) -> None:
    """POST a plain-text message to a Slack incoming webhook."""
    import httpx
    resp = httpx.post(webhook_url, content=json.dumps({"text": text}),
                      headers={"Content-Type": "application/json"}, timeout=10)
    if not resp.is_success:
        raise RuntimeError(f"Slack webhook returned {resp.status_code}: {resp.text}")


def send_slack_blocks(webhook_url: str, payload: dict) -> None:
    """POST a Block Kit payload to a Slack incoming webhook.

    payload must contain a 'blocks' list and a 'text' fallback for notifications.
    """
    import httpx
    resp = httpx.post(webhook_url, content=json.dumps(payload),
                      headers={"Content-Type": "application/json"}, timeout=10)
    if not resp.is_success:
        raise RuntimeError(f"Slack webhook returned {resp.status_code}: {resp.text}")


def send_webhook(url: str, payload: dict) -> None:
    """POST a JSON payload to an arbitrary outbound webhook URL.

    Used for budget/anomaly alerts to Zapier, n8n, or custom endpoints.
    Raises RuntimeError on non-2xx response.
    """
    import httpx
    resp = httpx.post(url, content=json.dumps(payload),
                      headers={"Content-Type": "application/json"}, timeout=10)
    if not resp.is_success:
        raise RuntimeError(f"Webhook returned {resp.status_code}: {resp.text}")


def send_email(*, to: list[str], subject: str, body: str, html_body: str | None = None) -> None:
    """Send an email via SMTP. Attaches HTML alternative when html_body is provided.

    Raises RuntimeError when required env vars are missing or SMTP fails.
    """
    host = os.environ.get("SMTP_HOST", "")
    try:
        port = int(os.environ.get("SMTP_PORT", "587"))
    except ValueError:
        raise RuntimeError(f"SMTP_PORT must be an integer, got: {os.environ.get('SMTP_PORT')!r}")
    user = os.environ.get("SMTP_USER", "")
    password = os.environ.get("SMTP_PASS", "")
    from_addr = os.environ.get("SMTP_FROM", user)

    if not host or not user or not password:
        raise RuntimeError("SMTP_HOST, SMTP_USER, and SMTP_PASS must be set in .env to send email.")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = ", ".join(to)
    msg.attach(MIMEText(body, "plain"))
    if html_body:
        msg.attach(MIMEText(html_body, "html"))

    if port == 465:
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(host, port, context=ctx) as smtp:
            smtp.login(user, password)
            smtp.sendmail(from_addr, to, msg.as_string())
    else:
        with smtplib.SMTP(host, port) as smtp:
            smtp.starttls()
            smtp.login(user, password)
            smtp.sendmail(from_addr, to, msg.as_string())
    logger.info("Email sent to %s — subject: %s", to, subject)


def format_summary_digest(
    daily_df,
    by_model_df,
    by_key_df,
    anomalies_df,
    start,
    end,
    top_n: int = 5,
) -> str:
    """Rich daily digest: period totals + top models + top spenders + anomalies."""
    from lib.data import fmt_tokens

    lines = [
        "Claude API Daily Spend Digest",
        f"Period: {start} – {end}",
        "",
    ]
    if daily_df is not None and not daily_df.empty and "cost_usd" in daily_df.columns:
        total_cost = float(daily_df["cost_usd"].sum())
        total_tokens = int(daily_df["total_tokens"].sum()) if "total_tokens" in daily_df.columns else 0
        lines += [
            f"Total spend:  ${total_cost:,.2f}",
            f"Total tokens: {fmt_tokens(total_tokens)}",
            "",
        ]
    if by_model_df is not None and not by_model_df.empty:
        lines.append("Top models:")
        for _, row in by_model_df.head(3).iterrows():
            lines.append(f"  • {row['model']}: {fmt_tokens(int(row['total_tokens']))} tokens")
        lines.append("")
    if by_key_df is not None and not by_key_df.empty:
        n = min(top_n, len(by_key_df))
        lines.append(f"Top {n} API keys:")
        for _, row in by_key_df.head(n).iterrows():
            key = str(row.get("api_key_id", "?"))
            tokens = fmt_tokens(int(row.get("total_tokens", 0)))
            lines.append(f"  • {key}: {tokens} tokens")
        lines.append("")
    if anomalies_df is not None and not anomalies_df.empty:
        lines.append(f"⚠️  Anomalies: {len(anomalies_df)} day(s) flagged")
        for _, row in anomalies_df.iterrows():
            z_str = f"{row['z_score']:.1f}σ" if math.isfinite(row["z_score"]) else "N/A (std=0)"
            lines.append(
                f"  • {row['date']}  ${row['cost_usd']:.2f}  "
                f"(7d mean ${row['rolling_mean']:.2f}, {z_str})"
            )
    else:
        lines.append("✓  No anomalies.")
    return "\n".join(lines)


def format_digest(anomalies_df, start, end) -> str:
    """Render anomaly events as a plain-text digest suitable for Slack or email body."""
    lines = [
        f"Claude API Spend Anomaly Digest",
        f"Period: {start} – {end}",
        f"Anomalies detected: {len(anomalies_df)}",
        "",
    ]
    if anomalies_df.empty:
        lines.append("No anomalies detected.")
    else:
        for _, row in anomalies_df.iterrows():
            z_str = f"{row['z_score']:.1f}σ" if math.isfinite(row["z_score"]) else "N/A (std=0)"
            lines.append(
                f"• {row['date']}  ${row['cost_usd']:.2f}  "
                f"(7d mean ${row['rolling_mean']:.2f}, {z_str})"
            )
    return "\n".join(lines)


def format_slack_blocks(daily_df, by_model_df, by_key_df, anomalies_df, start, end, top_n: int = 5) -> dict:
    """Build a Slack Block Kit payload for the spend digest.

    Returns a dict with 'text' (notification fallback) and 'blocks' (rich layout).
    """
    from lib.data import fmt_tokens

    total_cost = float(daily_df["cost_usd"].sum()) if daily_df is not None and not daily_df.empty else 0.0
    total_tokens = int(daily_df["total_tokens"].sum()) if daily_df is not None and not daily_df.empty and "total_tokens" in daily_df.columns else 0
    n_anomalies = len(anomalies_df) if anomalies_df is not None and not anomalies_df.empty else 0
    fallback = f"Claude API Digest {start}–{end}: ${total_cost:,.2f} spend, {n_anomalies} anomaly(s)"

    blocks: list = [
        {"type": "header", "text": {"type": "plain_text", "text": "Claude API Spend Digest", "emoji": True}},
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Period*\n{start} – {end}"},
                {"type": "mrkdwn", "text": f"*Total Spend*\n${total_cost:,.2f}"},
                {"type": "mrkdwn", "text": f"*Total Tokens*\n{fmt_tokens(total_tokens)}"},
                {"type": "mrkdwn", "text": f"*Anomalies*\n{'⚠️ ' + str(n_anomalies) + ' day(s)' if n_anomalies else '✅ None'}"},
            ],
        },
        {"type": "divider"},
    ]

    if by_model_df is not None and not by_model_df.empty:
        model_lines = "\n".join(
            f"• {row['model']}: {fmt_tokens(int(row['total_tokens']))}"
            for _, row in by_model_df.head(3).iterrows()
        )
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*Top Models*\n{model_lines}"}})

    if by_key_df is not None and not by_key_df.empty:
        n = min(top_n, len(by_key_df))
        key_lines = "\n".join(
            f"• {row.get('api_key_id', '?')}: {fmt_tokens(int(row.get('total_tokens', 0)))}"
            for _, row in by_key_df.head(n).iterrows()
        )
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*Top {n} API Keys*\n{key_lines}"}})

    if n_anomalies:
        anomaly_lines = "\n".join(
            f"• {row['date']}  ${row['cost_usd']:.2f}"
            for _, row in anomalies_df.iterrows()
        )
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*⚠️ Anomaly Days*\n{anomaly_lines}"}})

    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "Claude Team Dashboard"}]})
    return {"text": fallback, "blocks": blocks}


def is_quiet_hours(quiet_start: int, quiet_end: int) -> bool:
    """Return True if the current UTC hour falls inside the quiet window.

    Handles overnight ranges: start=22, end=7 means suppress 22:00–06:59 UTC.
    """
    from datetime import datetime, timezone
    hour = datetime.now(tz=timezone.utc).hour
    if quiet_start <= quiet_end:
        return quiet_start <= hour < quiet_end
    return hour >= quiet_start or hour < quiet_end


def resolve_route(team: str | None, routes: dict, default_url: str = "") -> str:
    """Return the Slack webhook URL for a given team, falling back to default."""
    if team and routes:
        return routes.get(team, default_url)
    return default_url


def send_routed_alert(
    text: str,
    *,
    alert_type: str,
    dedupe_key: str = "",
    team: str | None = None,
    routes: dict | None = None,
    default_url: str = "",
    quiet_start: int = 0,
    quiet_end: int = 0,
    dedupe_hours: float = 0,
) -> str | None:
    """Send a Slack alert with routing, quiet-hours suppression, and deduplication.

    Returns the webhook URL used on success, or None if suppressed/skipped.
    Raises RuntimeError on send failure (caller decides whether to re-raise).
    """
    from lib.alert_log import is_duplicate, log_alert

    if quiet_start != quiet_end and is_quiet_hours(quiet_start, quiet_end):
        logger.info("Alert suppressed (quiet hours %d–%d UTC): %s", quiet_start, quiet_end, alert_type)
        return None

    if dedupe_hours > 0 and dedupe_key and is_duplicate(alert_type, dedupe_key, dedupe_hours):
        logger.info("Alert suppressed (dedup %dh key=%s): %s", dedupe_hours, dedupe_key, alert_type)
        return None

    url = resolve_route(team, routes or {}, default_url)
    if not url:
        return None

    send_slack(url, text)
    log_alert(alert_type, {"team": team or "", "text": text[:200]}, dedupe_key=dedupe_key)
    return url


def format_weekly_report(daily_df, by_model_df, period_spend: float, prior_spend: float, start, end) -> str:
    """Plain-text weekly stakeholder report."""
    from lib.data import fmt_tokens

    mom = ((period_spend - prior_spend) / prior_spend * 100) if prior_spend > 0 else None
    mom_str = f"{mom:+.1f}% vs prior week" if mom is not None else "no prior week data"
    total_tokens = int(daily_df["total_tokens"].sum()) if daily_df is not None and not daily_df.empty and "total_tokens" in daily_df.columns else 0

    lines = [
        "Claude API — Weekly Spend Report",
        f"Week: {start} – {end}",
        "",
        f"Total spend:  ${period_spend:,.2f}  ({mom_str})",
        f"Total tokens: {fmt_tokens(total_tokens)}",
        "",
    ]
    if by_model_df is not None and not by_model_df.empty:
        lines.append("Top models:")
        for _, row in by_model_df.head(5).iterrows():
            lines.append(f"  • {row['model']}: {fmt_tokens(int(row['total_tokens']))} tokens")
        lines.append("")
    lines += ["—", "Claude Team Dashboard"]
    return "\n".join(lines)


def format_weekly_report_html(daily_df, by_model_df, period_spend: float, prior_spend: float, start, end) -> str:
    """HTML weekly stakeholder report email."""
    from lib.data import fmt_tokens

    mom = ((period_spend - prior_spend) / prior_spend * 100) if prior_spend > 0 else None
    mom_str = f"{mom:+.1f}% vs prior week" if mom is not None else "—"
    mom_color = "#c0392b" if (mom or 0) > 10 else ("#27ae60" if (mom or 0) < -5 else "#333")
    total_tokens = int(daily_df["total_tokens"].sum()) if daily_df is not None and not daily_df.empty and "total_tokens" in daily_df.columns else 0

    def _td(val: str, bold: bool = False) -> str:
        w = "font-weight:bold;" if bold else ""
        return f'<td style="padding:6px 12px;border-bottom:1px solid #eee;{w}">{val}</td>'

    model_rows = ""
    if by_model_df is not None and not by_model_df.empty:
        for _, row in by_model_df.head(5).iterrows():
            model_rows += f"<tr>{_td(str(row['model']))}{_td(fmt_tokens(int(row['total_tokens'])))}</tr>"

    return f"""<!DOCTYPE html>
<html>
<body style="font-family:Arial,sans-serif;color:#333;max-width:600px;margin:0 auto;padding:20px">
  <h2 style="color:#1A1A2E;border-bottom:2px solid #E8327A;padding-bottom:8px">
    Claude API — Weekly Spend Report
  </h2>
  <p style="color:#666">Week: {start} – {end}</p>
  <table style="width:100%;border-collapse:collapse;margin-bottom:24px">
    <tr style="background:#f8f9fa">
      {_td("Total Spend", bold=True)}{_td(f"${period_spend:,.2f}")}
    </tr>
    <tr>
      {_td("vs Prior Week", bold=True)}
      <td style="padding:6px 12px;border-bottom:1px solid #eee;color:{mom_color}">{mom_str}</td>
    </tr>
    <tr style="background:#f8f9fa">
      {_td("Total Tokens", bold=True)}{_td(fmt_tokens(total_tokens))}
    </tr>
  </table>
  {f'''<h3 style="color:#1A1A2E">Top Models</h3>
  <table style="width:100%;border-collapse:collapse;margin-bottom:24px">
    <tr style="background:#f8f9fa">{_td("Model", bold=True)}{_td("Tokens", bold=True)}</tr>
    {model_rows}
  </table>''' if model_rows else ""}
  <p style="color:#999;font-size:12px;border-top:1px solid #eee;padding-top:12px">Claude Team Dashboard</p>
</body>
</html>"""


def format_html_digest(daily_df, by_model_df, by_key_df, anomalies_df, start, end, top_n: int = 5) -> str:
    """Render a rich HTML email digest (inline styles for email client compatibility)."""
    from lib.data import fmt_tokens

    total_cost = float(daily_df["cost_usd"].sum()) if daily_df is not None and not daily_df.empty else 0.0
    total_tokens = int(daily_df["total_tokens"].sum()) if daily_df is not None and not daily_df.empty and "total_tokens" in daily_df.columns else 0
    n_anomalies = len(anomalies_df) if anomalies_df is not None and not anomalies_df.empty else 0

    def _td(val: str, bold: bool = False) -> str:
        w = "font-weight:bold;" if bold else ""
        return f'<td style="padding:6px 12px;border-bottom:1px solid #eee;{w}">{val}</td>'

    model_rows = ""
    if by_model_df is not None and not by_model_df.empty:
        for _, row in by_model_df.head(3).iterrows():
            model_rows += f"<tr>{_td(str(row['model']))}{_td(fmt_tokens(int(row['total_tokens'])))}</tr>"

    key_rows = ""
    if by_key_df is not None and not by_key_df.empty:
        for _, row in by_key_df.head(top_n).iterrows():
            key_rows += f"<tr>{_td(str(row.get('api_key_id', '?')))}{_td(fmt_tokens(int(row.get('total_tokens', 0))))}</tr>"

    anomaly_rows = ""
    anomaly_color = "#fff3cd" if n_anomalies else "#d4edda"
    anomaly_label = f"⚠️ {n_anomalies} day(s) flagged" if n_anomalies else "✅ No anomalies"
    if n_anomalies and anomalies_df is not None:
        for _, row in anomalies_df.iterrows():
            z_str = f"{row['z_score']:.1f}σ" if math.isfinite(row["z_score"]) else "N/A (std=0)"
            anomaly_rows += (
                f'<tr style="background:#fff3cd">'
                f'{_td(str(row["date"]))}'
                f'{_td("$" + "{:.2f}".format(row["cost_usd"]))}'
                f'{_td(z_str)}'
                f"</tr>"
            )

    html = f"""<!DOCTYPE html>
<html>
<body style="font-family:Arial,sans-serif;color:#333;max-width:600px;margin:0 auto;padding:20px">
  <h2 style="color:#1A1A2E;border-bottom:2px solid #E8327A;padding-bottom:8px">Claude API Spend Digest</h2>
  <p style="color:#666">Period: {start} – {end}</p>

  <table style="width:100%;border-collapse:collapse;margin-bottom:24px">
    <tr style="background:#f8f9fa">
      {_td("Total Spend", bold=True)}{_td(f"${total_cost:,.2f}")}
    </tr>
    <tr>
      {_td("Total Tokens", bold=True)}{_td(fmt_tokens(total_tokens))}
    </tr>
    <tr style="background:{anomaly_color}">
      {_td("Anomalies", bold=True)}{_td(anomaly_label)}
    </tr>
  </table>

  {f'''<h3 style="color:#1A1A2E">Top Models</h3>
  <table style="width:100%;border-collapse:collapse;margin-bottom:24px">
    <tr style="background:#f8f9fa">{_td("Model",bold=True)}{_td("Tokens",bold=True)}</tr>
    {model_rows}
  </table>''' if model_rows else ""}

  {f'''<h3 style="color:#1A1A2E">Top API Keys</h3>
  <table style="width:100%;border-collapse:collapse;margin-bottom:24px">
    <tr style="background:#f8f9fa">{_td("API Key",bold=True)}{_td("Tokens",bold=True)}</tr>
    {key_rows}
  </table>''' if key_rows else ""}

  {f'''<h3 style="color:#1A1A2E">⚠️ Anomaly Days</h3>
  <table style="width:100%;border-collapse:collapse;margin-bottom:24px">
    <tr style="background:#f8f9fa">{_td("Date",bold=True)}{_td("Cost",bold=True)}{_td("Z-score",bold=True)}</tr>
    {anomaly_rows}
  </table>''' if anomaly_rows else ""}

  <p style="color:#999;font-size:12px;border-top:1px solid #eee;padding-top:12px">Claude Team Dashboard</p>
</body>
</html>"""
    return html
