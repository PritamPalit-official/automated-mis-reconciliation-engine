"""Exact Price-Volume-Mix (PVM) and Cost-Drag Waterfall Margin Bridge."""

from __future__ import annotations

from typing import Dict
import pandas as pd

from mis.config import CURRENT_MONTH, PRIOR_MONTH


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

    q0 = p0["total_units"]
    q1 = p1["total_units"]
    qt0 = float(q0.sum())
    qt1 = float(q1.sum())

    # Realized net price per unit = (gross - discount) / units = net_revenue / units
    nr_unit0 = p0["net_revenue_inr"] / q0
    nr_unit1 = p1["net_revenue_inr"] / q1
    cogs_unit0 = p0["cogs_inr"] / q0
    cogs_unit1 = p1["cogs_inr"] / q1
    ops_unit0 = (p0["refund_cost_inr"] + p0["gateway_fee_inr"]) / q0
    ops_unit1 = (p1["refund_cost_inr"] + p1["gateway_fee_inr"]) / q1

    m0 = nr_unit0 - cogs_unit0 - ops_unit0
    m1 = nr_unit1 - cogs_unit1 - ops_unit1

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

    bridge_rows = [
        {"component": f"Prior Margin ({prior_month})", "impact_inr": round(total_margin0, 2)},
        {"component": "Volume Growth Effect", "impact_inr": round(volume_effect, 2)},
        {"component": "Category Mix Shift", "impact_inr": round(mix_effect, 2)},
        {"component": "Net Price & Discount Effect", "impact_inr": round(price_discount_effect, 2)},
        {"component": "COGS Inflation Drag", "impact_inr": round(cogs_effect, 2)},
        {"component": "Refund & Gateway Fee Drag", "impact_inr": round(fee_refund_effect, 2)},
        {"component": f"Current Margin ({current_month})", "impact_inr": round(total_margin1, 2)},
    ]

    exact_delta = round(total_margin1 - total_margin0, 2)
    explained_sum = round(
        volume_effect + mix_effect + price_discount_effect + cogs_effect + fee_refund_effect,
        2,
    )

    return {
        "prior_margin_inr": round(total_margin0, 2),
        "current_margin_inr": round(total_margin1, 2),
        "exact_delta_inr": exact_delta,
        "explained_delta_inr": explained_sum,
        "residual_inr": round(exact_delta - explained_sum, 4),
        "bridge_table": pd.DataFrame(bridge_rows),
    }
