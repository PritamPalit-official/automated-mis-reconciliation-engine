<div align="center">

# Automated Monthly MIS Close, 3-Way Reconciliation & Margin-Bridge Engine

[![Python CI & Pages](https://github.com/PritamPalit-official/automated-mis-reconciliation-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/PritamPalit-official/automated-mis-reconciliation-engine/actions/workflows/ci.yml)
![DuckDB](https://img.shields.io/badge/SQL-DuckDB%203--Way%20Recon-FFF000?logo=duckdb&logoColor=black)
![Pydantic v2](https://img.shields.io/badge/Contracts-Pydantic%20v2%20%2B%20PSI-0F766E)
![FastAPI](https://img.shields.io/badge/API-FastAPI%20Audit%20Service-009688?logo=fastapi&logoColor=white)
![Excel](https://img.shields.io/badge/Excel-OpenPyXL%20MIS%20Pack-217346?logo=microsoftexcel&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-Close%20Portal-FF4B4B?logo=streamlit&logoColor=white)
![Bandit](https://img.shields.io/badge/Security-Bandit%200%20Issues-16A34A)

Production MIS governance platform reconciling **15,600 omnichannel orders (`46,776` 3-way ledger lines)** across **ERP Orders, Payment Gateway Settlements, and Bank Statements** under **Pydantic v2 ledger contracts** and **DuckDB SQL**, tracking immutable exception triage via an **append-only DuckDB audit trail**, decomposing MoM margin variance via an **exact zero-residual Price-Volume-Mix (PVM) Waterfall Bridge**, monitoring **MoM PSI drift**, and exposing real-time audit & telemetry endpoints via **FastAPI + Docker**.

**[Live Streamlit Close Portal](https://automated-mis-reconciliation-engine-ccfkrmycrukztfwptacki6.streamlit.app/)** · **[Live Tableau Public Dashboard](https://public.tableau.com/app/profile/pritam.palit/viz/automated_mis_close_cockpit/AutomatedMonthlyMISCloseCockpit)** · **[Live Interactive MIS Portal (GitHub Pages)](https://pritampalit-official.github.io/automated-mis-reconciliation-engine/)** · **[Release `v1.0.0` (`Monthly_MIS_Pack.xlsx`)](https://github.com/PritamPalit-official/automated-mis-reconciliation-engine/releases/tag/v1.0.0)**

![Interactive Monthly MIS Close Portal Demo](images/demo.gif)

</div>

---

## 1. What This Engine Automates

Monthly MIS close workflows often stall on four operational bottlenecks:
1. **Unvalidated 3-Way Financial Feeds:** Malformed currencies, negative postings, or missing fields silently corrupt close totals before reconciliation even runs.
2. **Manual 3-Way Reconciliation & Ad-Hoc Triage:** Matching `orders_erp` against `payment_gateway` and `bank_statement` in spreadsheets hides uncollected captures, duplicate payouts, MDR overcharges, and settlement delays—without an immutable audit trail of analyst resolutions.
3. **Executive Margin Variance Explaining:** Reporting *"Margin dropped ₹19.35L MoM"* is incomplete without proving how much came from **Volume**, **Category Mix**, **Discounting/Realized Price**, **COGS Inflation**, or **Gateway/Refund Drag**—and tracking MoM **PSI drift** across discount leakage and exception regimes.
4. **Board-Ready Close Packaging:** Finance teams need one-click exports for both multi-tab Excel packs (`Monthly_MIS_Pack.xlsx`) and formatted **Executive HTML Variance Memos** across baseline or custom-uploaded CSV/XLSX ledger extracts.

---

## 2. Measured Reconciliation, PVM Bridge & Governance Output (`15,600` Orders)

### A. 3-Way SQL Exception Triage (`99.28%` Clean Match | `112` Flagged | `INR 125,875.82` Exposure)

| Exception Type | Orders Flagged | Total Exposure (INR) | Financial Control Action |
| :--- | ---: | ---: | :--- |
| `MISSING_GATEWAY_TXN` | 18 | **70,934.37** | Escalate uncollected ERP invoices to payment ops |
| `DUPLICATE_SETTLEMENT` | 12 | **43,941.45** | Flag duplicate gateway capture before payout recon |
| `UNMATCHED_BANK_SHORTFALL` | 12 | **4,200.00** | Raise dispute for short bank credit (`> ₹1` variance) |
| `MDR_FEE_OVERCHARGE` | 25 | **3,500.00** | Recover overcharged MDR above `2.0%` contracted rate |
| `GST_CALC_MISMATCH` | 15 | **3,300.00** | Correct tax posting discrepancies pre-GST filing |
| `SETTLEMENT_TIMING_LAG` | 30 | `0.00` | Monitor `> T+2` settlement SLA breach treasury drag |

### B. Exact Price-Volume-Mix Margin Waterfall (`2025-10` vs. `2025-11`)

| Bridge Component | Impact (INR) | Share of Story |
| :--- | ---: | :--- |
| **Prior Month Margin (`2025-10`)** | **9,082,471.11** | Opening baseline |
| `+` Volume Growth Effect | `+626,335.78` | `+8%` higher order throughput |
| `+` Category Mix Shift | `+6,131.22` | Modest unit share shift |
| `−` Net Price & Discount Effect | **`-1,492,724.25`** | Promotional discounting compression |
| `−` COGS Inflation Drag | `-752,457.97` | Higher Electronics mix & COGS inflation |
| `−` Refund & Gateway Fee Drag | `-321,909.90` | Increased refund rate (`2.5%` → `3.2%`) |
| **Current Month Margin (`2025-11`)** | **7,147,845.99** | **Exact tie-out (`Residual = INR 0.00`)** |

### C. Pydantic v2 Ledger Contracts & MoM PSI Drift Monitor

- **3-Way Contract Gate (`mis/contracts.py`):** Validated **`46,776` ledger lines** (`15,600` ERP + `15,594` Gateway + `15,582` Bank) at **`100.0%` pass rate (`0` quarantined)**; malformed dates, non-`INR` currencies, and unbacked negative amounts are isolated prior to DuckDB execution.
- **MoM Population Stability Index (`2025-10` vs. `2025-11`):**
  - **Discount-Rate Leakage:** `PSI = 1.4521` (**`DRIFT_ALERT`**) — average discount rate rose from `7.97%` to `11.92%` (`+395.0 bps`).
  - **Exception Categories:** `PSI = 0.1179` (**`MODERATE_SHIFT`**) — exception rate shifted from `1.49%` (`2025-10`) to `0.00%` (`2025-11`).
  - **Payment Channels:** `PSI = 0.0009` (**`STABLE`**) — UPI/Card/NetBanking mix unchanged.

| 3-Way Exception Exposure | MoM Margin Waterfall Bridge |
| :---: | :---: |
| ![Reconciliation Exceptions](images/reconciliation_exceptions.png) | ![Margin Waterfall Bridge](images/margin_waterfall_bridge.png) |

![Pydantic Ledger Contracts and MoM PSI Drift Monitor](images/mis_contract_and_psi_drift.png)

---

## 3. Append-Only DuckDB Exception Audit Trail, Portal & FastAPI Service

### A. FastAPI Governance, Audit Trail & Telemetry (`api.py`)

| Method & Endpoint | Purpose |
| :--- | :--- |
| `GET /health` | Service readiness & snapshot health probe |
| `GET /close/summary` | Verified close summary, exceptions, PVM bridge, contract gate & PSI report |
| `GET /exceptions` | Filterable DuckDB exception triage queue (`status`, `exception_type`, `limit`, `offset`) |
| `PATCH /exceptions/{exception_id}` | Appends immutable `OPEN` → `INVESTIGATING` → `CLEARED` transition with `analyst_owner` & `resolution_reason` |
| `GET /exceptions/{exception_id}/history` | Chronological immutable audit event log for an exception |
| `GET /metrics` | Request counts, route counters, avg latency (ms), audit trail stats & close snapshot telemetry |
| `POST /reconcile/line` | Audits `{erp_amount, gateway_amount, bank_amount, tolerance_inr}` → `MATCHED` / `TIMING_DIFF` / `EXCEPTION` + `exposure_inr` |
| `POST /variance/pvm` | Computes exact zero-residual Price, Volume, Mix, COGS & Fee effects on supplied prior/current SKU tables |

All HTTP requests and exception state transitions emit single-line **structured JSON logs** (`JsonLogFormatter`) with `X-Request-ID` correlation headers.

### B. Interactive Monthly Close Portal (`app.py`)

- **Default & Custom Ledger Modes:** Defaults cleanly to the verified `15,600`-order baseline ledger, or switches to **Custom CSV/XLSX Upload** (`orders_erp`, `payment_gateway`, `bank_statement`) with **dynamic column mapping** (`mis/ingest.py`).
- **Interactive Exception Triage:** Filter exceptions by audit status (`OPEN`, `INVESTIGATING`, `CLEARED`) and exception type, record immutable transitions backed by `mis/audit_trail.py`, and inspect chronological event logs.
- **Direct Browser Downloads:** Export **`Monthly_MIS_Pack.xlsx`** (4 styled OpenPyXL sheets) and a formatted **Executive HTML Variance Memo** (`mis/memo.py`).

### C. Batch Throughput Scale Benchmark (`mis/benchmark.py`)

| Orders | Ledger Lines | Contract Gate (s) | DuckDB 3-Way SQL (s) | Total Pipeline (s) | Throughput (Lines/s) | DuckDB Recon (Orders/s) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `15,600` | `46,776` | `0.5872` | `0.1697` | `0.7824` | `59,788.0` | `91,904.3` |
| `52,000` | `155,976` | `1.9908` | `0.3442` | `2.3852` | `65,393.7` | `151,079.0` |
| `104,000` | `311,976` | `3.9487` | `0.4847` | `4.5106` | `69,164.6` | `214,564.2` |

---

## 4. Repository Structure, Quality Gates & Quickstart

```text
automated-mis-reconciliation-engine/
├── api.py                   # FastAPI governance, audit trail, /metrics & structured JSON logging
├── app.py                   # Interactive Monthly Close Portal (custom CSV/XLSX, triage, Excel & HTML exports)
├── Dockerfile               # Slim python:3.11-slim Uvicorn container with /health check
├── pyproject.toml           # Ruff, pytest, and coverage (>=85%) configuration
├── .sqlfluff                # DuckDB SQLFluff linter configuration
├── .github/workflows/ci.yml # lint-and-test (ruff/sqlfluff/bandit/pytest/benchmark) + container-smoke + deploy-pages
├── site/                    # Interactive GitHub Pages MIS Portal + downloadable sample HTML variance memo
├── sql/reconcile.sql        # 3-Way SQL joins, 6 exception rules, and category P&L views
├── mis/
│   ├── config.py            # Contracted MDR (2.0%), T+2 SLA, and tolerances
│   ├── contracts.py         # Pydantic v2 ledger contracts, quarantine & MoM PSI drift monitor
│   ├── simulate.py          # ERP + Gateway + Bank ledger generator with 6 planted exception types
│   ├── reconcile.py         # DuckDB reconciliation runner
│   ├── audit_trail.py       # Append-only DuckDB exception audit trail (OPEN -> INVESTIGATING -> CLEARED)
│   ├── ingest.py            # Custom CSV/XLSX parser, dynamic column mapper & live close runner
│   ├── memo.py              # Formatted Executive HTML Variance Memo renderer
│   ├── variance.py          # Zero-residual additive Price-Volume-Mix waterfall engine
│   ├── excel_report.py      # 4-sheet formatted OpenPyXL Monthly MIS Pack exporter
│   ├── benchmark.py         # Multi-tier batch throughput scale benchmark CLI
│   └── pipeline.py          # End-to-end CLI generating charts, Excel pack & JSON snapshot
├── scripts/
│   ├── generate_demo_gif.py # Generates verified 5-frame executive walkthrough images/demo.gif
│   └── build_pages.py       # Builds site/index.html & site/sample_variance_memo.html
├── tests/test_mis.py        # 14 unit & FastAPI integration tests (94.73% mis/ coverage)
└── docs/
    ├── ADR.md               # Zero-residual PVM proof, tolerance bounds & PSI thresholds
    └── DECISIONS.md         # Accounting rules & synthetic feed calibration notes
```

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# 1. Lint Python, DuckDB SQL & Security Scan
ruff check .
sqlfluff lint sql/reconcile.sql
bandit -r mis api.py app.py

# 2. Run pipeline & scale benchmark
python -m mis.pipeline
python -m mis.benchmark

# 3. Run unit + FastAPI tests with coverage enforcement
pytest -v --cov=mis --cov-report=term-missing

# 4. Launch FastAPI Audit Service or Interactive Monthly Close Portal
uvicorn api:app --reload --port 8000
streamlit run app.py
```
