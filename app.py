"""Interactive Monthly Close Portal: 3-Way Reconciliation, Audit Trail, PVM Bridge & Exports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd
import streamlit as st

from mis.audit_trail import ALLOWED_AUDIT_TRANSITIONS, DEFAULT_AUDIT_DB_PATH, ExceptionAuditTrail
from mis.cloud_sync import (
    SUPABASE_AUDIT_DDL,
    apply_bulk_triage_updates,
    get_supabase_sync_config,
    prepare_bulk_triage_grid,
)
from mis.ingest import (
    LEDGER_SCHEMA_SPEC,
    apply_column_mapping,
    build_excel_bytes,
    read_uploaded_table,
    run_custom_close_pipeline,
    suggest_column_mapping,
)
from mis.memo import generate_executive_variance_memo_html

BASE_DIR = Path(__file__).resolve().parent
SNAPSHOT = BASE_DIR / "assets" / "readout_snapshot.json"
DEFAULT_XLSX = BASE_DIR / "outputs" / "Monthly_MIS_Pack.xlsx"
PSI_CHART = BASE_DIR / "images" / "mis_contract_and_psi_drift.png"

st.set_page_config(
    page_title="Interactive Monthly Close Portal | 3-Way MIS Reconciliation",
    page_icon="📑",
    layout="wide",
)


@st.cache_data
def load_baseline_summary() -> Dict[str, Any]:
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


def get_baseline_excel_bytes(summary: Dict[str, Any]) -> bytes:
    if DEFAULT_XLSX.exists():
        return DEFAULT_XLSX.read_bytes()
    pnl_df = pd.DataFrame(summary["monthly_pnl"])
    bridge_df = pd.DataFrame(summary["bridge_table"])
    exc_summary = pd.DataFrame(summary["exception_summary"])
    recon_df = pd.DataFrame(summary.get("all_exceptions") or summary["top_exceptions_preview"])
    return build_excel_bytes(pnl_df, bridge_df, exc_summary, recon_df)


def get_audit_trail(db_path: Path | str, seed_rows: list[dict[str, Any]]) -> ExceptionAuditTrail:
    trail = ExceptionAuditTrail(db_path=db_path)
    trail.seed_exceptions(seed_rows)
    return trail


def _render_column_mapper(ledger_name: str, df: pd.DataFrame) -> Dict[str, Optional[str]]:
    spec = LEDGER_SCHEMA_SPEC[ledger_name]
    suggestions = suggest_column_mapping(list(df.columns), ledger_name)
    options = ["<None / Derive Default>"] + list(df.columns)

    st.markdown(f"**{ledger_name}** (`{len(df):,}` rows, `{len(df.columns)}` columns)")
    mapping: Dict[str, Optional[str]] = {}
    cols = st.columns(3)
    all_fields = [(f, True) for f in spec["required"]] + [(f, False) for f in spec["optional"]]
    for idx, (field, is_req) in enumerate(all_fields):
        default_col = suggestions.get(field)
        default_idx = options.index(default_col) if default_col in options else 0
        label = f"{field} *" if is_req else f"{field} (optional)"
        chosen = cols[idx % 3].selectbox(
            label,
            options=options,
            index=default_idx,
            key=f"map_{ledger_name}_{field}",
        )
        mapping[field] = None if chosen == "<None / Derive Default>" else chosen
    return mapping


st.title("Interactive Monthly MIS Close & 3-Way Reconciliation Portal")
st.caption(
    "DuckDB 3-Way SQL Reconciliation (ERP vs. Payment Gateway vs. Bank) · Append-Only DuckDB Exception Audit Trail · "
    "Exact Price-Volume-Mix Waterfall · Pydantic v2 Contracts & MoM PSI Drift Monitor."
)

baseline_summary = load_baseline_summary()

with st.sidebar:
    st.header("Close Ledger Source")
    source_mode = st.radio(
        "Select Data Mode",
        options=[
            "Verified 15,600-Order Baseline Ledger",
            "Upload Custom ERP / Gateway / Bank Extracts",
        ],
        index=0,
    )
    if source_mode == "Verified 15,600-Order Baseline Ledger":
        st.success("Active: Verified 15,600-order omnichannel baseline (`2025-10` vs `2025-11`).")
        st.session_state.pop("custom_close", None)
    else:
        st.info("Upload CSV/XLSX extracts for ERP, Gateway, and Bank ledgers with dynamic column mapping.")

active_summary: Dict[str, Any] = baseline_summary
active_excel_bytes: Optional[bytes] = None
is_custom_mode = source_mode == "Upload Custom ERP / Gateway / Bank Extracts"

if is_custom_mode:
    with st.expander("Upload & Map Custom 3-Way Ledger Extracts (CSV / XLSX)", expanded="custom_close" not in st.session_state):
        u1, u2, u3 = st.columns(3)
        f_erp = u1.file_uploader("1. ERP Orders (`orders_erp`)", type=["csv", "xlsx"], key="up_erp")
        f_gw = u2.file_uploader("2. Payment Gateway (`payment_gateway`)", type=["csv", "xlsx"], key="up_gw")
        f_bank = u3.file_uploader("3. Bank Statement (`bank_statement`)", type=["csv", "xlsx"], key="up_bank")

        if f_erp and f_gw and f_bank:
            try:
                raw_erp = read_uploaded_table(f_erp.getvalue(), f_erp.name)
                raw_gw = read_uploaded_table(f_gw.getvalue(), f_gw.name)
                raw_bank = read_uploaded_table(f_bank.getvalue(), f_bank.name)

                map_erp = _render_column_mapper("orders_erp", raw_erp)
                map_gw = _render_column_mapper("payment_gateway", raw_gw)
                map_bank = _render_column_mapper("bank_statement", raw_bank)

                if st.button("Run Live 3-Way Close & Variance Engine", type="primary"):
                    norm_ledgers = {
                        "orders_erp": apply_column_mapping(raw_erp, "orders_erp", map_erp),
                        "payment_gateway": apply_column_mapping(raw_gw, "payment_gateway", map_gw),
                        "bank_statement": apply_column_mapping(raw_bank, "bank_statement", map_bank),
                    }
                    result = run_custom_close_pipeline(norm_ledgers)
                    st.session_state["custom_close"] = result
                    st.success(
                        f"Reconciled {result['summary']['total_orders']:,} uploaded orders "
                        f"({result['summary']['reconciliation_match_rate_pct']}% clean)."
                    )
            except Exception as exc:
                st.error(f"Upload / mapping error: {exc}")

    if "custom_close" in st.session_state:
        active_summary = st.session_state["custom_close"]["summary"]
        active_excel_bytes = st.session_state["custom_close"]["excel_bytes"]

if active_excel_bytes is None:
    active_excel_bytes = get_baseline_excel_bytes(active_summary)

audit_db_path: Path | str = ":memory:" if is_custom_mode and "custom_close" in st.session_state else DEFAULT_AUDIT_DB_PATH
seed_exceptions = active_summary.get("all_exceptions") or active_summary.get("top_exceptions_preview") or []
if audit_db_path == ":memory:":
    if "custom_audit_trail" not in st.session_state:
        st.session_state["custom_audit_trail"] = get_audit_trail(":memory:", seed_exceptions)
    audit_trail = st.session_state["custom_audit_trail"]
else:
    audit_trail = get_audit_trail(audit_db_path, seed_exceptions)

audit_stats = audit_trail.get_stats()
memo_html = generate_executive_variance_memo_html(active_summary, audit_stats=audit_stats)

# Top KPI Bar
k1, k2, k3, k4 = st.columns(4)
k1.metric(
    "Total Orders Audited",
    f"{active_summary['total_orders']:,}",
    f"{active_summary['reconciliation_match_rate_pct']}% clean",
)
k2.metric(
    "Reconciliation Exceptions",
    f"{active_summary['flagged_orders']:,}",
    f"INR {active_summary['total_rupee_exposure_inr']:,.2f} exposure",
)
k3.metric(
    "Current Month Net Margin",
    f"INR {active_summary['current_margin_inr'] / 1e5:.2f}L",
    f"{active_summary['exact_margin_delta_inr'] / 1e5:+.2f}L MoM",
)
k4.metric("Bridge Tie-Out Residual", f"INR {active_summary['residual_inr']:.2f}", "Exact PVM Identity")

# Executive Pack Download Bar
d1, d2, d3 = st.columns([1.2, 1.2, 2.6])
d1.download_button(
    label="Download Monthly_MIS_Pack.xlsx",
    data=active_excel_bytes,
    file_name="Monthly_MIS_Pack.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    use_container_width=True,
)
d2.download_button(
    label="Download Executive HTML Variance Memo",
    data=memo_html.encode("utf-8"),
    file_name="Executive_Variance_Memo.html",
    mime="text/html",
    use_container_width=True,
)
d3.info(
    f"Audit Trail: **{audit_stats['open_count']} OPEN** · "
    f"**{audit_stats['investigating_count']} INVESTIGATING** · "
    f"**{audit_stats['cleared_count']} CLEARED** "
    f"({audit_stats['total_audit_events']} immutable events)"
)

tab_recon, tab_bridge, tab_pnl, tab_triage, tab_contracts = st.tabs(
    [
        "1. 3-Way Exception Audit",
        "2. MoM Margin Waterfall Bridge",
        "3. Category P&L Breakdown",
        "4. Exception Triage & Audit Trail",
        "5. Data Contracts & PSI Monitor",
    ]
)

with tab_recon:
    st.subheader("Exception Breakdown Across ERP, Gateway & Bank")
    exc_df = pd.DataFrame(active_summary["exception_summary"])
    bad_df = exc_df[exc_df["exception_type"] != "RECONCILED_OK"]
    c1, c2 = st.columns(2)
    with c1:
        if not bad_df.empty:
            st.bar_chart(bad_df.set_index("exception_type")["total_rupee_impact_inr"])
        else:
            st.success("Zero exceptions detected in current dataset.")
    with c2:
        st.dataframe(exc_df, use_container_width=True)

with tab_bridge:
    st.subheader("Exact Price-Volume-Mix & Cost Drag Bridge (Zero Residual)")
    bt = pd.DataFrame(active_summary["bridge_table"])
    st.dataframe(bt, use_container_width=True)
    st.bar_chart(bt.set_index("component")["impact_inr"])

with tab_pnl:
    st.subheader("Monthly P&L by Product Category")
    pnl_df = pd.DataFrame(active_summary["monthly_pnl"])
    st.dataframe(pnl_df, use_container_width=True)

with tab_triage:
    st.subheader("Interactive Exception Triage Queue (Append-Only DuckDB Audit Trail)")
    s1, s2, s3, s4 = st.columns(4)
    s1.metric("OPEN Exceptions", f"{audit_stats['open_count']:,}", f"INR {audit_stats['open_exposure_inr']:,.2f}")
    s2.metric(
        "INVESTIGATING",
        f"{audit_stats['investigating_count']:,}",
        f"INR {audit_stats['investigating_exposure_inr']:,.2f}",
    )
    s3.metric(
        "CLEARED",
        f"{audit_stats['cleared_count']:,}",
        f"INR {audit_stats['cleared_exposure_inr']:,.2f}",
    )
    s4.metric("Total Immutable Events", f"{audit_stats['total_audit_events']:,}", "Append-Only DuckDB Log")

    f1, f2 = st.columns(2)
    status_filter = f1.multiselect(
        "Filter Audit Status",
        options=["OPEN", "INVESTIGATING", "CLEARED"],
        default=["OPEN", "INVESTIGATING", "CLEARED"],
    )
    all_audit_items = audit_trail.list_exceptions(limit=500)["items"]
    audit_df = pd.DataFrame(all_audit_items)
    if not audit_df.empty:
        types = sorted(audit_df["exception_type"].unique())
        type_filter = f2.multiselect("Filter Exception Type", options=types, default=types)
        filtered_df = audit_df[
            audit_df["status"].isin(status_filter) & audit_df["exception_type"].isin(type_filter)
        ]
        st.dataframe(filtered_df, use_container_width=True)

        actionable = audit_df[audit_df["status"] != "CLEARED"]
        if not actionable.empty:
            st.markdown("#### Record Immutable State Transition")
            t1, t2, t3, t4 = st.columns([1.2, 1.0, 1.1, 2.0])
            sel_exc = t1.selectbox("Exception / Order ID", options=actionable["exception_id"].tolist())
            curr_row = actionable[actionable["exception_id"] == sel_exc].iloc[0]
            allowed_next = list(ALLOWED_AUDIT_TRANSITIONS.get(str(curr_row["status"]), ()))
            target_st = t2.selectbox("Next Status", options=allowed_next)
            analyst = t3.text_input("Analyst Owner", value="finance.ops@company.com")
            reason = t4.text_input("Resolution / Triage Reason", value="Verified gateway settlement trace")
            if st.button("Append Immutable Audit Event", type="primary"):
                try:
                    res_t = audit_trail.transition_exception(sel_exc, target_st, analyst, reason)
                    st.success(
                        f"Appended immutable event: {sel_exc} -> {res_t['exception']['status']} "
                        f"(Owner: {analyst})"
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

        selected_hist_id = st.selectbox(
            "Inspect Immutable Event Log for Exception",
            options=audit_df["exception_id"].tolist(),
            key="hist_inspect",
        )
        hist_rows = audit_trail.get_exception_history(selected_hist_id)
        st.dataframe(pd.DataFrame(hist_rows), use_container_width=True)

        st.divider()
        st.markdown("#### Bulk Controller Sign-Off (`st.data_editor`) & Cloud Postgres Sync")
        sync_cfg = get_supabase_sync_config()
        if sync_cfg["enabled"]:
            st.success(f"Supabase Cloud Sync Connected (`{sync_cfg['table']}` via `st.secrets`). Transitions mirror to remote Postgres.")
        else:
            st.info(
                "Local DuckDB Append-Only Mode active. Add `SUPABASE_URL` & `SUPABASE_KEY` under Streamlit Cloud App Secrets "
                "for cross-reboot cloud Postgres audit persistence."
            )
        with st.expander("View Supabase / PostgreSQL Audit Table DDL"):
            st.code(SUPABASE_AUDIT_DDL, language="sql")

        bulk_grid = prepare_bulk_triage_grid(audit_df, max_rows=30)
        if not bulk_grid.empty:
            edited_grid = st.data_editor(
                bulk_grid,
                disabled=["exception_id", "order_id", "exception_type", "rupee_impact_inr", "status"],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "New_Status": st.column_config.SelectboxColumn(
                        "New Status",
                        options=["OPEN", "INVESTIGATING", "CLEARED"],
                        required=True,
                    )
                },
                key="mis_bulk_triage_editor",
            )
            bc1, bc2 = st.columns([1.2, 1.0])
            if bc1.button("Apply Valid Bulk Triage Transitions", type="primary", use_container_width=True):
                bulk_res = apply_bulk_triage_updates(audit_trail, edited_grid, sync_cfg=sync_cfg)
                if bulk_res["applied_count"] > 0:
                    st.success(
                        f"Committed {bulk_res['applied_count']} immutable transitions "
                        f"(Cloud Sync: {bulk_res['cloud_sync']['status']})."
                    )
                    if bulk_res["skipped"]:
                        st.warning(f"Skipped invalid transitions: {bulk_res['skipped']}")
                    st.rerun()
                elif bulk_res["skipped"]:
                    st.warning(f"Skipped invalid transitions: {bulk_res['skipped']}")
                else:
                    st.info("Change at least one row's `New_Status` before applying.")

            bc2.download_button(
                "Export Full Audit Trail (CSV)",
                data=audit_df.to_csv(index=False).encode("utf-8"),
                file_name="mis_exception_audit_trail.csv",
                mime="text/csv",
                use_container_width=True,
            )
    else:
        st.info("No flagged exceptions in active dataset.")

with tab_contracts:
    st.subheader("Pydantic v2 Ledger Contracts & MoM PSI Drift Monitor")
    contracts = active_summary.get("contract_validation", {})
    psi = active_summary.get("psi_monitor", {})

    m1, m2, m3, m4 = st.columns(4)
    m1.metric(
        "Ledger Lines Validated",
        f"{contracts.get('total_input_rows', 0):,}",
        f"{contracts.get('overall_pass_rate_pct', 100.0):.2f}% pass",
    )
    m2.metric("Quarantined Records", f"{contracts.get('total_quarantined_rows', 0):,}", "Schema & >=0 Guard")
    m3.metric(
        "Max MoM PSI",
        f"{psi.get('max_psi', 0.0):.4f}",
        psi.get("overall_status", "STABLE"),
    )
    m4.metric(
        "Avg Discount Leakage",
        f"{psi.get('current_avg_discount_pct', 0.0):.2f}%",
        f"{psi.get('discount_leakage_delta_bps', 0.0):+.1f} bps MoM",
    )

    if not is_custom_mode and PSI_CHART.exists():
        st.image(str(PSI_CHART), use_container_width=True)

    c_left, c_right = st.columns(2)
    with c_left:
        st.markdown("**3-Way Ledger Contract Gate Summary**")
        st.dataframe(pd.DataFrame(contracts.get("ledgers", [])), use_container_width=True)
    with c_right:
        st.markdown("**MoM PSI Governance Dimensions**")
        st.dataframe(pd.DataFrame(psi.get("dimensions", [])), use_container_width=True)

    if contracts.get("quarantine_preview"):
        st.markdown("**Quarantined Records Preview**")
        st.dataframe(pd.DataFrame(contracts["quarantine_preview"]), use_container_width=True)

    st.markdown("**Bin-Level Distribution Shift (`Prior` vs `Current`)**")
    st.dataframe(pd.DataFrame(psi.get("breakdown_rows", [])), use_container_width=True)
