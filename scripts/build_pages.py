"""Build static GitHub Pages Interactive MIS Portal (site/index.html & site/sample_variance_memo.html)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from mis.memo import generate_executive_variance_memo_html  # noqa: E402

ASSETS_DIR = BASE_DIR / "assets"
SITE_DIR = BASE_DIR / "site"

RELEASE_XLSX_URL = (
    "https://github.com/PritamPalit-official/automated-mis-reconciliation-engine"
    "/releases/download/v1.0.0/Monthly_MIS_Pack.xlsx"
)
REPO_URL = "https://github.com/PritamPalit-official/automated-mis-reconciliation-engine"


def main() -> None:
    snapshot = json.loads((ASSETS_DIR / "readout_snapshot.json").read_text(encoding="utf-8"))
    bench = json.loads((ASSETS_DIR / "benchmark_results.json").read_text(encoding="utf-8"))

    SITE_DIR.mkdir(parents=True, exist_ok=True)
    memo_html = generate_executive_variance_memo_html(
        snapshot,
        audit_stats={
            "total_exceptions": snapshot["flagged_orders"],
            "open_count": snapshot["flagged_orders"],
            "investigating_count": 0,
            "cleared_count": 0,
            "total_audit_events": snapshot["flagged_orders"],
            "open_exposure_inr": snapshot["total_rupee_exposure_inr"],
            "cleared_exposure_inr": 0.0,
        },
        generated_at="2025-11 Monthly Close Baseline",
    )
    (SITE_DIR / "sample_variance_memo.html").write_text(memo_html, encoding="utf-8")

    embedded_data = json.dumps(
        {
            "snapshot": {
                "total_orders": snapshot["total_orders"],
                "reconciled_ok_orders": snapshot["reconciled_ok_orders"],
                "flagged_orders": snapshot["flagged_orders"],
                "reconciliation_match_rate_pct": snapshot["reconciliation_match_rate_pct"],
                "total_rupee_exposure_inr": snapshot["total_rupee_exposure_inr"],
                "prior_margin_inr": snapshot["prior_margin_inr"],
                "current_margin_inr": snapshot["current_margin_inr"],
                "exact_margin_delta_inr": snapshot["exact_margin_delta_inr"],
                "residual_inr": snapshot["residual_inr"],
                "contract_validation": snapshot["contract_validation"],
                "psi_monitor": snapshot["psi_monitor"],
                "exception_summary": snapshot["exception_summary"],
                "monthly_pnl": snapshot["monthly_pnl"],
                "bridge_table": snapshot["bridge_table"],
                "top_exceptions_preview": snapshot["top_exceptions_preview"],
            },
            "benchmark": bench,
        }
    )

    portal_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Automated MIS Close &amp; 3-Way Reconciliation Portal</title>
  <style>
    :root {{
      --bg: #0b1120;
      --surface: #111827;
      --card: #1e293b;
      --border: #334155;
      --ink: #f8fafc;
      --muted: #94a3b8;
      --blue: #3b82f6;
      --teal: #14b8a6;
      --green: #22c55e;
      --amber: #f59e0b;
      --red: #ef4444;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      line-height: 1.5;
    }}
    a {{ color: #60a5fa; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .wrap {{ max-width: 1220px; margin: 0 auto; padding: 24px 20px 56px; }}
    .hero {{
      background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 65%, #0f766e 100%);
      border: 1px solid #334155;
      border-radius: 16px;
      padding: 28px 32px;
      margin-bottom: 22px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 18px;
    }}
    .hero h1 {{ margin: 0 0 6px; font-size: 26px; letter-spacing: -0.02em; }}
    .hero p {{ margin: 0; color: #cbd5e1; max-width: 720px; font-size: 14.5px; }}
    .actions {{ display: flex; flex-wrap: wrap; gap: 10px; }}
    .btn {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 10px 16px;
      border-radius: 8px;
      font-weight: 600;
      font-size: 13.5px;
      border: 1px solid transparent;
      cursor: pointer;
      transition: transform 0.12s ease, opacity 0.12s ease;
    }}
    .btn:hover {{ transform: translateY(-1px); text-decoration: none; }}
    .btn-primary {{ background: #2563eb; color: #ffffff; }}
    .btn-teal {{ background: #0d9488; color: #ffffff; }}
    .btn-ghost {{ background: rgba(15, 23, 42, 0.65); color: #e2e8f0; border-color: #475569; }}

    .kpis {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 14px;
      margin-bottom: 22px;
    }}
    .kpi {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px 18px;
    }}
    .kpi .lbl {{ font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); }}
    .kpi .val {{ font-size: 24px; font-weight: 700; margin: 4px 0 2px; }}
    .kpi .sub {{ font-size: 12.5px; color: #cbd5e1; }}
    .kpi .sub.ok {{ color: #4ade80; }}
    .kpi .sub.alert {{ color: #f87171; }}
    .kpi .sub.warn {{ color: #fbbf24; }}

    .tabs {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 18px;
    }}
    .tab-btn {{
      background: var(--surface);
      color: var(--muted);
      border: 1px solid var(--border);
      padding: 9px 16px;
      border-radius: 8px;
      font-weight: 600;
      font-size: 13.5px;
      cursor: pointer;
    }}
    .tab-btn.active {{
      background: var(--blue);
      color: #ffffff;
      border-color: var(--blue);
    }}
    .panel {{ display: none; }}
    .panel.active {{ display: block; }}

    .grid-2 {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(460px, 1fr));
      gap: 18px;
      margin-bottom: 18px;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 20px 22px;
      margin-bottom: 18px;
    }}
    .card h2 {{ margin: 0 0 12px; font-size: 17px; color: #f1f5f9; }}
    .muted {{ color: var(--muted); font-size: 13px; margin-top: 0; }}

    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ padding: 9px 10px; border-bottom: 1px solid #1e293b; text-align: left; }}
    th {{ color: #94a3b8; font-weight: 600; background: #0f172a; }}
    td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    tr:hover td {{ background: rgba(30, 41, 59, 0.55); }}

    .badge {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 700;
    }}
    .badge.ok {{ background: rgba(34, 197, 94, 0.18); color: #4ade80; }}
    .badge.warn {{ background: rgba(245, 158, 11, 0.18); color: #fbbf24; }}
    .badge.alert {{ background: rgba(239, 68, 68, 0.18); color: #f87171; }}
    .badge.info {{ background: rgba(59, 130, 246, 0.18); color: #60a5fa; }}

    .filter-bar {{ display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; align-items: center; }}
    select, input {{
      background: #0f172a;
      color: var(--ink);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 7px 10px;
      font-size: 13px;
    }}
    svg text {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
    .bar-row {{ margin-bottom: 10px; }}
    .bar-meta {{ display: flex; justify-content: space-between; font-size: 12.5px; margin-bottom: 4px; }}
    .bar-track {{ height: 10px; background: #0f172a; border-radius: 999px; overflow: hidden; }}
    .bar-fill {{ height: 100%; border-radius: 999px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <div>
        <h1>Automated Monthly MIS Close &amp; 3-Way Reconciliation Portal</h1>
        <p>
          DuckDB 3-Way SQL Reconciliation (<code>orders_erp</code> &times; <code>payment_gateway</code> &times;
          <code>bank_statement</code>), Pydantic v2 Data Contracts, MoM PSI Drift Monitor, and Exact
          Zero-Residual Price-Volume-Mix (PVM) Margin Attribution.
        </p>
      </div>
      <div class="actions">
        <a class="btn btn-teal" href="sample_variance_memo.html" download="Executive_Variance_Memo.html">
          Download Sample HTML Variance Memo
        </a>
        <a class="btn btn-primary" href="{RELEASE_XLSX_URL}">
          Download Monthly_MIS_Pack.xlsx
        </a>
        <a class="btn btn-ghost" href="{REPO_URL}" target="_blank" rel="noopener">
          View GitHub Repo
        </a>
      </div>
    </header>

    <section class="kpis" id="kpi-grid"></section>

    <nav class="tabs" role="tablist">
      <button class="tab-btn active" data-tab="pvm">1. PVM Waterfall Bridge</button>
      <button class="tab-btn" data-tab="recon">2. 3-Way Reconciliation &amp; Triage</button>
      <button class="tab-btn" data-tab="psi">3. Contracts &amp; PSI Drift Alerts</button>
      <button class="tab-btn" data-tab="pnl">4. Category P&amp;L &amp; Scale Benchmark</button>
    </nav>

    <section id="panel-pvm" class="panel active">
      <div class="grid-2">
        <div class="card">
          <h2>MoM Contribution Margin Waterfall Bridge (2025-10 &rarr; 2025-11)</h2>
          <p class="muted">Zero-residual additive PVM identity: every rupee of the -INR 1,934,625.12 MoM margin drop is attributed.</p>
          <div id="pvm-svg-wrap"></div>
        </div>
        <div class="card">
          <h2>Exact Bridge Component Ledger</h2>
          <table id="pvm-table">
            <thead><tr><th>Bridge Component</th><th class="num">Impact (INR)</th><th class="num">Lakhs (INR)</th></tr></thead>
            <tbody></tbody>
          </table>
        </div>
      </div>
    </section>

    <section id="panel-recon" class="panel">
      <div class="grid-2">
        <div class="card">
          <h2>3-Way Exception Exposure Breakdown</h2>
          <div id="exc-bars"></div>
        </div>
        <div class="card">
          <h2>Exception Summary (15,600 Orders)</h2>
          <table id="exc-summary-table">
            <thead><tr><th>Exception Bucket</th><th class="num">Orders</th><th class="num">Share</th><th class="num">Exposure (INR)</th></tr></thead>
            <tbody></tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <h2>Interactive Exception Triage Queue (Top 30 Exposure Items &middot; Simulated Audit Transitions)</h2>
        <div class="filter-bar">
          <label>Exception Type:
            <select id="filter-exc-type"><option value="ALL">All Types</option></select>
          </label>
          <label>Audit Status:
            <select id="filter-audit-status">
              <option value="ALL">All Statuses</option>
              <option value="OPEN">OPEN</option>
              <option value="INVESTIGATING">INVESTIGATING</option>
              <option value="CLEARED">CLEARED</option>
            </select>
          </label>
          <span class="muted" id="triage-count-label"></span>
        </div>
        <table id="triage-table">
          <thead>
            <tr>
              <th>Order ID</th><th>Month</th><th>Exception Type</th><th>Channel</th>
              <th class="num">Exposure (INR)</th><th>Audit Status</th><th>Action</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
    </section>

    <section id="panel-psi" class="panel">
      <div class="grid-2">
        <div class="card">
          <h2>MoM Population Stability Index (PSI) Governance Alerts</h2>
          <p class="muted">Thresholds: &lt; 0.10 STABLE &middot; 0.10-0.25 MODERATE_SHIFT &middot; &ge; 0.25 DRIFT_ALERT</p>
          <div id="psi-dim-bars"></div>
          <table id="psi-dim-table" style="margin-top:14px;">
            <thead><tr><th>Dimension</th><th class="num">PSI</th><th>Tier</th><th>Top Shift</th></tr></thead>
            <tbody></tbody>
          </table>
        </div>
        <div class="card">
          <h2>Discount-Rate Leakage Shift (2025-10 vs 2025-11)</h2>
          <p class="muted">Average discount rate climbed from 7.97% to 11.92% (+395.0 bps), triggering PSI = 1.4521 DRIFT_ALERT.</p>
          <div id="disc-svg-wrap"></div>
          <h2 style="margin-top:18px;">Pydantic v2 3-Way Contract Gate</h2>
          <table id="contract-table">
            <thead><tr><th>Ledger</th><th class="num">Input Rows</th><th class="num">Valid Rows</th><th class="num">Pass Rate</th></tr></thead>
            <tbody></tbody>
          </table>
        </div>
      </div>
    </section>

    <section id="panel-pnl" class="panel">
      <div class="card">
        <h2>Monthly Category P&amp;L Breakdown</h2>
        <table id="pnl-table">
          <thead>
            <tr>
              <th>Month</th><th>Category</th><th class="num">Orders</th><th class="num">Units</th>
              <th class="num">Net Revenue (INR)</th><th class="num">COGS (INR)</th><th class="num">Net Margin (INR)</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
      <div class="card">
        <h2>Batch Throughput Scale Benchmark (Observed)</h2>
        <p class="muted">End-to-end Pydantic v2 validation + DuckDB 3-way SQL reconciliation + PVM bridge &amp; PSI across scale tiers.</p>
        <table id="bench-table">
          <thead>
            <tr>
              <th class="num">Orders</th><th class="num">Ledger Lines</th>
              <th class="num">Contracts (s)</th><th class="num">DuckDB SQL (s)</th>
              <th class="num">Total Pipeline (s)</th><th class="num">Lines / sec</th><th class="num">DuckDB Orders / sec</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
    </section>
  </div>

  <script>
    const PORTAL_DATA = {embedded_data};
    const snap = PORTAL_DATA.snapshot;
    const bench = PORTAL_DATA.benchmark;

    const fmtINR = (v, signed = false) => {{
      const n = Number(v || 0);
      const absStr = Math.abs(n).toLocaleString("en-IN", {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }});
      if (signed) return (n > 0 ? "+INR " : n < 0 ? "-INR " : "INR ") + absStr;
      return (n < 0 ? "-INR " : "INR ") + absStr;
    }};

    // 1. KPI Cards
    const kpiData = [
      {{ lbl: "Orders Audited", val: snap.total_orders.toLocaleString(), sub: `${{snap.reconciliation_match_rate_pct}}% clean match`, cls: "ok" }},
      {{ lbl: "Flagged Exceptions", val: snap.flagged_orders.toLocaleString(), sub: `${{fmtINR(snap.total_rupee_exposure_inr)}} exposure`, cls: "alert" }},
      {{ lbl: "Current Net Margin", val: `INR ${{(snap.current_margin_inr / 1e5).toFixed(2)}}L`, sub: `${{(snap.exact_margin_delta_inr / 1e5).toFixed(2)}}L MoM (${{fmtINR(snap.exact_margin_delta_inr, true)}})`, cls: "warn" }},
      {{ lbl: "PVM Tie-Out Residual", val: fmtINR(snap.residual_inr), sub: "Zero-residual additive identity", cls: "ok" }},
      {{ lbl: "Contract Gate", val: `${{snap.contract_validation.total_valid_rows.toLocaleString()}} Lines`, sub: `${{snap.contract_validation.overall_pass_rate_pct}}% pass (${{snap.contract_validation.total_quarantined_rows}} quarantined)`, cls: "ok" }},
      {{ lbl: "Max MoM PSI", val: snap.psi_monitor.max_psi.toFixed(4), sub: `${{snap.psi_monitor.overall_status}} (Discount Leakage)`, cls: "alert" }}
    ];
    document.getElementById("kpi-grid").innerHTML = kpiData.map(k => `
      <div class="kpi">
        <div class="lbl">${{k.lbl}}</div>
        <div class="val">${{k.val}}</div>
        <div class="sub ${{k.cls}}">${{k.sub}}</div>
      </div>
    `).join("");

    // Tab switching
    document.querySelectorAll(".tab-btn").forEach(btn => {{
      btn.addEventListener("click", () => {{
        document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
        document.querySelectorAll(".panel").forEach(p => p.classList.remove("active"));
        btn.classList.add("active");
        document.getElementById("panel-" + btn.dataset.tab).classList.add("active");
      }});
    }});

    // 2. PVM Waterfall SVG & Table
    (function renderPVM() {{
      const rows = snap.bridge_table;
      const tbody = document.querySelector("#pvm-table tbody");
      tbody.innerHTML = rows.map((r, i) => {{
        const endpoint = i === 0 || i === rows.length - 1;
        const cls = endpoint ? "" : (r.impact_inr >= 0 ? "ok" : "alert");
        return `<tr>
          <td><strong>${{r.component}}</strong></td>
          <td class="num"><span class="${{cls}}">${{fmtINR(r.impact_inr, !endpoint)}}</span></td>
          <td class="num">${{(r.impact_inr / 1e5).toFixed(2)}}L</td>
        </tr>`;
      }}).join("");

      const W = 560, H = 300, padL = 48, padR = 16, padT = 26, padB = 72;
      const plotW = W - padL - padR, plotH = H - padT - padB;
      const vals = rows.map(r => r.impact_inr / 1e5);
      let run = vals[0];
      const bars = [];
      for (let i = 0; i < vals.length; i++) {{
        const v = vals[i];
        if (i === 0 || i === vals.length - 1) {{
          bars.push({{ label: rows[i].component, y0: 0, y1: v, val: v, color: "#3b82f6" }});
        }} else {{
          const y0 = v >= 0 ? run : run + v;
          const y1 = v >= 0 ? run + v : run;
          run += v;
          bars.push({{ label: rows[i].component, y0, y1, val: v, color: v >= 0 ? "#22c55e" : "#ef4444" }});
        }}
      }}
      const maxY = 108;
      const sy = v => padT + plotH * (1 - v / maxY);
      const bw = plotW / bars.length;

      let svg = `<svg viewBox="0 0 ${{W}} ${{H}}" width="100%" height="auto">`;
      [0, 25, 50, 75, 100].forEach(tick => {{
        const y = sy(tick);
        svg += `<line x1="${{padL}}" y1="${{y}}" x2="${{W - padR}}" y2="${{y}}" stroke="#334155" stroke-dasharray="3 3" />`;
        svg += `<text x="${{padL - 8}}" y="${{y + 4}}" fill="#94a3b8" font-size="11" text-anchor="end">${{tick}}L</text>`;
      }});
      bars.forEach((b, i) => {{
        const x = padL + i * bw + 10;
        const w = bw - 20;
        const top = sy(b.y1), bot = sy(b.y0);
        const h = Math.max(bot - top, 3);
        const shortLbl = b.label.replace("Prior Margin (2025-10)", "Prior 25-10")
          .replace("Current Margin (2025-11)", "Curr 25-11")
          .replace("Volume Growth Effect", "Volume")
          .replace("Category Mix Shift", "Mix")
          .replace("Net Price & Discount Effect", "Price/Disc")
          .replace("COGS Inflation Drag", "COGS")
          .replace("Refund & Gateway Fee Drag", "Fee/Ref");
        const valTxt = (i === 0 || i === bars.length - 1) ? `${{b.val.toFixed(1)}}L` : `${{b.val >= 0 ? "+" : ""}}${{b.val.toFixed(2)}}L`;
        svg += `<rect x="${{x}}" y="${{top}}" width="${{w}}" height="${{h}}" rx="4" fill="${{b.color}}" />`;
        svg += `<text x="${{x + w / 2}}" y="${{top - 6}}" fill="#f8fafc" font-size="10.5" font-weight="700" text-anchor="middle">${{valTxt}}</text>`;
        svg += `<text x="${{x + w / 2}}" y="${{H - 42}}" fill="#cbd5e1" font-size="10.5" text-anchor="middle">${{shortLbl}}</text>`;
      }});
      svg += `</svg>`;
      document.getElementById("pvm-svg-wrap").innerHTML = svg;
    }})();

    // 3. Reconciliation & Interactive Triage Simulation
    (function renderRecon() {{
      const bad = snap.exception_summary.filter(r => r.exception_type !== "RECONCILED_OK");
      const maxImp = Math.max(...bad.map(r => r.total_rupee_impact_inr), 1);
      document.getElementById("exc-bars").innerHTML = bad.map(r => {{
        const pct = Math.max((r.total_rupee_impact_inr / maxImp) * 100, 2);
        return `<div class="bar-row">
          <div class="bar-meta"><span>${{r.exception_type}} (${{r.order_count}} orders)</span><strong>${{fmtINR(r.total_rupee_impact_inr)}}</strong></div>
          <div class="bar-track"><div class="bar-fill" style="width:${{pct}}%;background:#ef4444;"></div></div>
        </div>`;
      }}).join("");

      document.querySelector("#exc-summary-table tbody").innerHTML = snap.exception_summary.map(r => `
        <tr>
          <td><span class="badge ${{r.exception_type === "RECONCILED_OK" ? "ok" : "warn"}}">${{r.exception_type}}</span></td>
          <td class="num">${{r.order_count.toLocaleString()}}</td>
          <td class="num">${{r.share_pct.toFixed(3)}}%</td>
          <td class="num">${{fmtINR(r.total_rupee_impact_inr)}}</td>
        </tr>
      `).join("");

      const triageState = snap.top_exceptions_preview.map(r => ({{ ...r, audit_status: "OPEN" }}));
      const typeSel = document.getElementById("filter-exc-type");
      [...new Set(triageState.map(r => r.exception_type))].sort().forEach(t => {{
        const opt = document.createElement("option");
        opt.value = t;
        opt.textContent = t;
        typeSel.appendChild(opt);
      }});

      const renderTriage = () => {{
        const tFilter = typeSel.value;
        const sFilter = document.getElementById("filter-audit-status").value;
        const rows = triageState.filter(r =>
          (tFilter === "ALL" || r.exception_type === tFilter) &&
          (sFilter === "ALL" || r.audit_status === sFilter)
        );
        document.getElementById("triage-count-label").textContent = `Showing ${{rows.length}} of ${{triageState.length}} preview items`;
        document.querySelector("#triage-table tbody").innerHTML = rows.map(r => {{
          const badgeCls = r.audit_status === "CLEARED" ? "ok" : (r.audit_status === "INVESTIGATING" ? "info" : "warn");
          const nextSt = r.audit_status === "OPEN" ? "INVESTIGATING" : (r.audit_status === "INVESTIGATING" ? "CLEARED" : null);
          const btnHtml = nextSt
            ? `<button class="btn btn-ghost" style="padding:4px 10px;font-size:11.5px;" data-oid="${{r.order_id}}">Advance &rarr; ${{nextSt}}</button>`
            : `<span class="muted">Immutable Final</span>`;
          return `<tr>
            <td><code>${{r.order_id}}</code></td>
            <td>${{r.month}}</td>
            <td>${{r.exception_type}}</td>
            <td>${{r.payment_method}}</td>
            <td class="num">${{fmtINR(r.rupee_impact_inr)}}</td>
            <td><span class="badge ${{badgeCls}}">${{r.audit_status}}</span></td>
            <td>${{btnHtml}}</td>
          </tr>`;
        }}).join("");
        document.querySelectorAll("#triage-table button[data-oid]").forEach(b => {{
          b.addEventListener("click", () => {{
            const item = triageState.find(x => x.order_id === b.dataset.oid);
            if (item) {{
              item.audit_status = item.audit_status === "OPEN" ? "INVESTIGATING" : "CLEARED";
              renderTriage();
            }}
          }});
        }});
      }};
      typeSel.addEventListener("change", renderTriage);
      document.getElementById("filter-audit-status").addEventListener("change", renderTriage);
      renderTriage();
    }})();

    // 4. PSI & Contracts
    (function renderPSI() {{
      const dims = snap.psi_monitor.dimensions;
      const maxPsi = Math.max(...dims.map(d => d.psi), 0.3);
      document.getElementById("psi-dim-bars").innerHTML = dims.map(d => {{
        const pct = Math.max((d.psi / maxPsi) * 100, 1.5);
        const col = d.status === "DRIFT_ALERT" ? "#ef4444" : (d.status === "MODERATE_SHIFT" ? "#f59e0b" : "#22c55e");
        return `<div class="bar-row">
          <div class="bar-meta"><span>${{d.dimension}}</span><strong>PSI ${{d.psi.toFixed(4)}} (${{d.status}})</strong></div>
          <div class="bar-track"><div class="bar-fill" style="width:${{pct}}%;background:${{col}};"></div></div>
        </div>`;
      }}).join("");

      document.querySelector("#psi-dim-table tbody").innerHTML = dims.map(d => {{
        const cls = d.status === "DRIFT_ALERT" ? "alert" : (d.status === "MODERATE_SHIFT" ? "warn" : "ok");
        return `<tr>
          <td>${{d.dimension}}</td>
          <td class="num">${{d.psi.toFixed(4)}}</td>
          <td><span class="badge ${{cls}}">${{d.status}}</span></td>
          <td>${{d.prior_top_bucket}} &rarr; ${{d.current_top_bucket}}</td>
        </tr>`;
      }}).join("");

      const disc = snap.psi_monitor.breakdown_rows.filter(r => r.dimension === "Discount-Rate Leakage");
      const W = 520, H = 220, padL = 38, padB = 34, padT = 22, padR = 12;
      const plotW = W - padL - padR, plotH = H - padT - padB;
      const gw = plotW / disc.length;
      let svg = `<svg viewBox="0 0 ${{W}} ${{H}}" width="100%" height="auto">`;
      disc.forEach((d, i) => {{
        const xBase = padL + i * gw + 10;
        const bw = (gw - 26) / 2;
        const hP = (d.prior_share_pct / 70) * plotH;
        const hC = (d.current_share_pct / 70) * plotH;
        svg += `<rect x="${{xBase}}" y="${{padT + plotH - hP}}" width="${{bw}}" height="${{hP}}" rx="3" fill="#64748b" />`;
        svg += `<rect x="${{xBase + bw + 4}}" y="${{padT + plotH - hC}}" width="${{bw}}" height="${{hC}}" rx="3" fill="#3b82f6" />`;
        svg += `<text x="${{xBase + bw}}" y="${{H - 12}}" fill="#cbd5e1" font-size="11" text-anchor="middle">${{d.bucket}}</text>`;
      }});
      svg += `<rect x="330" y="6" width="10" height="10" fill="#64748b"/><text x="345" y="15" fill="#cbd5e1" font-size="11">2025-10</text>`;
      svg += `<rect x="415" y="6" width="10" height="10" fill="#3b82f6"/><text x="430" y="15" fill="#cbd5e1" font-size="11">2025-11</text>`;
      svg += `</svg>`;
      document.getElementById("disc-svg-wrap").innerHTML = svg;

      document.querySelector("#contract-table tbody").innerHTML = snap.contract_validation.ledgers.map(l => `
        <tr>
          <td><code>${{l.ledger}}</code></td>
          <td class="num">${{l.input_rows.toLocaleString()}}</td>
          <td class="num">${{l.valid_rows.toLocaleString()}}</td>
          <td class="num"><span class="badge ok">${{l.pass_rate_pct.toFixed(1)}}%</span></td>
        </tr>
      `).join("");
    }})();

    // 5. Category P&L & Scale Benchmark
    (function renderPnLAndBench() {{
      document.querySelector("#pnl-table tbody").innerHTML = snap.monthly_pnl.map(r => `
        <tr>
          <td>${{r.month}}</td>
          <td>${{r.category}}</td>
          <td class="num">${{r.orders.toLocaleString()}}</td>
          <td class="num">${{r.total_units.toLocaleString()}}</td>
          <td class="num">${{fmtINR(r.net_revenue_inr)}}</td>
          <td class="num">${{fmtINR(r.cogs_inr)}}</td>
          <td class="num"><strong>${{fmtINR(r.net_contribution_margin_inr)}}</strong></td>
        </tr>
      `).join("");

      document.querySelector("#bench-table tbody").innerHTML = bench.tiers.map(t => `
        <tr>
          <td class="num">${{t.orders.toLocaleString()}}</td>
          <td class="num">${{t.ledger_lines.toLocaleString()}}</td>
          <td class="num">${{t.contract_validation_s.toFixed(4)}}</td>
          <td class="num">${{t.duckdb_recon_s.toFixed(4)}}</td>
          <td class="num">${{t.total_pipeline_s.toFixed(4)}}</td>
          <td class="num">${{t.ledger_lines_per_sec.toLocaleString()}}</td>
          <td class="num"><strong>${{t.duckdb_orders_per_sec.toLocaleString()}}</strong></td>
        </tr>
      `).join("");
    }})();
  </script>
</body>
</html>
"""
    (SITE_DIR / "index.html").write_text(portal_html, encoding="utf-8")
    print(f"Built {SITE_DIR / 'index.html'} and {SITE_DIR / 'sample_variance_memo.html'}")


if __name__ == "__main__":
    main()
