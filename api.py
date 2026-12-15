"""FastAPI MIS Governance, 3-Way Line Audit & Exact PVM Attribution Service."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

from mis.config import AMOUNT_TOLERANCE_INR, SETTLEMENT_SLA_DAYS
from mis.pipeline import run_pipeline
from mis.variance import compute_pvm_from_sku_tables

BASE_DIR = Path(__file__).resolve().parent
SNAPSHOT_PATH = BASE_DIR / "assets" / "readout_snapshot.json"

app = FastAPI(
    title="Automated MIS Reconciliation & Margin Governance API",
    version="2.0.0",
    description=(
        "Production MIS audit endpoints for close summary reporting, 3-way line reconciliation, "
        "and zero-residual Price-Volume-Mix (PVM) margin attribution."
    ),
)


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    snapshot_loaded: bool


class CloseSummaryResponse(BaseModel):
    total_orders: int
    reconciled_ok_orders: int
    flagged_orders: int
    reconciliation_match_rate_pct: float
    total_rupee_exposure_inr: float
    prior_margin_inr: float
    current_margin_inr: float
    exact_margin_delta_inr: float
    residual_inr: float
    contract_validation: Dict[str, Any]
    psi_monitor: Dict[str, Any]
    exception_summary: List[Dict[str, Any]]
    monthly_pnl: List[Dict[str, Any]]
    bridge_table: List[Dict[str, Any]]


class LineReconcileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    erp_amount: float = Field(ge=0.0)
    gateway_amount: float = Field(ge=0.0)
    bank_amount: float = Field(ge=0.0)
    tolerance_inr: float = Field(default=AMOUNT_TOLERANCE_INR, ge=0.0)
    settlement_lag_days: int = Field(default=1, ge=0)
    sla_days: int = Field(default=SETTLEMENT_SLA_DAYS, ge=0)


class LineReconcileResponse(BaseModel):
    status: Literal["MATCHED", "TIMING_DIFF", "EXCEPTION"]
    exposure_inr: float
    erp_gateway_diff_inr: float
    gateway_bank_diff_inr: float
    tolerance_inr: float
    reason: str


class SKUPeriodRow(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    sku: str = Field(min_length=1)
    units: float = Field(gt=0.0)
    net_revenue_inr: float = Field(ge=0.0)
    cogs_inr: float = Field(ge=0.0)
    ops_cost_inr: float = Field(default=0.0, ge=0.0)
    refund_cost_inr: float = Field(default=0.0, ge=0.0)
    gateway_fee_inr: float = Field(default=0.0, ge=0.0)


class PVMVarianceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prior: List[SKUPeriodRow] = Field(min_length=1)
    current: List[SKUPeriodRow] = Field(min_length=1)


class PVMVarianceResponse(BaseModel):
    prior_margin_inr: float
    current_margin_inr: float
    exact_delta_inr: float
    volume_effect_inr: float
    mix_effect_inr: float
    price_discount_effect_inr: float
    cogs_effect_inr: float
    fee_refund_effect_inr: float
    explained_delta_inr: float
    residual_inr: float


def _load_or_generate_snapshot() -> Dict[str, Any]:
    if SNAPSHOT_PATH.exists():
        data = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
        if "contract_validation" in data and "psi_monitor" in data:
            return data
    return run_pipeline()


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Service health and snapshot readiness probe."""
    return HealthResponse(
        status="ok",
        service="mis-reconciliation-audit-api",
        version="2.0.0",
        snapshot_loaded=SNAPSHOT_PATH.exists(),
    )


@app.get("/close/summary", response_model=CloseSummaryResponse)
def close_summary() -> CloseSummaryResponse:
    """Return verified monthly close summary, reconciliation exceptions, PVM bridge, and PSI drift."""
    data = _load_or_generate_snapshot()
    return CloseSummaryResponse(**data)


@app.post("/reconcile/line", response_model=LineReconcileResponse)
def reconcile_line(payload: LineReconcileRequest) -> LineReconcileResponse:
    """Audit an arbitrary ERP / Payment Gateway / Bank Settlement triple against tolerance bounds."""
    erp_gw_diff = round(abs(payload.erp_amount - payload.gateway_amount), 2)
    gw_bank_diff = round(abs(payload.gateway_amount - payload.bank_amount), 2)
    tol = payload.tolerance_inr

    if erp_gw_diff <= tol and gw_bank_diff <= tol:
        if payload.settlement_lag_days > payload.sla_days:
            return LineReconcileResponse(
                status="TIMING_DIFF",
                exposure_inr=0.0,
                erp_gateway_diff_inr=erp_gw_diff,
                gateway_bank_diff_inr=gw_bank_diff,
                tolerance_inr=tol,
                reason=f"Settlement SLA breach ({payload.settlement_lag_days}d > T+{payload.sla_days})",
            )
        return LineReconcileResponse(
            status="MATCHED",
            exposure_inr=0.0,
            erp_gateway_diff_inr=erp_gw_diff,
            gateway_bank_diff_inr=gw_bank_diff,
            tolerance_inr=tol,
            reason="All three ledger amounts reconcile within tolerance",
        )

    if erp_gw_diff <= tol and payload.bank_amount == 0.0 and payload.gateway_amount > tol:
        return LineReconcileResponse(
            status="TIMING_DIFF",
            exposure_inr=0.0,
            erp_gateway_diff_inr=erp_gw_diff,
            gateway_bank_diff_inr=gw_bank_diff,
            tolerance_inr=tol,
            reason="Gateway captured; bank settlement credit pending in transit",
        )

    exposure = round(max(erp_gw_diff, gw_bank_diff), 2)
    if payload.gateway_amount == 0.0 and payload.erp_amount > tol:
        reason = "Missing gateway capture for ERP order"
    elif erp_gw_diff > tol and gw_bank_diff > tol:
        reason = "Both ERP-to-Gateway and Gateway-to-Bank variances exceed tolerance"
    elif erp_gw_diff > tol:
        reason = "ERP-to-Gateway variance exceeds tolerance"
    else:
        reason = "Gateway-to-Bank settlement variance exceeds tolerance"

    return LineReconcileResponse(
        status="EXCEPTION",
        exposure_inr=exposure,
        erp_gateway_diff_inr=erp_gw_diff,
        gateway_bank_diff_inr=gw_bank_diff,
        tolerance_inr=tol,
        reason=reason,
    )


@app.post("/variance/pvm", response_model=PVMVarianceResponse)
def variance_pvm(payload: PVMVarianceRequest) -> PVMVarianceResponse:
    """Compute exact zero-residual Price, Volume, Mix, and Cost effects on supplied SKU tables."""
    result = compute_pvm_from_sku_tables(
        [row.model_dump() for row in payload.prior],
        [row.model_dump() for row in payload.current],
    )
    return PVMVarianceResponse(**result)
