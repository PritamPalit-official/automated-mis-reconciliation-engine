"""Append-only DuckDB Exception Audit Trail for immutable triage state transitions."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

import duckdb

VALID_AUDIT_STATUSES: Tuple[str, ...] = ("OPEN", "INVESTIGATING", "CLEARED")

ALLOWED_AUDIT_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    "OPEN": ("INVESTIGATING", "CLEARED"),
    "INVESTIGATING": ("CLEARED",),
    "CLEARED": (),
}

DEFAULT_AUDIT_DB_PATH = Path(__file__).resolve().parent.parent / "assets" / "audit_trail.duckdb"

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS exception_audit_events (
    sequence_no BIGINT NOT NULL,
    event_id VARCHAR NOT NULL,
    exception_id VARCHAR NOT NULL,
    order_id VARCHAR NOT NULL,
    exception_type VARCHAR NOT NULL,
    month VARCHAR NOT NULL,
    region VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    payment_method VARCHAR NOT NULL,
    rupee_impact_inr DOUBLE NOT NULL,
    prior_status VARCHAR,
    status VARCHAR NOT NULL,
    analyst_owner VARCHAR NOT NULL,
    resolution_reason VARCHAR NOT NULL,
    event_ts VARCHAR NOT NULL
);
"""

_GET_EXCEPTION_SQL = """
WITH ranked AS (
    SELECT
        sequence_no, event_id, exception_id, order_id, exception_type,
        month, region, category, payment_method, rupee_impact_inr,
        prior_status, status, analyst_owner, resolution_reason, event_ts,
        ROW_NUMBER() OVER (PARTITION BY exception_id ORDER BY sequence_no DESC) AS rn,
        COUNT(*) OVER (PARTITION BY exception_id) AS event_count
    FROM exception_audit_events
)
SELECT
    exception_id, order_id, exception_type, month, region, category,
    payment_method, rupee_impact_inr, prior_status, status,
    analyst_owner, resolution_reason, event_ts AS updated_at, event_count
FROM ranked
WHERE rn = 1 AND exception_id = ?
"""

_GET_STATS_SQL = """
WITH ranked AS (
    SELECT
        exception_id, rupee_impact_inr, status,
        ROW_NUMBER() OVER (PARTITION BY exception_id ORDER BY sequence_no DESC) AS rn
    FROM exception_audit_events
)
SELECT status, COUNT(*) AS cnt, ROUND(SUM(rupee_impact_inr), 2) AS exposure
FROM ranked
WHERE rn = 1
GROUP BY status
"""

_LIST_EXCEPTIONS_SQL = """
WITH ranked AS (
    SELECT
        sequence_no, event_id, exception_id, order_id, exception_type,
        month, region, category, payment_method, rupee_impact_inr,
        prior_status, status, analyst_owner, resolution_reason, event_ts,
        ROW_NUMBER() OVER (PARTITION BY exception_id ORDER BY sequence_no DESC) AS rn,
        COUNT(*) OVER (PARTITION BY exception_id) AS event_count
    FROM exception_audit_events
)
SELECT
    exception_id, order_id, exception_type, month, region, category,
    payment_method, rupee_impact_inr, prior_status, status,
    analyst_owner, resolution_reason, event_ts AS updated_at, event_count
FROM ranked
WHERE rn = 1
  AND (? IS NULL OR status = ?)
  AND (? IS NULL OR exception_type = ?)
ORDER BY rupee_impact_inr DESC, exception_id ASC
LIMIT ? OFFSET ?
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ExceptionAuditTrail:
    """Append-only event-sourced exception triage ledger backed by DuckDB."""

    def __init__(self, db_path: Path | str = DEFAULT_AUDIT_DB_PATH) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._mem_con: Optional[duckdb.DuckDBPyConnection] = None
        if self.db_path == ":memory:":
            self._mem_con = duckdb.connect(":memory:")
        self._ensure_schema()

    def _connect(self) -> Tuple[duckdb.DuckDBPyConnection, bool]:
        if self._mem_con is not None:
            return self._mem_con, False
        return duckdb.connect(self.db_path), True

    def _ensure_schema(self) -> None:
        with self._lock:
            con, should_close = self._connect()
            try:
                con.execute(_SCHEMA_SQL)
            finally:
                if should_close:
                    con.close()

    def _next_sequence_no(self, con: duckdb.DuckDBPyConnection) -> int:
        row = con.execute("SELECT COALESCE(MAX(sequence_no), 0) FROM exception_audit_events").fetchone()
        return int(row[0]) + 1 if row else 1

    def seed_exceptions(
        self,
        exceptions: Iterable[Mapping[str, Any]],
        analyst_owner: str = "system_pipeline",
        resolution_reason: str = "Initial 3-way SQL reconciliation flag",
    ) -> int:
        """Idempotently seed initial OPEN events for any unrecorded flagged exceptions."""
        owner = analyst_owner.strip() or "system_pipeline"
        reason = resolution_reason.strip() or "Initial 3-way SQL reconciliation flag"
        now_iso = _utc_now_iso()

        with self._lock:
            con, should_close = self._connect()
            try:
                existing = {
                    r[0]
                    for r in con.execute("SELECT DISTINCT exception_id FROM exception_audit_events").fetchall()
                }
                seq = self._next_sequence_no(con)
                rows_to_insert: List[Tuple[Any, ...]] = []

                for rec in exceptions:
                    exc_type = str(rec.get("exception_type", "")).strip()
                    if not exc_type or exc_type == "RECONCILED_OK":
                        continue
                    order_id = str(rec.get("order_id", "")).strip()
                    exc_id = str(rec.get("exception_id") or order_id).strip()
                    if not exc_id or exc_id in existing:
                        continue
                    existing.add(exc_id)
                    rows_to_insert.append(
                        (
                            seq,
                            str(uuid.uuid4()),
                            exc_id,
                            order_id or exc_id,
                            exc_type,
                            str(rec.get("month", "")),
                            str(rec.get("region", "")),
                            str(rec.get("category", "")),
                            str(rec.get("payment_method", "")),
                            round(float(rec.get("rupee_impact_inr", 0.0)), 2),
                            None,
                            "OPEN",
                            owner,
                            reason,
                            now_iso,
                        )
                    )
                    seq += 1

                if rows_to_insert:
                    con.executemany(
                        """
                        INSERT INTO exception_audit_events (
                            sequence_no, event_id, exception_id, order_id, exception_type,
                            month, region, category, payment_method, rupee_impact_inr,
                            prior_status, status, analyst_owner, resolution_reason, event_ts
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        rows_to_insert,
                    )
                return len(rows_to_insert)
            finally:
                if should_close:
                    con.close()

    def transition_exception(
        self,
        exception_id: str,
        new_status: str,
        analyst_owner: str,
        resolution_reason: str,
    ) -> Dict[str, Any]:
        """Append an immutable state transition event (OPEN -> INVESTIGATING -> CLEARED)."""
        exc_id = exception_id.strip()
        target_status = new_status.strip().upper()
        owner = analyst_owner.strip()
        reason = resolution_reason.strip()

        if target_status not in VALID_AUDIT_STATUSES:
            raise ValueError(f"Unsupported status '{new_status}'. Expected one of {VALID_AUDIT_STATUSES}.")
        if not owner:
            raise ValueError("analyst_owner must be non-empty.")
        if not reason:
            raise ValueError("resolution_reason must be non-empty.")

        with self._lock:
            con, should_close = self._connect()
            try:
                latest = con.execute(
                    """
                    SELECT
                        order_id, exception_type, month, region, category, payment_method,
                        rupee_impact_inr, status
                    FROM exception_audit_events
                    WHERE exception_id = ?
                    ORDER BY sequence_no DESC
                    LIMIT 1
                    """,
                    [exc_id],
                ).fetchone()

                if latest is None:
                    raise KeyError(f"Exception '{exc_id}' not found in audit trail.")

                (
                    order_id,
                    exc_type,
                    month,
                    region,
                    category,
                    payment_method,
                    rupee_impact_inr,
                    current_status,
                ) = latest

                if target_status == current_status:
                    raise ValueError(f"Exception '{exc_id}' is already in status '{current_status}'.")
                if target_status not in ALLOWED_AUDIT_TRANSITIONS.get(current_status, ()):
                    raise ValueError(
                        f"Invalid transition for '{exc_id}': '{current_status}' -> '{target_status}'."
                    )

                seq = self._next_sequence_no(con)
                event_id = str(uuid.uuid4())
                event_ts = _utc_now_iso()

                con.execute(
                    """
                    INSERT INTO exception_audit_events (
                        sequence_no, event_id, exception_id, order_id, exception_type,
                        month, region, category, payment_method, rupee_impact_inr,
                        prior_status, status, analyst_owner, resolution_reason, event_ts
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        seq,
                        event_id,
                        exc_id,
                        order_id,
                        exc_type,
                        month,
                        region,
                        category,
                        payment_method,
                        float(rupee_impact_inr),
                        current_status,
                        target_status,
                        owner,
                        reason,
                        event_ts,
                    ],
                )
            finally:
                if should_close:
                    con.close()

        current = self.get_exception(exc_id)
        history = self.get_exception_history(exc_id)
        return {"exception": current, "history": history}

    def get_exception(self, exception_id: str) -> Optional[Dict[str, Any]]:
        """Fetch latest materialized audit state for a single exception_id."""
        with self._lock:
            con, should_close = self._connect()
            try:
                cur = con.execute(_GET_EXCEPTION_SQL, [exception_id.strip()])
                row = cur.fetchone()
                if row is None:
                    return None
                cols = [desc[0] for desc in cur.description]
                return dict(zip(cols, row))
            finally:
                if should_close:
                    con.close()

    def get_exception_history(self, exception_id: str) -> List[Dict[str, Any]]:
        """Return full append-only chronological event log for an exception_id."""
        with self._lock:
            con, should_close = self._connect()
            try:
                cur = con.execute(
                    """
                    SELECT
                        sequence_no, event_id, exception_id, order_id, exception_type,
                        rupee_impact_inr, prior_status, status, analyst_owner,
                        resolution_reason, event_ts
                    FROM exception_audit_events
                    WHERE exception_id = ?
                    ORDER BY sequence_no ASC
                    """,
                    [exception_id.strip()],
                )
                rows = cur.fetchall()
                cols = [desc[0] for desc in cur.description]
                return [dict(zip(cols, r)) for r in rows]
            finally:
                if should_close:
                    con.close()

    def get_stats(self) -> Dict[str, Any]:
        """Return aggregate status counts, exposure breakdown, and total append-only events."""
        with self._lock:
            con, should_close = self._connect()
            try:
                total_events_row = con.execute("SELECT COUNT(*) FROM exception_audit_events").fetchone()
                total_events = int(total_events_row[0]) if total_events_row else 0

                rows = con.execute(_GET_STATS_SQL).fetchall()
            finally:
                if should_close:
                    con.close()

        counts = {s: 0 for s in VALID_AUDIT_STATUSES}
        exposures = {s: 0.0 for s in VALID_AUDIT_STATUSES}
        for st_val, cnt, exp in rows:
            if st_val in counts:
                counts[st_val] = int(cnt)
                exposures[st_val] = round(float(exp or 0.0), 2)

        total_exceptions = sum(counts.values())
        total_exposure = round(sum(exposures.values()), 2)
        return {
            "total_exceptions": total_exceptions,
            "open_count": counts["OPEN"],
            "investigating_count": counts["INVESTIGATING"],
            "cleared_count": counts["CLEARED"],
            "total_exposure_inr": total_exposure,
            "open_exposure_inr": exposures["OPEN"],
            "investigating_exposure_inr": exposures["INVESTIGATING"],
            "cleared_exposure_inr": exposures["CLEARED"],
            "total_audit_events": total_events,
        }

    def list_exceptions(
        self,
        status: Optional[str] = None,
        exception_type: Optional[str] = None,
        limit: int = 200,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """List current exception states with optional status/type filtering and audit summary."""
        status_filter = status.strip().upper() if status else None
        if status_filter is not None and status_filter not in VALID_AUDIT_STATUSES:
            raise ValueError(f"Unsupported status filter '{status}'.")
        type_filter = exception_type.strip() if exception_type else None

        with self._lock:
            con, should_close = self._connect()
            try:
                cur = con.execute(
                    _LIST_EXCEPTIONS_SQL,
                    [status_filter, status_filter, type_filter, type_filter, int(limit), int(offset)],
                )
                rows = cur.fetchall()
                cols = [desc[0] for desc in cur.description]
                items = [dict(zip(cols, r)) for r in rows]
            finally:
                if should_close:
                    con.close()

        return {"summary": self.get_stats(), "items": items}
