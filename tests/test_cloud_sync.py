"""Tests for bulk st.data_editor triage updates and Supabase PostgREST sync."""

from __future__ import annotations

from pathlib import Path

import httpx
import pandas as pd

from mis.audit_trail import ExceptionAuditTrail
from mis.cloud_sync import (
    SUPABASE_AUDIT_DDL,
    apply_bulk_triage_updates,
    prepare_bulk_triage_grid,
    push_events_to_supabase,
)


def _seed_trail(tmp_path: Path) -> ExceptionAuditTrail:
    trail = ExceptionAuditTrail(db_path=tmp_path / "test_audit.duckdb")
    trail.seed_exceptions(
        [
            {
                "exception_id": "ORD-1001",
                "order_id": "ORD-1001",
                "exception_type": "BANK_SHORTFALL",
                "month": "2025-11",
                "region": "West",
                "category": "Electronics",
                "payment_method": "UPI",
                "rupee_impact_inr": 1250.0,
            },
            {
                "exception_id": "ORD-1002",
                "order_id": "ORD-1002",
                "exception_type": "GATEWAY_MISSING",
                "month": "2025-11",
                "region": "North",
                "category": "Apparel",
                "payment_method": "Card",
                "rupee_impact_inr": 840.0,
            },
        ]
    )
    return trail


def test_bulk_triage_grid_and_supabase_mock(tmp_path: Path) -> None:
    trail = _seed_trail(tmp_path)
    df = pd.DataFrame(trail.list_exceptions(limit=50)["items"])
    grid = prepare_bulk_triage_grid(df, max_rows=10)
    assert len(grid) == 2

    grid.loc[0, "New_Status"] = "CLEARED"
    grid.loc[1, "New_Status"] = "INVESTIGATING"

    captured: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(str(request.url))
        return httpx.Response(201)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    res = apply_bulk_triage_updates(
        trail=trail,
        edited_grid=grid,
        sync_cfg={"enabled": True, "url": "https://demo.supabase.co", "key": "anon", "table": "mis_audit_events"},
        http_client=mock_client,
    )
    assert res["applied_count"] == 2
    assert res["cloud_sync"]["status"] == "ok"
    assert len(captured) == 1
    assert "CREATE TABLE IF NOT EXISTS mis_audit_events" in SUPABASE_AUDIT_DDL


def test_push_events_without_config() -> None:
    out = push_events_to_supabase([{"event_id": "1"}], "", "")
    assert out["status"] == "not_configured"
