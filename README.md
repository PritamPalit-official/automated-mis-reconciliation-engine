<div align="center">

# Automated Monthly MIS Close, 3-Way Reconciliation & Margin-Bridge Engine

[![Python CI](https://github.com/PritamPalit-official/automated-mis-reconciliation-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/PritamPalit-official/automated-mis-reconciliation-engine/actions/workflows/ci.yml)
![DuckDB](https://img.shields.io/badge/SQL-DuckDB%203--Way%20Recon-FFF000?logo=duckdb&logoColor=black)
![Pydantic v2](https://img.shields.io/badge/Contracts-Pydantic%20v2%20%2B%20PSI-0F766E)
![FastAPI](https://img.shields.io/badge/API-FastAPI%20Audit%20Service-009688?logo=fastapi&logoColor=white)
![Excel](https://img.shields.io/badge/Excel-OpenPyXL%20MIS%20Pack-217346?logo=microsoftexcel&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-Executive%20Viewer-FF4B4B?logo=streamlit&logoColor=white)

Production MIS governance platform reconciling **15,600 omnichannel orders (`46,776` 3-way ledger lines)** across **ERP Orders, Payment Gateway Settlements, and Bank Statements** under **Pydantic v2 ledger contracts** and **DuckDB SQL**, decomposing MoM margin variance via an **exact zero-residual Price-Volume-Mix (PVM) Waterfall Bridge**, monitoring **MoM PSI drift**, and exposing real-time audit endpoints via **FastAPI + Docker**.

</div>

---

## 1. What This Engine Automates

Monthly MIS close workflows often stall on three operational bottlenecks:
1. **Unvalidated 3-Way Financial Feeds:** Malformed currencies, negative postings, or missing fields silently corrupt close totals before reconciliation even runs.
2. **Manual 3-Way Reconciliation:** Matching `orders_erp` against `payment_gateway` and `bank_statement` in spreadsheets hides uncollected captures, duplicate payouts, MDR overcharges, and settlement delays.
3. **Executive Margin Variance Explaining:** Reporting *"Margin dropped ₹19.35L MoM"* is incomplete without proving how much came from **Volume**, **Category Mix**, **Discounting/Realized Price**, **COGS Inflation**, or **Gateway/Refund Drag**—and tracking MoM **PSI drift** across discount leakage and exception regimes.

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

## 3. FastAPI MIS Audit & PVM Attribution Service (`api.py`)

| Method & Endpoint | Purpose |
| :--- | :--- |
| `GET /health` | Service readiness & snapshot health probe |
| `GET /close/summary` | Verified close summary, exceptions, PVM bridge, contract gate & PSI report |
| `POST /reconcile/line` | Audits `{erp_amount, gateway_amount, bank_amount, tolerance_inr}` → `MATCHED` / `TIMING_DIFF` / `EXCEPTION` + `exposure_inr` |
| `POST /variance/pvm` | Computes exact zero-residual Price, Volume, Mix, COGS & Fee effects on supplied prior/current SKU tables |

---

## 4. Repository Structure, Quality Gates & Quickstart

```text
automated-mis-reconciliation-engine/
├── api.py                   # FastAPI governance & audit endpoints + Pydantic v2 schemas
├── app.py                   # 5-tab Streamlit Executive MIS Close & PSI Monitor UI
├── Dockerfile               # Slim python:3.11-slim Uvicorn container
├── pyproject.toml           # Ruff, pytest, and coverage (>=85%) configuration
├── .sqlfluff                # DuckDB SQLFluff linter configuration
├── sql/reconcile.sql        # 3-Way SQL joins, 6 exception rules, and category P&L views
├── mis/
│   ├── config.py            # Contracted MDR (2.0%), T+2 SLA, and tolerances
│   ├── contracts.py         # Pydantic v2 ledger contracts, quarantine & MoM PSI drift monitor
│   ├── simulate.py          # ERP + Gateway + Bank ledger generator with 6 planted exception types
│   ├── reconcile.py         # DuckDB reconciliation runner
│   ├── variance.py          # Zero-residual additive Price-Volume-Mix waterfall engine
│   ├── excel_report.py      # 4-sheet formatted OpenPyXL Monthly MIS Pack exporter
│   └── pipeline.py          # End-to-end CLI generating charts, Excel pack & JSON snapshot
├── tests/test_mis.py        # 10 unit & FastAPI integration tests (97.78% mis/ coverage)
└── docs/
    ├── ADR.md               # Zero-residual PVM proof, tolerance bounds & PSI thresholds
    └── DECISIONS.md         # Accounting rules & synthetic feed calibration notes
```

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# 1. Lint Python & DuckDB SQL
ruff check .
sqlfluff lint sql/reconcile.sql

# 2. Run pipeline (generates outputs/Monthly_MIS_Pack.xlsx, charts & JSON snapshot)
python -m mis.pipeline

# 3. Run unit + FastAPI tests with coverage enforcement
pytest -v --cov=mis --cov-report=term-missing

# 4. Launch FastAPI Audit Service or Streamlit Executive UI
uvicorn api:app --reload --port 8000
streamlit run app.py
```
