"""Custom CSV/XLSX ledger ingestion, dynamic column mapping, and live close execution."""

from __future__ import annotations

import io
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import pandas as pd

from mis.contracts import compute_mis_psi_monitor, validate_three_way_ledgers
from mis.excel_report import write_formatted_mis_workbook
from mis.memo import generate_executive_variance_memo_html
from mis.reconcile import run_three_way_reconciliation
from mis.variance import compute_margin_bridge

LEDGER_SCHEMA_SPEC: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "orders_erp": {
        "required": (
            "order_id",
            "order_date",
            "category",
            "payment_method",
            "units",
            "gross_value_inr",
            "discount_inr",
            "net_invoice_inr",
            "gst_amount_inr",
            "billed_total_inr",
            "cogs_inr",
        ),
        "optional": (
            "month",
            "region",
            "gst_rate",
            "refund_flag",
            "refund_amount_inr",
            "currency",
        ),
    },
    "payment_gateway": {
        "required": (
            "gateway_txn_id",
            "order_id",
            "txn_date",
            "settlement_date",
            "gross_captured_inr",
            "mdr_fee_inr",
            "net_gateway_inr",
        ),
        "optional": ("gateway_refund_inr", "currency"),
    },
    "bank_statement": {
        "required": (
            "utr_ref",
            "order_id",
            "bank_credit_date",
            "credited_amount_inr",
        ),
        "optional": ("currency",),
    },
}

_COLUMN_ALIASES: Dict[str, Tuple[str, ...]] = {
    "order_id": ("order_id", "orderid", "order_no", "order_ref"),
    "order_date": ("order_date", "date", "invoice_date", "txn_date"),
    "month": ("month", "period", "billing_month"),
    "region": ("region", "zone", "state"),
    "category": ("category", "product_category", "segment"),
    "payment_method": ("payment_method", "payment_mode", "channel", "method"),
    "units": ("units", "qty", "quantity"),
    "gross_value_inr": ("gross_value_inr", "gross_amount", "gross_value", "gross_sales"),
    "discount_inr": ("discount_inr", "discount", "discount_amount"),
    "net_invoice_inr": ("net_invoice_inr", "net_revenue", "net_invoice", "taxable_value"),
    "gst_rate": ("gst_rate", "tax_rate"),
    "gst_amount_inr": ("gst_amount_inr", "gst_amount", "tax_amount", "gst"),
    "billed_total_inr": ("billed_total_inr", "billed_total", "invoice_total", "total_billed"),
    "cogs_inr": ("cogs_inr", "cogs", "cost_of_goods"),
    "refund_flag": ("refund_flag", "is_refund"),
    "refund_amount_inr": ("refund_amount_inr", "refund_amount", "refund"),
    "gateway_txn_id": ("gateway_txn_id", "txn_id", "pg_txn_id", "payment_id"),
    "txn_date": ("txn_date", "capture_date", "transaction_date"),
    "settlement_date": ("settlement_date", "settle_date", "payout_date"),
    "gross_captured_inr": ("gross_captured_inr", "captured_amount", "gross_captured"),
    "mdr_fee_inr": ("mdr_fee_inr", "mdr_fee", "gateway_fee", "fee_inr"),
    "net_gateway_inr": ("net_gateway_inr", "net_settlement", "net_gateway"),
    "gateway_refund_inr": ("gateway_refund_inr", "gw_refund", "gateway_refund"),
    "utr_ref": ("utr_ref", "utr", "bank_ref", "reference_no"),
    "bank_credit_date": ("bank_credit_date", "credit_date", "value_date"),
    "credited_amount_inr": ("credited_amount_inr", "credited_amount", "credit_amount", "bank_amount"),
    "currency": ("currency", "curr", "ccy"),
}


def read_uploaded_table(file_bytes: bytes, filename: str) -> pd.DataFrame:
    """Parse an uploaded CSV or Excel workbook into a DataFrame."""
    lower = filename.lower()
    buf = io.BytesIO(file_bytes)
    if lower.endswith(".csv"):
        return pd.read_csv(buf)
    if lower.endswith((".xlsx", ".xls")):
        return pd.read_excel(buf)
    raise ValueError(f"Unsupported file format for '{filename}'. Upload .csv or .xlsx.")


def suggest_column_mapping(
    source_columns: Sequence[str],
    ledger_name: str,
) -> Dict[str, Optional[str]]:
    """Auto-suggest canonical -> uploaded column mappings using exact and alias matching."""
    spec = LEDGER_SCHEMA_SPEC[ledger_name]
    all_targets = list(spec["required"]) + list(spec["optional"])
    norm_lookup = {col.strip().lower().replace(" ", "_"): col for col in source_columns}

    suggestions: Dict[str, Optional[str]] = {}
    for target in all_targets:
        matched: Optional[str] = None
        if target in norm_lookup:
            matched = norm_lookup[target]
        else:
            for alias in _COLUMN_ALIASES.get(target, ()):
                if alias in norm_lookup:
                    matched = norm_lookup[alias]
                    break
        suggestions[target] = matched
    return suggestions


def apply_column_mapping(
    df: pd.DataFrame,
    ledger_name: str,
    mapping: Mapping[str, Optional[str]],
) -> pd.DataFrame:
    """Project and normalize a user-uploaded DataFrame into the strict canonical ledger schema."""
    spec = LEDGER_SCHEMA_SPEC[ledger_name]
    missing = [col for col in spec["required"] if not mapping.get(col) or mapping[col] not in df.columns]
    if missing:
        raise ValueError(f"{ledger_name} is missing mapped columns for: {', '.join(missing)}")

    out = pd.DataFrame(index=df.index)
    for target in list(spec["required"]) + list(spec["optional"]):
        src = mapping.get(target)
        if src and src in df.columns:
            out[target] = df[src]

    if "currency" not in out.columns:
        out["currency"] = "INR"
    else:
        out["currency"] = out["currency"].fillna("INR").astype(str).str.strip().str.upper()

    if ledger_name == "orders_erp":
        out["order_date"] = pd.to_datetime(out["order_date"]).dt.strftime("%Y-%m-%d")
        if "month" not in out.columns or out["month"].isna().any():
            out["month"] = pd.to_datetime(out["order_date"]).dt.strftime("%Y-%m")
        else:
            out["month"] = out["month"].astype(str).str.strip()
        if "region" not in out.columns:
            out["region"] = "National"
        out["units"] = pd.to_numeric(out["units"], errors="coerce").fillna(1).astype(int)
        for num_col in (
            "gross_value_inr",
            "discount_inr",
            "net_invoice_inr",
            "gst_amount_inr",
            "billed_total_inr",
            "cogs_inr",
        ):
            out[num_col] = pd.to_numeric(out[num_col], errors="coerce").fillna(0.0).astype(float)

        if "gst_rate" not in out.columns:
            out["gst_rate"] = out.apply(
                lambda r: round(r["gst_amount_inr"] / r["net_invoice_inr"], 2)
                if r["net_invoice_inr"] > 0
                else 0.18,
                axis=1,
            )
        else:
            out["gst_rate"] = pd.to_numeric(out["gst_rate"], errors="coerce").fillna(0.18).astype(float)

        if "refund_amount_inr" not in out.columns:
            out["refund_amount_inr"] = 0.0
        else:
            out["refund_amount_inr"] = (
                pd.to_numeric(out["refund_amount_inr"], errors="coerce").fillna(0.0).astype(float)
            )
        if "refund_flag" not in out.columns:
            out["refund_flag"] = (out["refund_amount_inr"] > 0.0).astype(int)
        else:
            out["refund_flag"] = pd.to_numeric(out["refund_flag"], errors="coerce").fillna(0).astype(int)

        out["order_id"] = out["order_id"].astype(str).str.strip()
        out["region"] = out["region"].astype(str).str.strip()
        out["category"] = out["category"].astype(str).str.strip()
        out["payment_method"] = out["payment_method"].astype(str).str.strip()

    elif ledger_name == "payment_gateway":
        out["gateway_txn_id"] = out["gateway_txn_id"].astype(str).str.strip()
        out["order_id"] = out["order_id"].astype(str).str.strip()
        out["txn_date"] = pd.to_datetime(out["txn_date"]).dt.strftime("%Y-%m-%d")
        out["settlement_date"] = pd.to_datetime(out["settlement_date"]).dt.strftime("%Y-%m-%d")
        for num_col in ("gross_captured_inr", "mdr_fee_inr", "net_gateway_inr"):
            out[num_col] = pd.to_numeric(out[num_col], errors="coerce").fillna(0.0).astype(float)
        if "gateway_refund_inr" not in out.columns:
            out["gateway_refund_inr"] = 0.0
        else:
            out["gateway_refund_inr"] = (
                pd.to_numeric(out["gateway_refund_inr"], errors="coerce").fillna(0.0).astype(float)
            )

    elif ledger_name == "bank_statement":
        out["utr_ref"] = out["utr_ref"].astype(str).str.strip()
        out["order_id"] = out["order_id"].astype(str).str.strip()
        out["bank_credit_date"] = pd.to_datetime(out["bank_credit_date"]).dt.strftime("%Y-%m-%d")
        out["credited_amount_inr"] = (
            pd.to_numeric(out["credited_amount_inr"], errors="coerce").fillna(0.0).astype(float)
        )

    return out.reset_index(drop=True)


def build_excel_bytes(
    monthly_pnl: pd.DataFrame,
    bridge_df: pd.DataFrame,
    exception_summary: pd.DataFrame,
    reconciliation_df: pd.DataFrame,
) -> bytes:
    """Render Monthly_MIS_Pack.xlsx into memory bytes for direct browser download."""
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / "Monthly_MIS_Pack.xlsx"
        write_formatted_mis_workbook(
            out_path,
            monthly_pnl,
            bridge_df,
            exception_summary,
            reconciliation_df,
        )
        return out_path.read_bytes()


def run_custom_close_pipeline(raw_ledgers: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """Execute contracts, DuckDB reconciliation, PVM bridge, PSI, Excel bytes, and HTML memo."""
    validation = validate_three_way_ledgers(raw_ledgers)
    ledgers = validation["clean_ledgers"]
    if ledgers["orders_erp"].empty:
        raise ValueError("No valid orders_erp rows survived Pydantic contract validation.")

    res = run_three_way_reconciliation(ledgers)
    months = sorted(ledgers["orders_erp"]["month"].astype(str).unique())
    if len(months) >= 2:
        prior_m, curr_m = months[-2], months[-1]
        bridge = compute_margin_bridge(res["monthly_pnl"], prior_month=prior_m, current_month=curr_m)
        psi_monitor = compute_mis_psi_monitor(
            res["reconciliation"],
            ledgers["orders_erp"],
            prior_month=prior_m,
            current_month=curr_m,
        )
    else:
        only_m = months[0]
        total_margin = round(float(res["monthly_pnl"]["net_contribution_margin_inr"].sum()), 2)
        bridge = {
            "prior_margin_inr": total_margin,
            "current_margin_inr": total_margin,
            "exact_delta_inr": 0.0,
            "explained_delta_inr": 0.0,
            "residual_inr": 0.0,
            "bridge_table": pd.DataFrame(
                [
                    {"component": f"Prior Margin ({only_m})", "impact_inr": total_margin},
                    {"component": f"Current Margin ({only_m})", "impact_inr": total_margin},
                ]
            ),
        }
        psi_monitor = compute_mis_psi_monitor(
            res["reconciliation"],
            ledgers["orders_erp"],
            prior_month=only_m,
            current_month=only_m,
        )

    exc_only = res["exception_summary"][res["exception_summary"]["exception_type"] != "RECONCILED_OK"]
    total_orders = int(len(res["reconciliation"]))
    flagged_orders = int(exc_only["order_count"].sum())
    flagged_df = (
        res["reconciliation"][res["reconciliation"]["exception_type"] != "RECONCILED_OK"]
        .sort_values("rupee_impact_inr", ascending=False)
        .assign(
            order_date=lambda d: d["order_date"].fillna("").astype(str),
            bank_credit_date=lambda d: d["bank_credit_date"].fillna("").astype(str),
        )
    )
    all_exceptions: List[Dict[str, Any]] = flagged_df.to_dict(orient="records")

    summary: Dict[str, Any] = {
        "total_orders": total_orders,
        "reconciled_ok_orders": total_orders - flagged_orders,
        "flagged_orders": flagged_orders,
        "reconciliation_match_rate_pct": round(100.0 * (total_orders - flagged_orders) / total_orders, 2),
        "total_rupee_exposure_inr": round(float(exc_only["total_rupee_impact_inr"].sum()), 2),
        "prior_margin_inr": bridge["prior_margin_inr"],
        "current_margin_inr": bridge["current_margin_inr"],
        "exact_margin_delta_inr": bridge["exact_delta_inr"],
        "residual_inr": bridge["residual_inr"],
        "contract_validation": validation["contract_report"],
        "psi_monitor": psi_monitor,
        "exception_summary": res["exception_summary"].to_dict(orient="records"),
        "monthly_pnl": res["monthly_pnl"].to_dict(orient="records"),
        "bridge_table": bridge["bridge_table"].to_dict(orient="records"),
        "top_exceptions_preview": all_exceptions[:30],
        "all_exceptions": all_exceptions,
    }

    excel_bytes = build_excel_bytes(
        res["monthly_pnl"],
        bridge["bridge_table"],
        res["exception_summary"],
        res["reconciliation"],
    )
    html_memo = generate_executive_variance_memo_html(summary)

    return {
        "summary": summary,
        "excel_bytes": excel_bytes,
        "html_memo": html_memo,
    }
