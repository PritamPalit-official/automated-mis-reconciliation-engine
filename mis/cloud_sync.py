"""Bulk st.data_editor Triage Processor & Optional Supabase PostgREST Audit Sync."""

from __future__ import annotations

from typing import Any

import httpx
import pandas as pd

from mis.audit_trail import ALLOWED_AUDIT_TRANSITIONS, ExceptionAuditTrail

SUPABASE_AUDIT_DDL = """CREATE TABLE IF NOT EXISTS mis_audit_events (
  sequence_no BIGINT NOT NULL,
  event_id TEXT PRIMARY KEY,
  exception_id TEXT NOT NULL,
  order_id TEXT NOT NULL,
  exception_type TEXT NOT NULL,
  month TEXT NOT NULL,
  region TEXT NOT NULL,
  category TEXT NOT NULL,
  payment_method TEXT NOT NULL,
  rupee_impact_inr DOUBLE PRECISION NOT NULL,
  prior_status TEXT,
  status TEXT NOT NULL,
  analyst_owner TEXT NOT NULL,
  resolution_reason TEXT NOT NULL,
  event_ts TIMESTAMPTZ NOT NULL
);"""


def safe_read_secret(key: str) -> Any:
    """Safely read Streamlit secrets without crashing when secrets.toml does not exist."""
    try:
        import streamlit as st

        return st.secrets.get(key)
    except Exception:
        return None


def get_supabase_sync_config() -> dict[str, Any]:
    """Check whether Supabase PostgREST credentials exist in Streamlit secrets."""
    url = safe_read_secret("SUPABASE_URL")
    key = safe_read_secret("SUPABASE_KEY")
    table = safe_read_secret("SUPABASE_AUDIT_TABLE") or "mis_audit_events"
    return {
        "enabled": bool(url and key),
        "url": str(url).rstrip("/") if url else "",
        "key": str(key) if key else "",
        "table": str(table),
    }


def push_events_to_supabase(
    events: list[dict[str, Any]],
    supabase_url: str,
    supabase_key: str,
    table_name: str = "mis_audit_events",
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Post immutable audit events to Supabase PostgREST endpoint cleanly."""
    if not events:
        return {"synced": 0, "status": "no_events"}
    if not supabase_url or not supabase_key:
        return {"synced": 0, "status": "not_configured"}

    endpoint = f"{supabase_url.rstrip('/')}/rest/v1/{table_name}"
    headers = {
        "apikey": supabase_key,
        "Authorization": f"Bearer {supabase_key}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    try:
        if client is not None:
            resp = client.post(endpoint, headers=headers, json=events, timeout=10.0)
        else:
            resp = httpx.post(endpoint, headers=headers, json=events, timeout=10.0)
        resp.raise_for_status()
        return {"synced": len(events), "status": "ok"}
    except Exception as exc:
        return {"synced": 0, "status": f"error: {exc}"}


def prepare_bulk_triage_grid(audit_df: pd.DataFrame, max_rows: int = 50) -> pd.DataFrame:
    """Build editable queue slice for st.data_editor bulk status transitions."""
    if audit_df.empty:
        return pd.DataFrame()
    pending = audit_df[audit_df["status"] != "CLEARED"].head(max_rows).copy().reset_index(drop=True)
    if pending.empty:
        return pd.DataFrame()
    pending["New_Status"] = pending["status"]
    pending["Analyst_Owner"] = pending.get("analyst_owner", "finance.ops@company.com")
    pending["Resolution_Notes"] = "Bulk triage sign-off"
    cols = [
        c
        for c in [
            "exception_id",
            "order_id",
            "exception_type",
            "rupee_impact_inr",
            "status",
            "New_Status",
            "Analyst_Owner",
            "Resolution_Notes",
        ]
        if c in pending.columns
    ]
    return pending[cols]


def apply_bulk_triage_updates(
    trail: ExceptionAuditTrail,
    edited_grid: pd.DataFrame,
    sync_cfg: dict[str, Any] | None = None,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Apply valid st.data_editor status updates to append-only DuckDB & optional Supabase."""
    applied: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []

    for _, row in edited_grid.iterrows():
        exc_id = str(row.get("exception_id", ""))
        curr = str(row.get("status", ""))
        nxt = str(row.get("New_Status", ""))
        if not exc_id or nxt == curr:
            continue

        allowed = ALLOWED_AUDIT_TRANSITIONS.get(curr, ())
        if nxt not in allowed:
            skipped.append({"exception_id": exc_id, "reason": f"Invalid transition {curr} -> {nxt}"})
            continue

        owner = str(row.get("Analyst_Owner") or "finance.ops@company.com")
        reason = str(row.get("Resolution_Notes") or "Bulk controller sign-off")
        res = trail.transition_exception(exc_id, nxt, owner, reason)
        hist = res.get("history") or []
        if hist:
            latest_ev = max(hist, key=lambda item: int(item.get("sequence_no", 0)))
            applied.append(latest_ev)

    cloud_res = {"synced": 0, "status": "local_duckdb_only"}
    if applied and sync_cfg and sync_cfg.get("enabled"):
        cloud_res = push_events_to_supabase(
            applied,
            supabase_url=sync_cfg["url"],
            supabase_key=sync_cfg["key"],
            table_name=sync_cfg.get("table", "mis_audit_events"),
            client=http_client,
        )

    return {
        "applied_count": len(applied),
        "skipped": skipped,
        "cloud_sync": cloud_res,
    }
