"""Interactive Streamlit Executive MIS Close, Reconciliation & Margin Bridge App."""

from __future__ import annotations

import json
from pathlib import Path
import pandas as pd
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
SNAPSHOT = BASE_DIR / "assets" / "readout_snapshot.json"

st.set_page_config(
    page_title="Automated MIS Close & 3-Way Reconciliation Engine",
    page_icon="📑",
    layout="wide",
)


@st.cache_data
def load_summary() -> dict:
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


summary = load_summary()

st.title("Automated Monthly MIS Close, 3-Way Reconciliation & Margin Bridge")
st.caption(
    "DuckDB 3-Way SQL Reconciliation (ERP vs. Payment Gateway vs. Bank) · Exact Price-Volume-Mix Waterfall · "
    "Automated Excel MIS Pack Generator."
)

k1, k2, k3, k4 = st.columns(4)
k1.metric("Total Orders Audited", f"{summary['total_orders']:,}", f"{summary['reconciliation_match_rate_pct']}% clean")
k2.metric("Reconciliation Exceptions", f"{summary['flagged_orders']:,}", f"INR {summary['total_rupee_exposure_inr']:,.0f} exposure")
k3.metric("Current Month Net Margin", f"INR {summary['current_margin_inr'] / 1e5:.2f}L", f"{summary['exact_margin_delta_inr'] / 1e5:+.2f}L MoM")
k4.metric("Bridge Tie-Out Residual", f"INR {summary['residual_inr']:.2f}", "Exact PVM Identity")

tab_recon, tab_bridge, tab_pnl, tab_triage = st.tabs(
    [
        "1. 3-Way Exception Audit",
        "2. MoM Margin Waterfall Bridge",
        "3. Category P&L Breakdown",
        "4. Exception Triage Queue",
    ]
)

with tab_recon:
    st.subheader("Exception Breakdown Across ERP, Gateway & Bank")
    exc_df = pd.DataFrame(summary["exception_summary"])
    bad_df = exc_df[exc_df["exception_type"] != "RECONCILED_OK"]
    c1, c2 = st.columns(2)
    with c1:
        st.bar_chart(bad_df.set_index("exception_type")["total_rupee_impact_inr"])
    with c2:
        st.dataframe(exc_df, use_container_width=True)

with tab_bridge:
    st.subheader("Exact Price-Volume-Mix & Cost Drag Bridge (Zero Residual)")
    bt = pd.DataFrame(summary["bridge_table"])
    st.dataframe(bt, use_container_width=True)
    st.bar_chart(bt.set_index("component")["impact_inr"])

with tab_pnl:
    st.subheader("Monthly P&L by Product Category")
    pnl_df = pd.DataFrame(summary["monthly_pnl"])
    st.dataframe(pnl_df, use_container_width=True)

with tab_triage:
    st.subheader("Highest Rupee-Impact Exceptions for Finance Operations")
    tr_df = pd.DataFrame(summary["top_exceptions_preview"])
    types = sorted(tr_df["exception_type"].unique())
    sel = st.multiselect("Filter Exception Type", types, default=types)
    st.dataframe(tr_df[tr_df["exception_type"].isin(sel)], use_container_width=True)
