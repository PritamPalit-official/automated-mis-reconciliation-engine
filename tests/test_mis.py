"""Unit and integration tests for 3-way reconciliation, contracts, audit trail, ingestion, memo, PVM, and FastAPI."""

import io
import json
import logging
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api import JsonLogFormatter, app
from mis.audit_trail import ExceptionAuditTrail
from mis.benchmark import benchmark_batch_tier, run_scale_benchmark
from mis.contracts import (
    LedgerLineContract,
    classify_psi,
    compute_mis_psi_monitor,
    compute_psi,
    save_contract_and_psi_chart,
    validate_three_way_ledgers,
)
from mis.excel_report import write_formatted_mis_workbook
from mis.ingest import (
    apply_column_mapping,
    read_uploaded_table,
    run_custom_close_pipeline,
    suggest_column_mapping,
)
from mis.memo import generate_executive_variance_memo_html
from mis.pipeline import run_pipeline
from mis.reconcile import run_three_way_reconciliation
from mis.simulate import generate_three_way_ledgers
from mis.variance import compute_margin_bridge

client = TestClient(app)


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


def test_ledger_line_contract_enforces_schema_bounds():
    ok = LedgerLineContract(ledger="ERP", order_id="ORD-101", amount=1250.5, currency="INR", date="2025-11-15")
    assert ok.currency == "INR"
    assert ok.amount == 1250.5

    with pytest.raises(ValidationError):
        LedgerLineContract(ledger="ERP", order_id="ORD-102", amount=-10.0, currency="INR", date="2025-11-15")
    with pytest.raises(ValidationError):
        LedgerLineContract(ledger="GATEWAY", order_id="ORD-103", amount=500.0, currency="USD", date="2025-11-15")
    with pytest.raises(ValidationError):
        LedgerLineContract(ledger="BANK", order_id="", amount=500.0, currency="INR", date="bad-date")


def test_validate_three_way_ledgers_quarantines_malformed_records():
    ledgers = generate_three_way_ledgers(n_per_month=100, seed=42)
    erp_bad = ledgers["orders_erp"].copy()
    erp_bad.loc[0, "billed_total_inr"] = -250.0

    gw_bad = ledgers["payment_gateway"].copy()
    gw_bad["currency"] = "INR"
    gw_bad.loc[1, "currency"] = "USD"

    bank_bad = ledgers["bank_statement"].copy()
    non_refund_oid = str(erp_bad.loc[erp_bad["refund_flag"] == 0, "order_id"].iloc[10])
    bank_idx = bank_bad.index[bank_bad["order_id"] == non_refund_oid][0]
    bank_bad.loc[bank_idx, "credited_amount_inr"] = -99.0

    result = validate_three_way_ledgers(
        {"orders_erp": erp_bad, "payment_gateway": gw_bad, "bank_statement": bank_bad}
    )
    report = result["contract_report"]
    assert report["total_quarantined_rows"] == 3
    assert report["total_valid_rows"] == report["total_input_rows"] - 3
    quarantined_ledgers = {r["ledger"] for r in result["quarantine_records"]}
    assert quarantined_ledgers == {"orders_erp", "payment_gateway", "bank_statement"}


def test_psi_monitor_and_chart_generation(tmp_path: Path):
    assert compute_psi(np.array([0.4, 0.4, 0.2]), np.array([0.4, 0.4, 0.2])) == 0.0
    assert classify_psi(0.05) == "STABLE"
    assert classify_psi(0.15) == "MODERATE_SHIFT"
    assert classify_psi(0.30) == "DRIFT_ALERT"

    ledgers = generate_three_way_ledgers(n_per_month=400, seed=42)
    validation = validate_three_way_ledgers(ledgers)
    res = run_three_way_reconciliation(validation["clean_ledgers"])
    psi = compute_mis_psi_monitor(res["reconciliation"], validation["clean_ledgers"]["orders_erp"])

    dims = {d["dimension"]: d for d in psi["dimensions"]}
    assert dims["Payment Channels"]["status"] == "STABLE"
    assert dims["Discount-Rate Leakage"]["psi"] >= 0.25
    assert dims["Discount-Rate Leakage"]["status"] == "DRIFT_ALERT"

    chart_path = save_contract_and_psi_chart(validation["contract_report"], psi, tmp_path / "psi.png")
    assert chart_path.exists()
    assert chart_path.stat().st_size > 10_000


def test_pipeline_preserves_verified_close_metrics():
    summary = run_pipeline()
    assert summary["total_orders"] == 15600
    assert summary["flagged_orders"] == 112
    assert summary["reconciliation_match_rate_pct"] == 99.28
    assert summary["total_rupee_exposure_inr"] == 125875.82
    assert summary["exact_margin_delta_inr"] == -1934625.12
    assert abs(summary["residual_inr"]) == 0.0
    assert summary["contract_validation"]["overall_pass_rate_pct"] == 100.0
    assert summary["contract_validation"]["total_quarantined_rows"] == 0
    assert summary["psi_monitor"]["overall_status"] == "DRIFT_ALERT"


def test_api_health_and_close_summary():
    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "ok"

    summary_resp = client.get("/close/summary")
    assert summary_resp.status_code == 200
    data = summary_resp.json()
    assert data["total_orders"] == 15600
    assert data["flagged_orders"] == 112
    assert data["residual_inr"] == 0.0
    assert "contract_validation" in data
    assert "psi_monitor" in data


def test_api_reconcile_line_statuses():
    r_match = client.post(
        "/reconcile/line",
        json={"erp_amount": 1000.0, "gateway_amount": 1000.0, "bank_amount": 1000.0, "tolerance_inr": 1.0},
    )
    assert r_match.status_code == 200
    assert r_match.json()["status"] == "MATCHED"
    assert r_match.json()["exposure_inr"] == 0.0

    r_transit = client.post(
        "/reconcile/line",
        json={"erp_amount": 1500.0, "gateway_amount": 1500.0, "bank_amount": 0.0, "tolerance_inr": 1.0},
    )
    assert r_transit.status_code == 200
    assert r_transit.json()["status"] == "TIMING_DIFF"
    assert r_transit.json()["exposure_inr"] == 0.0

    r_lag = client.post(
        "/reconcile/line",
        json={
            "erp_amount": 1500.0,
            "gateway_amount": 1500.0,
            "bank_amount": 1500.0,
            "tolerance_inr": 1.0,
            "settlement_lag_days": 5,
        },
    )
    assert r_lag.status_code == 200
    assert r_lag.json()["status"] == "TIMING_DIFF"

    r_short = client.post(
        "/reconcile/line",
        json={"erp_amount": 1000.0, "gateway_amount": 1000.0, "bank_amount": 650.0, "tolerance_inr": 1.0},
    )
    assert r_short.status_code == 200
    assert r_short.json()["status"] == "EXCEPTION"
    assert r_short.json()["exposure_inr"] == 350.0

    r_invalid = client.post(
        "/reconcile/line",
        json={"erp_amount": -50.0, "gateway_amount": 0.0, "bank_amount": 0.0, "tolerance_inr": 1.0},
    )
    assert r_invalid.status_code == 422


def test_api_variance_pvm_zero_residual():
    payload = {
        "prior": [
            {"sku": "SKU-A", "units": 100, "net_revenue_inr": 100000.0, "cogs_inr": 60000.0, "ops_cost_inr": 5000.0},
            {"sku": "SKU-B", "units": 200, "net_revenue_inr": 120000.0, "cogs_inr": 50000.0, "ops_cost_inr": 6000.0},
        ],
        "current": [
            {"sku": "SKU-A", "units": 150, "net_revenue_inr": 135000.0, "cogs_inr": 93000.0, "ops_cost_inr": 8000.0},
            {"sku": "SKU-B", "units": 180, "net_revenue_inr": 111600.0, "cogs_inr": 46800.0, "ops_cost_inr": 6200.0},
        ],
    }
    resp = client.post("/variance/pvm", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert abs(body["residual_inr"]) <= 0.01
    assert body["exact_delta_inr"] == round(body["current_margin_inr"] - body["prior_margin_inr"], 2)
    assert body["explained_delta_inr"] == body["exact_delta_inr"]


def test_duckdb_append_only_audit_trail_lifecycle(tmp_path: Path):
    db_path = tmp_path / "audit.duckdb"
    trail = ExceptionAuditTrail(db_path=db_path)

    seeded = trail.seed_exceptions(
        [
            {
                "order_id": "ORD-9001",
                "exception_type": "MISSING_GATEWAY_TXN",
                "month": "2025-11",
                "region": "West",
                "category": "Electronics",
                "payment_method": "UPI",
                "rupee_impact_inr": 4500.0,
            },
            {
                "order_id": "ORD-9002",
                "exception_type": "RECONCILED_OK",
                "rupee_impact_inr": 0.0,
            },
        ]
    )
    assert seeded == 1
    assert trail.seed_exceptions([{"order_id": "ORD-9001", "exception_type": "MISSING_GATEWAY_TXN"}]) == 0

    inv = trail.transition_exception(
        "ORD-9001",
        "INVESTIGATING",
        analyst_owner="ananya@finance.in",
        resolution_reason="Requested Razorpay UTR trace",
    )
    assert inv["exception"]["status"] == "INVESTIGATING"
    assert inv["exception"]["prior_status"] == "OPEN"
    assert len(inv["history"]) == 2

    cleared = trail.transition_exception(
        "ORD-9001",
        "CLEARED",
        analyst_owner="ananya@finance.in",
        resolution_reason="Bank settlement UTR confirmed on T+3",
    )
    assert cleared["exception"]["status"] == "CLEARED"
    assert cleared["exception"]["event_count"] == 3
    assert [e["status"] for e in cleared["history"]] == ["OPEN", "INVESTIGATING", "CLEARED"]

    with pytest.raises(ValueError):
        trail.transition_exception("ORD-9001", "INVESTIGATING", "ananya@finance.in", "Reopen attempt")
    with pytest.raises(KeyError):
        trail.transition_exception("ORD-UNKNOWN", "INVESTIGATING", "ananya@finance.in", "Missing")

    stats = trail.get_stats()
    assert stats["total_exceptions"] == 1
    assert stats["cleared_count"] == 1
    assert stats["total_audit_events"] == 3


def test_api_exceptions_audit_trail_metrics_and_structured_logging(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("MIS_AUDIT_DB_PATH", str(tmp_path / "api_audit.duckdb"))

    list_resp = client.get("/exceptions")
    assert list_resp.status_code == 200
    assert "X-Request-ID" in list_resp.headers
    payload = list_resp.json()
    assert payload["summary"]["total_exceptions"] == 112
    assert payload["summary"]["open_count"] == 112
    target_id = payload["items"][0]["exception_id"]

    p1 = client.patch(
        f"/exceptions/{target_id}",
        json={
            "status": "INVESTIGATING",
            "analyst_owner": "ops.lead@company.com",
            "resolution_reason": "Checking gateway settlement batch",
        },
    )
    assert p1.status_code == 200
    assert p1.json()["exception"]["status"] == "INVESTIGATING"
    assert len(p1.json()["history"]) == 2

    p2 = client.patch(
        f"/exceptions/{target_id}",
        json={
            "status": "CLEARED",
            "analyst_owner": "ops.lead@company.com",
            "resolution_reason": "Matched manual UTR credit",
        },
    )
    assert p2.status_code == 200
    assert p2.json()["exception"]["status"] == "CLEARED"
    assert len(p2.json()["history"]) == 3

    bad_transition = client.patch(
        f"/exceptions/{target_id}",
        json={
            "status": "INVESTIGATING",
            "analyst_owner": "ops.lead@company.com",
            "resolution_reason": "Invalid backwards move",
        },
    )
    assert bad_transition.status_code == 409

    missing_patch = client.patch(
        "/exceptions/ORD-DOES-NOT-EXIST",
        json={
            "status": "INVESTIGATING",
            "analyst_owner": "ops.lead@company.com",
            "resolution_reason": "Missing id",
        },
    )
    assert missing_patch.status_code == 404

    hist_resp = client.get(f"/exceptions/{target_id}/history")
    assert hist_resp.status_code == 200
    assert [e["status"] for e in hist_resp.json()] == ["OPEN", "INVESTIGATING", "CLEARED"]

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    m = metrics_resp.json()
    assert m["requests_total"] >= 5
    assert m["audit_trail"]["cleared_count"] == 1
    assert m["close_snapshot"]["total_orders"] == 15600

    formatter = JsonLogFormatter()
    rec = logging.LogRecord("mis.api", logging.INFO, __file__, 1, "http_request", (), None)
    rec.request_id = "req-123"
    rec.method = "GET"
    rec.path = "/metrics"
    rec.status_code = 200
    rec.duration_ms = 1.25
    parsed_log = json.loads(formatter.format(rec))
    assert parsed_log["request_id"] == "req-123"
    assert parsed_log["status_code"] == 200


def test_custom_upload_mapping_excel_and_html_memo():
    ledgers = generate_three_way_ledgers(n_per_month=120, seed=42)

    # Rename columns to simulate custom user ERP/Gateway/Bank CSV & XLSX extracts
    erp_custom = ledgers["orders_erp"].rename(columns={"order_id": "Order_No", "gross_value_inr": "Gross_Sales"})
    gw_custom = ledgers["payment_gateway"].rename(columns={"gateway_txn_id": "PG_Txn_ID"})
    bank_custom = ledgers["bank_statement"].rename(columns={"utr_ref": "UTR"})

    csv_bytes = erp_custom.to_csv(index=False).encode("utf-8")
    xlsx_buf = io.BytesIO()
    with pd.ExcelWriter(xlsx_buf, engine="openpyxl") as writer:
        gw_custom.to_excel(writer, index=False)

    parsed_erp = read_uploaded_table(csv_bytes, "erp.csv")
    parsed_gw = read_uploaded_table(xlsx_buf.getvalue(), "gateway.xlsx")
    parsed_bank = read_uploaded_table(bank_custom.to_csv(index=False).encode("utf-8"), "bank.csv")

    erp_map = suggest_column_mapping(list(parsed_erp.columns), "orders_erp")
    gw_map = suggest_column_mapping(list(parsed_gw.columns), "payment_gateway")
    bank_map = suggest_column_mapping(list(parsed_bank.columns), "bank_statement")

    norm = {
        "orders_erp": apply_column_mapping(parsed_erp, "orders_erp", erp_map),
        "payment_gateway": apply_column_mapping(parsed_gw, "payment_gateway", gw_map),
        "bank_statement": apply_column_mapping(parsed_bank, "bank_statement", bank_map),
    }
    res = run_custom_close_pipeline(norm)
    assert res["summary"]["total_orders"] == len(erp_custom)
    assert abs(res["summary"]["residual_inr"]) <= 0.1
    assert len(res["excel_bytes"]) > 2000

    wb = openpyxl.load_workbook(io.BytesIO(res["excel_bytes"]))
    assert "Executive_Monthly_KPI" in wb.sheetnames

    memo = generate_executive_variance_memo_html(
        res["summary"],
        audit_stats={"total_exceptions": 5, "open_count": 3, "investigating_count": 1, "cleared_count": 1},
    )
    assert "Executive Monthly MIS Close" in memo
    assert "DuckDB Append-Only Exception Triage Status" in memo


def test_scale_benchmark_tier_runs_cleanly(tmp_path: Path):
    tier = benchmark_batch_tier(n_per_month=200, seed=42)
    assert tier["orders"] == 416
    assert tier["ledger_lines"] > 1200
    assert tier["orders_per_sec"] > 0.0
    assert abs(tier["pvm_residual_inr"]) <= 0.1

    out_json = tmp_path / "bench.json"
    report = run_scale_benchmark((200,), seed=42, output_path=out_json)
    assert out_json.exists()
    assert report["peak_orders"] == 416
