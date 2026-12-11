<div align="center">

# Automated Monthly MIS Close, 3-Way Reconciliation & Margin-Bridge Engine

[![Python CI](https://github.com/PritamPalit-official/automated-mis-reconciliation-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/PritamPalit-official/automated-mis-reconciliation-engine/actions/workflows/ci.yml)
![DuckDB](https://img.shields.io/badge/SQL-DuckDB%203--Way%20Recon-FFF000?logo=duckdb&logoColor=black)
![Excel](https://img.shields.io/badge/Excel-OpenPyXL%20MIS%20Pack-217346?logo=microsoftexcel&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-Executive%20Viewer-FF4B4B?logo=streamlit&logoColor=white)

Automated month-end MIS close engine reconciling **15,600 omnichannel transactions** across **ERP Orders, Payment Gateway Settlements, and Bank Statements** in DuckDB SQL, decomposing MoM margin variance via an **exact zero-residual Price-Volume-Mix (PVM) Waterfall Bridge**, and exporting a formatted multi-tab **Excel Executive MIS Pack**.

</div>

---

## 1. What This Engine Automates

Monthly MIS close workflows often stall on two manual bottlenecks:
1. **3-Way Financial & Operations Reconciliation:** Manually matching `orders_erp` against `payment_gateway` and `bank_statement` feeds in Excel hides revenue leakage, duplicate payouts, fee overcharges, and settlement delays.
2. **Executive Margin Variance Explaining:** Reporting *"Margin dropped ₹19.35L MoM"* is incomplete without proving how much came from **Volume**, **Category Mix**, **Discounting/Realized Price**, **COGS Inflation**, or **Gateway/Refund Drag**.

---

## 2. Measured Reconciliation & PVM Bridge Output (`15,600` Orders)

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

| 3-Way Exception Exposure | MoM Margin Waterfall Bridge |
| :---: | :---: |
| ![Reconciliation Exceptions](images/reconciliation_exceptions.png) | ![Margin Waterfall Bridge](images/margin_waterfall_bridge.png) |

---

## 3. Repository Structure & Quickstart

```text
automated-mis-reconciliation-engine/
├── sql/reconcile.sql        # 3-Way SQL joins, 6 exception rules, and category P&L views
├── mis/
│   ├── config.py            # Contracted MDR (2.0%), T+2 SLA, and tolerances
│   ├── simulate.py          # ERP + Gateway + Bank ledger generator with 6 planted exception types
│   ├── reconcile.py         # DuckDB reconciliation runner
│   ├── variance.py          # Zero-residual additive Price-Volume-Mix waterfall engine
│   ├── excel_report.py      # 4-sheet formatted OpenPyXL Monthly MIS Pack exporter
│   └── pipeline.py          # End-to-end CLI script generating charts, Excel pack & JSON snapshot
├── app.py                   # Interactive Streamlit Executive MIS Close dashboard
├── tests/test_mis.py        # Reconciliation recall, PVM exactness (0.0 residual), and Excel tests
└── docs/DECISIONS.md        # Accounting rules & bridge identity documentation
```

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

# 1. Verify reconciliation rules, PVM math & Excel generation
python -m pytest -q

# 2. Generate outputs/Monthly_MIS_Pack.xlsx and charts
python -m mis.pipeline

# 3. Open interactive MIS Executive War Room
streamlit run app.py
```
