"""Stakeholder snapshot — generates a self-contained HTML report for download or email."""
from __future__ import annotations

import html
from datetime import date

import pandas as pd


def _fmt_usd(v: float) -> str:
    return f"${v:,.2f}"


def _fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def _table_rows(df: pd.DataFrame, cols: list[str], formatters: dict | None = None) -> str:
    formatters = formatters or {}
    rows = []
    for _, row in df.iterrows():
        cells = "".join(
            f"<td>{html.escape(str(formatters.get(c, lambda x: x)(row[c])))}</td>"
            for c in cols if c in row.index
        )
        rows.append(f"<tr>{cells}</tr>")
    return "\n".join(rows)


def generate_html_snapshot(
    daily: pd.DataFrame,
    by_model: pd.DataFrame,
    by_key: pd.DataFrame,
    anomaly_df: pd.DataFrame,
    start: date,
    end: date,
    budget_usd: float = 0.0,
) -> str:
    """Return a self-contained HTML report string."""
    period_spend = float(daily["cost_usd"].sum()) if not daily.empty and "cost_usd" in daily.columns else 0.0
    total_tokens = int(daily["total_tokens"].sum()) if not daily.empty and "total_tokens" in daily.columns else 0
    active_keys = int(by_key["api_key_id"].nunique()) if not by_key.empty and "api_key_id" in by_key.columns else 0
    n_anomalies = len(anomaly_df) if anomaly_df is not None and not anomaly_df.empty else 0

    budget_bar = ""
    if budget_usd > 0:
        pct = min(period_spend / budget_usd * 100, 100)
        color = "#ef4444" if pct >= 90 else "#f59e0b" if pct >= 70 else "#22c55e"
        budget_bar = f"""
        <div class="budget-bar-wrap">
          <div class="budget-label">Budget: {_fmt_usd(period_spend)} / {_fmt_usd(budget_usd)} ({pct:.0f}%)</div>
          <div class="budget-bar"><div class="budget-fill" style="width:{pct:.1f}%;background:{color}"></div></div>
        </div>"""

    model_rows = ""
    if not by_model.empty:
        model_rows = _table_rows(
            by_model.head(5),
            ["model", "total_tokens", "input_tokens", "output_tokens"],
            {"total_tokens": _fmt_tokens, "input_tokens": _fmt_tokens, "output_tokens": _fmt_tokens},
        )

    key_rows = ""
    cost_col_present = False
    if not by_key.empty:
        cost_col = "cost_usd_est" if "cost_usd_est" in by_key.columns else None
        cost_col_present = cost_col is not None
        key_cols = ["api_key_id", "total_tokens"]
        key_fmts: dict = {"total_tokens": _fmt_tokens}
        if cost_col:
            key_cols.append(cost_col)
            key_fmts[cost_col] = _fmt_usd
        key_rows = _table_rows(by_key.head(10), key_cols, key_fmts)

    anomaly_rows = ""
    if n_anomalies > 0:
        anomaly_rows = _table_rows(
            anomaly_df.head(10),
            [c for c in ["date", "cost_usd", "zscore"] if c in anomaly_df.columns],
            {"cost_usd": _fmt_usd, "zscore": lambda v: f"{v:.1f}σ"},
        )

    anomaly_section = ""
    if n_anomalies:
        anomaly_section = (
            "<section><h2>Anomalies detected</h2>"
            "<table><thead><tr><th>Date</th><th>Cost</th><th>Z-score</th></tr></thead>"
            f"<tbody>{anomaly_rows}</tbody></table></section>"
        )

    cost_th = "<th>Est. cost</th>" if cost_col_present else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Claude Usage Snapshot &mdash; {start} to {end}</title>
<style>
  body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;margin:0;padding:24px;background:#f8fafc;color:#1e293b}}
  h1{{font-size:1.5rem;margin-bottom:4px}}
  .period{{color:#64748b;font-size:.9rem;margin-bottom:24px}}
  .kpis{{display:flex;gap:16px;flex-wrap:wrap;margin-bottom:24px}}
  .kpi{{background:#fff;border-radius:8px;padding:16px 20px;min-width:140px;box-shadow:0 1px 3px rgba(0,0,0,.08)}}
  .kpi .val{{font-size:1.6rem;font-weight:700;margin:4px 0}}
  .kpi .lbl{{font-size:.78rem;color:#64748b;text-transform:uppercase;letter-spacing:.04em}}
  .budget-bar-wrap{{margin-bottom:24px}}
  .budget-label{{font-size:.85rem;margin-bottom:6px}}
  .budget-bar{{height:10px;background:#e2e8f0;border-radius:5px;overflow:hidden}}
  .budget-fill{{height:100%;border-radius:5px}}
  section{{background:#fff;border-radius:8px;padding:20px;margin-bottom:20px;box-shadow:0 1px 3px rgba(0,0,0,.08)}}
  h2{{font-size:1rem;font-weight:600;margin:0 0 12px}}
  table{{width:100%;border-collapse:collapse;font-size:.85rem}}
  th{{text-align:left;padding:6px 8px;border-bottom:2px solid #e2e8f0;font-weight:600;color:#475569}}
  td{{padding:6px 8px;border-bottom:1px solid #f1f5f9}}
  tr:last-child td{{border-bottom:none}}
  .footer{{color:#94a3b8;font-size:.75rem;margin-top:24px;text-align:center}}
</style>
</head>
<body>
<h1>Claude API Usage Snapshot</h1>
<div class="period">{start} &mdash; {end}</div>
<div class="kpis">
  <div class="kpi"><div class="lbl">Period spend</div><div class="val">{_fmt_usd(period_spend)}</div></div>
  <div class="kpi"><div class="lbl">Total tokens</div><div class="val">{_fmt_tokens(total_tokens)}</div></div>
  <div class="kpi"><div class="lbl">Active keys</div><div class="val">{active_keys}</div></div>
  <div class="kpi"><div class="lbl">Anomalies</div><div class="val">{n_anomalies}</div></div>
</div>
{budget_bar}
<section>
<h2>Top models by token volume</h2>
<table>
<thead><tr><th>Model</th><th>Total tokens</th><th>Input</th><th>Output</th></tr></thead>
<tbody>{model_rows or "<tr><td colspan='4'>No data</td></tr>"}</tbody>
</table>
</section>
<section>
<h2>Top API keys</h2>
<table>
<thead><tr><th>Key</th><th>Tokens</th>{cost_th}</tr></thead>
<tbody>{key_rows or "<tr><td colspan='3'>No data</td></tr>"}</tbody>
</table>
</section>
{anomaly_section}
<div class="footer">Generated by Claude Team Dashboard &middot; {end}</div>
</body>
</html>"""
