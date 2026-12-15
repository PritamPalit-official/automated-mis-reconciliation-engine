"""End-to-end MIS Close, 3-Way Reconciliation & Margin Bridge pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from mis.config import N_ORDERS_PER_MONTH, SEED
from mis.contracts import (
    compute_mis_psi_monitor,
    save_contract_and_psi_chart,
    validate_three_way_ledgers,
)
from mis.excel_report import write_formatted_mis_workbook
from mis.reconcile import run_three_way_reconciliation
from mis.simulate import generate_three_way_ledgers
from mis.variance import compute_margin_bridge

BASE_DIR = Path(__file__).resolve().parent.parent
IMG_DIR = BASE_DIR / "images"
ASSETS_DIR = BASE_DIR / "assets"
OUT_DIR = BASE_DIR / "outputs"


def save_mis_charts(exc_df: pd.DataFrame, bridge: Dict[str, object]) -> None:
    """Save 3-way reconciliation exception breakdown and PVM waterfall bridge visuals."""
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", palette="deep")

    with plt.rc_context({"text.parse_math": False}):
        # 1. Reconciliation Exceptions Breakdown (excluding RECONCILED_OK for clarity)
        bad = exc_df[exc_df["exception_type"] != "RECONCILED_OK"].sort_values(
            "total_rupee_impact_inr", ascending=True
        )
        fig, axes = plt.subplots(1, 2, figsize=(13.5, 4.8))
        axes[0].barh(bad["exception_type"], bad["order_count"], color="#2563eb")
        axes[0].set_title("3-Way Reconciliation Exceptions (Order Count)", fontweight="bold")
        axes[0].set_xlabel("Flagged Orders")
        for idx, val in enumerate(bad["order_count"].values):
            axes[0].text(val + 0.5, idx, f"{int(val)}", va="center", fontsize=8.5)
        axes[0].set_xlim(0, max(bad["order_count"]) * 1.18)

        axes[1].barh(bad["exception_type"], bad["total_rupee_impact_inr"], color="#dc2626")
        axes[1].set_title("Financial Exposure / Leakage by Exception (INR)", fontweight="bold")
        axes[1].set_xlabel("Rupee Impact (INR)")
        for idx, val in enumerate(bad["total_rupee_impact_inr"].values):
            axes[1].text(val + 500, idx, f"INR {val:,.0f}", va="center", fontsize=8.5)
        axes[1].set_xlim(0, max(bad["total_rupee_impact_inr"]) * 1.25)

        plt.tight_layout()
        fig.savefig(IMG_DIR / "reconciliation_exceptions.png", dpi=150, bbox_inches="tight")
        plt.close(fig)

        # 2. PVM Margin Waterfall Bridge Chart (in INR Lakhs)
        bt = bridge["bridge_table"].copy()
        vals_lakhs = bt["impact_inr"].to_numpy() / 1e5
        labels = bt["component"].tolist()

        bottoms = np.zeros(len(vals_lakhs))
        running = vals_lakhs[0]
        colors = ["#1e3a8a"]
        for i in range(1, len(vals_lakhs) - 1):
            v = vals_lakhs[i]
            if v >= 0:
                bottoms[i] = running
                colors.append("#16a34a")
            else:
                bottoms[i] = running + v
                colors.append("#dc2626")
            running += v
        bottoms[-1] = 0.0
        colors.append("#1e3a8a")

        heights = np.abs(vals_lakhs)
        fig, ax = plt.subplots(figsize=(12, 5.2))
        ax.bar(range(len(labels)), heights, bottom=bottoms, color=colors, edgecolor="black", linewidth=0.6)
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=16, ha="right", fontsize=9)
        ax.set_title("MoM Net Contribution Margin Waterfall Bridge (INR Lakhs)", fontweight="bold")
        ax.set_ylabel("INR Lakhs")
        for i, v in enumerate(vals_lakhs):
            y_top = bottoms[i] + heights[i]
            txt = f"{v:+.2f}L" if 0 < i < len(vals_lakhs) - 1 else f"{v:.2f}L"
            ax.text(i, y_top + 0.6, txt, ha="center", fontweight="bold", fontsize=8.5)
        ax.set_ylim(0, max(bottoms + heights) * 1.15)
        plt.tight_layout()
        fig.savefig(IMG_DIR / "margin_waterfall_bridge.png", dpi=150, bbox_inches="tight")
        plt.close(fig)


def run_pipeline(n_per_month: int = N_ORDERS_PER_MONTH, seed: int = SEED) -> Dict[str, object]:
    """Run Pydantic ledger contracts, 3-way reconciliation, PVM bridge, PSI monitor, and exports."""
    raw_ledgers = generate_three_way_ledgers(n_per_month=n_per_month, seed=seed)
    validation = validate_three_way_ledgers(raw_ledgers)
    ledgers = validation["clean_ledgers"]

    res = run_three_way_reconciliation(ledgers)
    bridge = compute_margin_bridge(res["monthly_pnl"])
    psi_monitor = compute_mis_psi_monitor(res["reconciliation"], ledgers["orders_erp"])

    save_mis_charts(res["exception_summary"], bridge)
    save_contract_and_psi_chart(
        validation["contract_report"],
        psi_monitor,
        IMG_DIR / "mis_contract_and_psi_drift.png",
    )
    write_formatted_mis_workbook(
        OUT_DIR / "Monthly_MIS_Pack.xlsx",
        res["monthly_pnl"],
        bridge["bridge_table"],
        res["exception_summary"],
        res["reconciliation"],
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
    all_exceptions = flagged_df.to_dict(orient="records")

    summary = {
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

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    (ASSETS_DIR / "readout_snapshot.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"Reconciled {total_orders:,} orders ({summary['reconciliation_match_rate_pct']}% clean) | "
        f"Flagged: {flagged_orders} | Exposure: INR {summary['total_rupee_exposure_inr']:,.2f} | "
        f"Margin Delta: INR {summary['exact_margin_delta_inr']:,.2f} (Residual: {summary['residual_inr']}) | "
        f"Contracts: {validation['contract_report']['overall_pass_rate_pct']}% | "
        f"Max PSI: {psi_monitor['max_psi']} ({psi_monitor['overall_status']})"
    )
    return summary


if __name__ == "__main__":
    run_pipeline()
