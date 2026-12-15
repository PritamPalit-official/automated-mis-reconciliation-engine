"""Formatted Executive HTML Variance Memo generator for Monthly MIS Close."""

from __future__ import annotations

import html
from datetime import datetime, timezone
from typing import Any, List, Mapping, Optional


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _fmt_inr(value: float, signed: bool = False) -> str:
    num = float(value)
    if signed:
        sign = "+" if num > 0 else ("-" if num < 0 else "")
        return f"{sign}INR {abs(num):,.2f}"
    if num < 0:
        return f"-INR {abs(num):,.2f}"
    return f"INR {num:,.2f}"


def generate_executive_variance_memo_html(
    summary: Mapping[str, Any],
    audit_stats: Optional[Mapping[str, Any]] = None,
    generated_at: Optional[str] = None,
) -> str:
    """Render a self-contained, print-ready Executive HTML Variance Memo."""
    ts = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    psi = summary.get("psi_monitor", {})
    contracts = summary.get("contract_validation", {})
    bridge_rows: List[Mapping[str, Any]] = list(summary.get("bridge_table", []))
    exc_rows: List[Mapping[str, Any]] = list(summary.get("exception_summary", []))
    pnl_rows: List[Mapping[str, Any]] = list(summary.get("monthly_pnl", []))
    psi_dims: List[Mapping[str, Any]] = list(psi.get("dimensions", []))

    prior_month = _esc(psi.get("prior_month", "Prior"))
    current_month = _esc(psi.get("current_month", "Current"))
    total_orders = int(summary.get("total_orders", 0))
    match_rate = float(summary.get("reconciliation_match_rate_pct", 0.0))
    flagged_orders = int(summary.get("flagged_orders", 0))
    exposure = float(summary.get("total_rupee_exposure_inr", 0.0))
    prior_margin = float(summary.get("prior_margin_inr", 0.0))
    current_margin = float(summary.get("current_margin_inr", 0.0))
    margin_delta = float(summary.get("exact_margin_delta_inr", 0.0))
    residual = float(summary.get("residual_inr", 0.0))
    pass_rate = float(contracts.get("overall_pass_rate_pct", 100.0))
    total_lines = int(contracts.get("total_input_rows", 0))
    quarantined = int(contracts.get("total_quarantined_rows", 0))
    max_psi = float(psi.get("max_psi", 0.0))
    psi_status = _esc(psi.get("overall_status", "STABLE"))
    disc_bps = float(psi.get("discount_leakage_delta_bps", 0.0))

    bridge_html_rows = []
    for idx, row in enumerate(bridge_rows):
        comp = _esc(row.get("component", ""))
        imp = float(row.get("impact_inr", 0.0))
        is_endpoint = idx == 0 or idx == len(bridge_rows) - 1
        cls = "endpoint" if is_endpoint else ("pos" if imp >= 0 else "neg")
        formatted = _fmt_inr(imp, signed=not is_endpoint)
        bridge_html_rows.append(
            f"<tr class='{cls}'><td>{comp}</td><td class='num'>{_esc(formatted)}</td></tr>"
        )

    exc_html_rows = []
    for row in exc_rows:
        etype = _esc(row.get("exception_type", ""))
        cnt = int(row.get("order_count", 0))
        share = float(row.get("share_pct", 0.0))
        imp = float(row.get("total_rupee_impact_inr", 0.0))
        badge_cls = "ok" if etype == "RECONCILED_OK" else "warn"
        exc_html_rows.append(
            f"<tr><td><span class='badge {badge_cls}'>{etype}</span></td>"
            f"<td class='num'>{cnt:,}</td>"
            f"<td class='num'>{share:.3f}%</td>"
            f"<td class='num'>{_esc(_fmt_inr(imp))}</td></tr>"
        )

    psi_html_rows = []
    for dim in psi_dims:
        st_label = _esc(dim.get("status", "STABLE"))
        badge_cls = "alert" if st_label == "DRIFT_ALERT" else ("warn" if st_label == "MODERATE_SHIFT" else "ok")
        psi_html_rows.append(
            f"<tr><td>{_esc(dim.get('dimension', ''))}</td>"
            f"<td class='num'>{float(dim.get('psi', 0.0)):.4f}</td>"
            f"<td><span class='badge {badge_cls}'>{st_label}</span></td>"
            f"<td>{_esc(dim.get('prior_top_bucket', ''))} &rarr; {_esc(dim.get('current_top_bucket', ''))}</td>"
            f"<td>{_esc(dim.get('notes', ''))}</td></tr>"
        )

    pnl_html_rows = []
    for row in pnl_rows:
        pnl_html_rows.append(
            f"<tr><td>{_esc(row.get('month', ''))}</td>"
            f"<td>{_esc(row.get('category', ''))}</td>"
            f"<td class='num'>{int(row.get('orders', 0)):,}</td>"
            f"<td class='num'>{_esc(_fmt_inr(float(row.get('net_revenue_inr', 0.0))))}</td>"
            f"<td class='num'>{_esc(_fmt_inr(float(row.get('cogs_inr', 0.0))))}</td>"
            f"<td class='num'>{_esc(_fmt_inr(float(row.get('net_contribution_margin_inr', 0.0))))}</td></tr>"
        )

    audit_section = ""
    if audit_stats:
        audit_section = f"""
        <section class="card">
          <h2>4. DuckDB Append-Only Exception Triage Status</h2>
          <div class="kpi-grid">
            <div class="kpi"><span class="label">Tracked Exceptions</span><span class="val">{int(audit_stats.get('total_exceptions', 0)):,}</span></div>
            <div class="kpi"><span class="label">OPEN</span><span class="val">{int(audit_stats.get('open_count', 0)):,}</span></div>
            <div class="kpi"><span class="label">INVESTIGATING</span><span class="val">{int(audit_stats.get('investigating_count', 0)):,}</span></div>
            <div class="kpi"><span class="label">CLEARED</span><span class="val">{int(audit_stats.get('cleared_count', 0)):,}</span></div>
          </div>
          <p class="muted">Immutable audit events recorded: {int(audit_stats.get('total_audit_events', 0)):,} | Open Exposure: {_esc(_fmt_inr(float(audit_stats.get('open_exposure_inr', 0.0))))} | Cleared Exposure: {_esc(_fmt_inr(float(audit_stats.get('cleared_exposure_inr', 0.0))))}</p>
        </section>
        """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Executive Monthly MIS Variance &amp; Reconciliation Memo ({prior_month} vs {current_month})</title>
  <style>
    :root {{
      --bg: #f8fafc;
      --card: #ffffff;
      --ink: #0f172a;
      --muted: #475569;
      --border: #e2e8f0;
      --accent: #1d4ed8;
      --ok: #15803d;
      --warn: #b45309;
      --alert: #b91c1c;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 32px 20px;
      background: var(--bg);
      color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      line-height: 1.5;
    }}
    .container {{ max-width: 1020px; margin: 0 auto; }}
    .header {{
      background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
      color: #ffffff;
      padding: 28px 32px;
      border-radius: 12px;
      margin-bottom: 20px;
    }}
    .header h1 {{ margin: 0 0 6px; font-size: 24px; }}
    .header p {{ margin: 0; color: #cbd5e1; font-size: 14px; }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
      gap: 12px;
      margin-bottom: 20px;
    }}
    .kpi {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
    }}
    .kpi .label {{ font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }}
    .kpi .val {{ font-size: 20px; font-weight: 700; margin-top: 4px; }}
    .kpi .sub {{ font-size: 12px; color: var(--muted); margin-top: 2px; }}
    .card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 20px 24px;
      margin-bottom: 18px;
    }}
    h2 {{ margin: 0 0 12px; font-size: 17px; color: #0f172a; border-bottom: 1px solid var(--border); padding-bottom: 8px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
    th, td {{ padding: 9px 10px; border-bottom: 1px solid var(--border); text-align: left; }}
    th {{ background: #f1f5f9; font-weight: 600; color: #334155; }}
    td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    tr.endpoint td {{ font-weight: 700; background: #f8fafc; }}
    tr.pos td.num {{ color: var(--ok); font-weight: 600; }}
    tr.neg td.num {{ color: var(--alert); font-weight: 600; }}
    .badge {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 700;
    }}
    .badge.ok {{ background: #dcfce7; color: var(--ok); }}
    .badge.warn {{ background: #fef3c7; color: var(--warn); }}
    .badge.alert {{ background: #fee2e2; color: var(--alert); }}
    .muted {{ color: var(--muted); font-size: 13px; }}
    @media print {{
      body {{ background: #ffffff; padding: 0; }}
      .card {{ break-inside: avoid; }}
    }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <h1>Executive Monthly MIS Close &amp; Variance Memo</h1>
      <p>Comparison Window: {prior_month} vs {current_month} &middot; Generated: {_esc(ts)} &middot; Engine: DuckDB 3-Way SQL + Zero-Residual PVM + Pydantic v2</p>
    </div>

    <div class="kpi-grid">
      <div class="kpi">
        <span class="label">Orders Reconciled</span>
        <span class="val">{total_orders:,}</span>
        <span class="sub">{match_rate:.2f}% clean match ({flagged_orders:,} flagged)</span>
      </div>
      <div class="kpi">
        <span class="label">3-Way Principal Exposure</span>
        <span class="val">{_esc(_fmt_inr(exposure))}</span>
        <span class="sub">ERP vs Gateway vs Bank UTR</span>
      </div>
      <div class="kpi">
        <span class="label">MoM Contribution Margin</span>
        <span class="val">{_esc(_fmt_inr(current_margin))}</span>
        <span class="sub">{_esc(_fmt_inr(margin_delta, signed=True))} vs {_esc(_fmt_inr(prior_margin))}</span>
      </div>
      <div class="kpi">
        <span class="label">PVM Tie-Out Residual</span>
        <span class="val">{_esc(_fmt_inr(residual))}</span>
        <span class="sub">Exact additive bridge identity</span>
      </div>
      <div class="kpi">
        <span class="label">Contract Gate &amp; PSI</span>
        <span class="val">{pass_rate:.1f}% Pass</span>
        <span class="sub">{total_lines:,} lines ({quarantined:,} quarantined) &middot; PSI {max_psi:.4f} ({psi_status})</span>
      </div>
    </div>

    <section class="card">
      <h2>1. Exact Price-Volume-Mix (PVM) Margin Waterfall ({prior_month} &rarr; {current_month})</h2>
      <p class="muted">Contribution margin moved by <strong>{_esc(_fmt_inr(margin_delta, signed=True))}</strong> with <strong>{_esc(_fmt_inr(residual))}</strong> unexplained residual. Average order discount rate shifted by <strong>{disc_bps:+.1f} bps</strong> MoM.</p>
      <table>
        <thead><tr><th>Waterfall Component</th><th class="num">Impact (INR)</th></tr></thead>
        <tbody>{"".join(bridge_html_rows)}</tbody>
      </table>
    </section>

    <section class="card">
      <h2>2. 3-Way SQL Reconciliation Exception Summary</h2>
      <table>
        <thead><tr><th>Exception Bucket</th><th class="num">Orders</th><th class="num">Share</th><th class="num">Exposure (INR)</th></tr></thead>
        <tbody>{"".join(exc_html_rows)}</tbody>
      </table>
    </section>

    <section class="card">
      <h2>3. Pydantic v2 Contract Gate &amp; MoM PSI Drift Governance</h2>
      <table>
        <thead><tr><th>Governance Dimension</th><th class="num">PSI</th><th>Status</th><th>Top Bucket Shift</th><th>Control Notes</th></tr></thead>
        <tbody>{"".join(psi_html_rows)}</tbody>
      </table>
    </section>

    {audit_section}

    <section class="card">
      <h2>5. Category Monthly P&amp;L Summary</h2>
      <table>
        <thead><tr><th>Month</th><th>Category</th><th class="num">Orders</th><th class="num">Net Revenue</th><th class="num">COGS</th><th class="num">Net Contribution Margin</th></tr></thead>
        <tbody>{"".join(pnl_html_rows)}</tbody>
      </table>
    </section>
  </div>
</body>
</html>
"""
