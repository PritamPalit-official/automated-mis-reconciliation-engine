"""Exact Price-Volume-Mix (PVM) and Cost-Drag Waterfall Margin Bridge."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping

import numpy as np
import pandas as pd

from mis.config import CURRENT_MONTH, PRIOR_MONTH


def _compute_pvm_core(p0: pd.DataFrame, p1: pd.DataFrame) -> Dict[str, Any]:
    """Compute exact zero-residual additive PVM decomposition from aligned prior/current tables."""
    q0 = p0["total_units"].astype(float)
    q1 = p1["total_units"].astype(float)
    qt0 = float(q0.sum())
    qt1 = float(q1.sum())

    if qt0 <= 0.0 or qt1 <= 0.0:
        raise ValueError("Total units must be strictly positive in both prior and current periods.")

    nr_unit0 = np.where(q0 > 0.0, p0["net_revenue_inr"] / q0, 0.0)
    nr_unit1 = np.where(q1 > 0.0, p1["net_revenue_inr"] / q1, 0.0)
    cogs_unit0 = np.where(q0 > 0.0, p0["cogs_inr"] / q0, 0.0)
    cogs_unit1 = np.where(q1 > 0.0, p1["cogs_inr"] / q1, 0.0)
    ops_unit0 = np.where(q0 > 0.0, (p0["refund_cost_inr"] + p0["gateway_fee_inr"]) / q0, 0.0)
    ops_unit1 = np.where(q1 > 0.0, (p1["refund_cost_inr"] + p1["gateway_fee_inr"]) / q1, 0.0)

    m0 = nr_unit0 - cogs_unit0 - ops_unit0

    total_margin0 = float(p0["net_contribution_margin_inr"].sum())
    total_margin1 = float(p1["net_contribution_margin_inr"].sum())
    avg_m0 = total_margin0 / qt0

    s0 = q0 / qt0
    s1 = q1 / qt1

    volume_effect = float((qt1 - qt0) * avg_m0)
    mix_effect = float(qt1 * ((s1 - s0) * (m0 - avg_m0)).sum())
    price_discount_effect = float((q1 * (nr_unit1 - nr_unit0)).sum())
    cogs_effect = float(-(q1 * (cogs_unit1 - cogs_unit0)).sum())
    fee_refund_effect = float(-(q1 * (ops_unit1 - ops_unit0)).sum())

    exact_delta = round(total_margin1 - total_margin0, 2)
    explained_sum = round(
        volume_effect + mix_effect + price_discount_effect + cogs_effect + fee_refund_effect,
        2,
    )

    return {
        "prior_margin_inr": round(total_margin0, 2),
        "current_margin_inr": round(total_margin1, 2),
        "exact_delta_inr": exact_delta,
        "volume_effect_inr": round(volume_effect, 2),
        "mix_effect_inr": round(mix_effect, 2),
        "price_discount_effect_inr": round(price_discount_effect, 2),
        "cogs_effect_inr": round(cogs_effect, 2),
        "fee_refund_effect_inr": round(fee_refund_effect, 2),
        "explained_delta_inr": explained_sum,
        "residual_inr": round(exact_delta - explained_sum, 4),
    }


def compute_margin_bridge(
    monthly_pnl: pd.DataFrame,
    prior_month: str = PRIOR_MONTH,
    current_month: str = CURRENT_MONTH,
) -> Dict[str, object]:
    """Decompose exact net contribution margin change between prior and current months."""
    p0 = monthly_pnl[monthly_pnl["month"] == prior_month].set_index("category")
    p1 = monthly_pnl[monthly_pnl["month"] == current_month].set_index("category")
    cats = sorted(p0.index.union(p1.index))
    p0 = p0.reindex(cats).fillna(0.0)
    p1 = p1.reindex(cats).fillna(0.0)

    core = _compute_pvm_core(p0, p1)
    bridge_rows = [
        {"component": f"Prior Margin ({prior_month})", "impact_inr": core["prior_margin_inr"]},
        {"component": "Volume Growth Effect", "impact_inr": core["volume_effect_inr"]},
        {"component": "Category Mix Shift", "impact_inr": core["mix_effect_inr"]},
        {"component": "Net Price & Discount Effect", "impact_inr": core["price_discount_effect_inr"]},
        {"component": "COGS Inflation Drag", "impact_inr": core["cogs_effect_inr"]},
        {"component": "Refund & Gateway Fee Drag", "impact_inr": core["fee_refund_effect_inr"]},
        {"component": f"Current Margin ({current_month})", "impact_inr": core["current_margin_inr"]},
    ]

    return {
        "prior_margin_inr": core["prior_margin_inr"],
        "current_margin_inr": core["current_margin_inr"],
        "exact_delta_inr": core["exact_delta_inr"],
        "explained_delta_inr": core["explained_delta_inr"],
        "residual_inr": core["residual_inr"],
        "bridge_table": pd.DataFrame(bridge_rows),
    }


def compute_pvm_from_sku_tables(
    prior_rows: Iterable[Mapping[str, Any]],
    current_rows: Iterable[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Compute exact zero-residual Price, Volume, Mix & Cost effects for arbitrary prior/current SKU tables."""

    def _to_aligned(rows: Iterable[Mapping[str, Any]]) -> pd.DataFrame:
        df = pd.DataFrame(list(rows))
        if df.empty:
            raise ValueError("SKU table cannot be empty.")
        if "ops_cost_inr" not in df.columns:
            df["ops_cost_inr"] = 0.0
        if "refund_cost_inr" not in df.columns:
            df["refund_cost_inr"] = 0.0
        if "gateway_fee_inr" not in df.columns:
            df["gateway_fee_inr"] = 0.0

        grouped = df.groupby("sku", as_index=True).agg(
            total_units=("units", "sum"),
            net_revenue_inr=("net_revenue_inr", "sum"),
            cogs_inr=("cogs_inr", "sum"),
            ops_cost_inr=("ops_cost_inr", "sum"),
            refund_cost_inr=("refund_cost_inr", "sum"),
            gateway_fee_inr=("gateway_fee_inr", "sum"),
        )
        # Treat ops_cost_inr as an additional ops bucket inside gateway_fee_inr if refund/gateway not split
        grouped["gateway_fee_inr"] = grouped["gateway_fee_inr"] + grouped["ops_cost_inr"]
        grouped["net_contribution_margin_inr"] = (
            grouped["net_revenue_inr"]
            - grouped["cogs_inr"]
            - grouped["refund_cost_inr"]
            - grouped["gateway_fee_inr"]
        )
        return grouped

    p0_raw = _to_aligned(prior_rows)
    p1_raw = _to_aligned(current_rows)
    skus = sorted(p0_raw.index.union(p1_raw.index))
    p0 = p0_raw.reindex(skus).fillna(0.0)
    p1 = p1_raw.reindex(skus).fillna(0.0)
    return _compute_pvm_core(p0, p1)
