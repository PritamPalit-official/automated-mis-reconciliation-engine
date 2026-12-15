"""FastAPI MIS Governance, 3-Way Line Audit, Exception Audit Trail & PVM Attribution Service."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import FastAPI, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from mis.audit_trail import DEFAULT_AUDIT_DB_PATH, ExceptionAuditTrail
from mis.config import AMOUNT_TOLERANCE_INR, SETTLEMENT_SLA_DAYS
from mis.pipeline import run_pipeline
from mis.variance import compute_pvm_from_sku_tables

BASE_DIR = Path(__file__).resolve().parent
SNAPSHOT_PATH = BASE_DIR / "assets" / "readout_snapshot.json"


class JsonLogFormatter(logging.Formatter):
    """Render log records as single-line structured JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ("request_id", "method", "path", "status_code", "duration_ms", "exception_id", "new_status"):
            val = getattr(record, key, None)
            if val is not None:
                payload[key] = val
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def _configure_structured_logger() -> logging.Logger:
    log = logging.getLogger("mis.api")
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False
    return log


logger = _configure_structured_logger()


class TelemetryTracker:
    """Thread-safe request and latency metrics tracker."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started_at = time.monotonic()
        self.requests_total = 0
        self.errors_total = 0
        self.total_latency_ms = 0.0
        self.requests_by_route: Dict[str, int] = {}
        self.status_counts: Dict[str, int] = {}

    def record(self, route: str, status_code: int, duration_ms: float) -> None:
        with self._lock:
            self.requests_total += 1
            if status_code >= 400:
                self.errors_total += 1
            self.total_latency_ms += duration_ms
            self.requests_by_route[route] = self.requests_by_route.get(route, 0) + 1
            code_key = str(status_code)
            self.status_counts[code_key] = self.status_counts.get(code_key, 0) + 1

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            avg_ms = round(self.total_latency_ms / self.requests_total, 3) if self.requests_total else 0.0
            return {
                "uptime_seconds": round(time.monotonic() - self.started_at, 2),
                "requests_total": self.requests_total,
                "errors_total": self.errors_total,
                "avg_latency_ms": avg_ms,
                "requests_by_route": dict(self.requests_by_route),
                "status_counts": dict(self.status_counts),
            }


telemetry = TelemetryTracker()

app = FastAPI(
    title="Automated MIS Reconciliation & Margin Governance API",
    version="2.1.0",
    description=(
        "Production MIS audit endpoints for close summary reporting, 3-way line reconciliation, "
        "append-only DuckDB exception audit trail, telemetry metrics, and zero-residual PVM attribution."
    ),
)

_AUDIT_TRAILS: Dict[str, ExceptionAuditTrail] = {}
_AUDIT_LOCK = threading.Lock()


@app.middleware("http")
async def structured_logging_middleware(request: Request, call_next: Any) -> Response:
    """Emit structured JSON request logs and record /metrics telemetry."""
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    t0 = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        route_path = request.url.path
        telemetry.record(f"{request.method} {route_path}", status_code, duration_ms)
        logger.info(
            "http_request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": route_path,
                "status_code": status_code,
                "duration_ms": duration_ms,
            },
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


class ExceptionAuditRecord(BaseModel):
    exception_id: str
    order_id: str
    exception_type: str
    month: str
    region: str
    category: str
    payment_method: str
    rupee_impact_inr: float
    prior_status: Optional[str] = None
    status: Literal["OPEN", "INVESTIGATING", "CLEARED"]
    analyst_owner: str
    resolution_reason: str
    updated_at: str
    event_count: int


class ExceptionAuditEvent(BaseModel):
    sequence_no: int
    event_id: str
    exception_id: str
    order_id: str
    exception_type: str
    rupee_impact_inr: float
    prior_status: Optional[str] = None
    status: Literal["OPEN", "INVESTIGATING", "CLEARED"]
    analyst_owner: str
    resolution_reason: str
    event_ts: str


class ExceptionListResponse(BaseModel):
    summary: Dict[str, Any]
    items: List[ExceptionAuditRecord]


class ExceptionTransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["INVESTIGATING", "CLEARED"]
    analyst_owner: str = Field(min_length=1, max_length=100)
    resolution_reason: str = Field(min_length=1, max_length=500)


class ExceptionTransitionResponse(BaseModel):
    exception: ExceptionAuditRecord
    history: List[ExceptionAuditEvent]


class MetricsResponse(BaseModel):
    service: str
    version: str
    uptime_seconds: float
    requests_total: int
    errors_total: int
    avg_latency_ms: float
    requests_by_route: Dict[str, int]
    status_counts: Dict[str, int]
    audit_trail: Dict[str, Any]
    close_snapshot: Dict[str, Any]


def _load_or_generate_snapshot() -> Dict[str, Any]:
    if SNAPSHOT_PATH.exists():
        data = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
        if "contract_validation" in data and "psi_monitor" in data and "all_exceptions" in data:
            return data
    return run_pipeline()


def get_audit_trail() -> ExceptionAuditTrail:
    """Return initialized DuckDB audit trail, seeding flagged exceptions idempotently."""
    db_path = os.environ.get("MIS_AUDIT_DB_PATH") or str(
        getattr(app.state, "audit_db_path", DEFAULT_AUDIT_DB_PATH)
    )
    with _AUDIT_LOCK:
        trail = _AUDIT_TRAILS.get(db_path)
        if trail is None:
            trail = ExceptionAuditTrail(db_path=db_path)
            _AUDIT_TRAILS[db_path] = trail
        snapshot = _load_or_generate_snapshot()
        seed_rows = snapshot.get("all_exceptions") or snapshot.get("top_exceptions_preview") or []
        trail.seed_exceptions(seed_rows)
        return trail


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Service health and snapshot readiness probe."""
    return HealthResponse(
        status="ok",
        service="mis-reconciliation-audit-api",
        version="2.1.0",
        snapshot_loaded=SNAPSHOT_PATH.exists(),
    )


@app.get("/close/summary", response_model=CloseSummaryResponse)
def close_summary() -> CloseSummaryResponse:
    """Return verified monthly close summary, reconciliation exceptions, PVM bridge, and PSI drift."""
    data = _load_or_generate_snapshot()
    return CloseSummaryResponse(**data)


@app.get("/exceptions", response_model=ExceptionListResponse)
def list_exceptions(
    status: Optional[Literal["OPEN", "INVESTIGATING", "CLEARED"]] = Query(default=None),
    exception_type: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> ExceptionListResponse:
    """List current exception triage states backed by the append-only DuckDB audit trail."""
    trail = get_audit_trail()
    result = trail.list_exceptions(status=status, exception_type=exception_type, limit=limit, offset=offset)
    return ExceptionListResponse(**result)


@app.get("/exceptions/{exception_id}/history", response_model=List[ExceptionAuditEvent])
def get_exception_history(exception_id: str) -> List[ExceptionAuditEvent]:
    """Return full append-only immutable audit history for an exception."""
    trail = get_audit_trail()
    history = trail.get_exception_history(exception_id)
    if not history:
        raise HTTPException(status_code=404, detail=f"Exception '{exception_id}' not found.")
    return [ExceptionAuditEvent(**item) for item in history]


@app.patch("/exceptions/{exception_id}", response_model=ExceptionTransitionResponse)
def patch_exception_status(
    exception_id: str,
    payload: ExceptionTransitionRequest,
) -> ExceptionTransitionResponse:
    """Append an immutable exception state transition (OPEN -> INVESTIGATING -> CLEARED)."""
    trail = get_audit_trail()
    try:
        updated = trail.transition_exception(
            exception_id=exception_id,
            new_status=payload.status,
            analyst_owner=payload.analyst_owner,
            resolution_reason=payload.resolution_reason,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    logger.info(
        "exception_audit_transition",
        extra={"exception_id": exception_id, "new_status": payload.status},
    )
    return ExceptionTransitionResponse(**updated)


@app.get("/metrics", response_model=MetricsResponse)
def metrics() -> MetricsResponse:
    """Return service telemetry, HTTP route counters, latency, and audit trail metrics."""
    snap = _load_or_generate_snapshot()
    trail = get_audit_trail()
    t_snap = telemetry.snapshot()
    return MetricsResponse(
        service="mis-reconciliation-audit-api",
        version="2.1.0",
        uptime_seconds=t_snap["uptime_seconds"],
        requests_total=t_snap["requests_total"],
        errors_total=t_snap["errors_total"],
        avg_latency_ms=t_snap["avg_latency_ms"],
        requests_by_route=t_snap["requests_by_route"],
        status_counts=t_snap["status_counts"],
        audit_trail=trail.get_stats(),
        close_snapshot={
            "total_orders": snap["total_orders"],
            "flagged_orders": snap["flagged_orders"],
            "total_rupee_exposure_inr": snap["total_rupee_exposure_inr"],
            "residual_inr": snap["residual_inr"],
            "max_psi": snap["psi_monitor"]["max_psi"],
        },
    )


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
