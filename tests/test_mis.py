"""Unit tests for 3-way SQL reconciliation, PVM bridge exactness, and formatted Excel pack."""

from pathlib import Path
import openpyxl

from mis.excel_report import write_formatted_mis_workbook
from mis.reconcile import run_three_way_reconciliation
from mis.simulate import generate_three_way_ledgers
from mis.variance import compute_margin_bridge


def test_three_way_reconciliation_catches_all_six_exception_types():
    ledgers = generate_three_way_ledgers(n_per_month=600, seed=42)
    res = run_three_way_reconciliation(ledgers)
    exc = res["exception_summary"]
    found_types = set(exc["exception_type"])

    expected = {
        "RECONCILED_OK",
        "MISSING_GATEWAY_TXN",
        "DUPLICATE_SETTLEMENT",
        "MDR_FEE_OVERCHARGE",
        "UNMATCHED_BANK_SHORTFALL",
        "SETTLEMENT_TIMING_LAG",
        "GST_CALC_MISMATCH",
    }
    assert expected.issubset(found_types)

    counts = dict(zip(exc["exception_type"], exc["order_count"]))
    assert counts["MISSING_GATEWAY_TXN"] == 18
    assert counts["DUPLICATE_SETTLEMENT"] == 12
    assert counts["GST_CALC_MISMATCH"] == 15


def test_margin_waterfall_bridge_ties_out_with_zero_residual():
    ledgers = generate_three_way_ledgers(n_per_month=800, seed=7)
    res = run_three_way_reconciliation(ledgers)
    bridge = compute_margin_bridge(res["monthly_pnl"])
    assert abs(bridge["residual_inr"]) <= 0.1


def test_formatted_mis_workbook_writes_four_styled_sheets(tmp_path: Path):
    ledgers = generate_three_way_ledgers(n_per_month=500, seed=42)
    res = run_three_way_reconciliation(ledgers)
    bridge = compute_margin_bridge(res["monthly_pnl"])
    out_xlsx = tmp_path / "Monthly_MIS_Pack.xlsx"

    write_formatted_mis_workbook(
        out_xlsx,
        res["monthly_pnl"],
        bridge["bridge_table"],
        res["exception_summary"],
        res["reconciliation"],
    )
    assert out_xlsx.exists()
    wb = openpyxl.load_workbook(out_xlsx)
    assert wb.sheetnames == [
        "Executive_Monthly_KPI",
        "Margin_Waterfall_Bridge",
        "Exception_Summary",
        "Exception_Triage_Queue",
    ]
