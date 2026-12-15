"""Pydantic v2 3-way ledger contracts, quarantine isolation, and MoM PSI drift monitor."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Set, Tuple, Type

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from mis.config import CURRENT_MONTH, PRIOR_MONTH

PSI_WATCH_THRESHOLD = 0.10
PSI_ALERT_THRESHOLD = 0.25

EXCEPTION_BUCKETS = (
    "RECONCILED_OK",
    "MISSING_GATEWAY_TXN",
    "DUPLICATE_SETTLEMENT",
    "MDR_FEE_OVERCHARGE",
    "UNMATCHED_BANK_SHORTFALL",
    "SETTLEMENT_TIMING_LAG",
    "GST_CALC_MISMATCH",
)

DISCOUNT_BUCKET_LABELS = ("0-5%", "5-10%", "10-15%", "15-20%", "20%+")


class LedgerLineContract(BaseModel):
    """Canonical strict 3-way ledger line contract (order_id, amount >= 0, currency='INR', date)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    ledger: Literal["ERP", "GATEWAY", "BANK"] = "ERP"
    order_id: str = Field(min_length=1)
    amount: float = Field(ge=0.0)
    currency: Literal["INR"] = "INR"
    date: date


class ERPLedgerLine(BaseModel):
    """Strict Pydantic v2 contract for an orders_erp line."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    order_id: str = Field(min_length=1)
    order_date: date
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    region: str = Field(min_length=1)
    category: str = Field(min_length=1)
    payment_method: str = Field(min_length=1)
    units: int = Field(ge=1)
    gross_value_inr: float = Field(ge=0.0)
    discount_inr: float = Field(ge=0.0)
    net_invoice_inr: float = Field(ge=0.0)
    gst_rate: float = Field(ge=0.0, le=1.0)
    gst_amount_inr: float = Field(ge=0.0)
    billed_total_inr: float = Field(ge=0.0)
    cogs_inr: float = Field(ge=0.0)
    refund_flag: Literal[0, 1]
    refund_amount_inr: float = Field(ge=0.0)
    currency: Literal["INR"] = "INR"

    @model_validator(mode="after")
    def _validate_discount_bound(self) -> "ERPLedgerLine":
        if self.discount_inr > self.gross_value_inr + 1e-6:
            raise ValueError("discount_inr cannot exceed gross_value_inr")
        return self


class GatewayLedgerLine(BaseModel):
    """Strict Pydantic v2 contract for a payment_gateway settlement line."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    gateway_txn_id: str = Field(min_length=1)
    order_id: str = Field(min_length=1)
    txn_date: date
    settlement_date: date
    gross_captured_inr: float = Field(ge=0.0)
    mdr_fee_inr: float = Field(ge=0.0)
    net_gateway_inr: float
    gateway_refund_inr: float = Field(ge=0.0)
    currency: Literal["INR"] = "INR"

    @model_validator(mode="after")
    def _validate_gateway_semantics(self) -> "GatewayLedgerLine":
        if self.settlement_date < self.txn_date:
            raise ValueError("settlement_date cannot precede txn_date")
        if self.gateway_refund_inr == 0.0 and self.net_gateway_inr < 0.0:
            raise ValueError("net_gateway_inr cannot be negative without a refund")
        if self.net_gateway_inr < -self.mdr_fee_inr - 1e-6:
            raise ValueError("net_gateway_inr below -mdr_fee_inr floor")
        return self


class BankLedgerLine(BaseModel):
    """Strict Pydantic v2 contract for a bank_statement credit line."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    utr_ref: str = Field(min_length=1)
    order_id: str = Field(min_length=1)
    bank_credit_date: date
    credited_amount_inr: float
    currency: Literal["INR"] = "INR"

    @field_validator("credited_amount_inr")
    @classmethod
    def _validate_bank_amount(cls, value: float, info: ValidationInfo) -> float:
        if value >= 0.0:
            return value
        refunded_orders: Set[str] = (info.context or {}).get("refunded_orders", set())
        order_id = str(info.data.get("order_id", "")).strip()
        if order_id in refunded_orders and value >= -1000.0:
            return value
        raise ValueError("credited_amount_inr must be >= 0 for non-refund bank settlements")


def validate_ledger_dataframe(
    df: pd.DataFrame,
    model_cls: Type[BaseModel],
    ledger_name: str,
    context: Optional[Dict[str, Any]] = None,
) -> Tuple[pd.DataFrame, List[Dict[str, Any]]]:
    """Validate every row of a ledger DataFrame against its Pydantic v2 schema, quarantining failures."""
    if df.empty:
        return df.copy(), []

    valid_indices: List[int] = []
    quarantined: List[Dict[str, Any]] = []

    records = df.to_dict(orient="records")
    for idx, row in enumerate(records):
        clean_row = {k: (None if pd.isna(v) else v) for k, v in row.items()}
        try:
            model_cls.model_validate(clean_row, context=context)
            valid_indices.append(idx)
        except ValidationError as exc:
            first_err = exc.errors()[0]
            loc = ".".join(str(part) for part in first_err.get("loc", ())) or "row"
            quarantined.append(
                {
                    "ledger": ledger_name,
                    "row_index": idx,
                    "order_id": str(clean_row.get("order_id", "")),
                    "field": loc,
                    "error_reason": first_err.get("msg", "validation failed"),
                }
            )

    valid_df = df.iloc[valid_indices].reset_index(drop=True)
    return valid_df, quarantined


def validate_three_way_ledgers(ledgers: Dict[str, pd.DataFrame]) -> Dict[str, Any]:
    """Validate ERP, Payment Gateway, and Bank ledgers and isolate quarantined rows."""
    erp_valid, erp_quarantine = validate_ledger_dataframe(
        ledgers["orders_erp"], ERPLedgerLine, "orders_erp"
    )
    refunded_orders: Set[str] = set(
        erp_valid.loc[erp_valid["refund_flag"] == 1, "order_id"].astype(str)
    )
    gw_valid, gw_quarantine = validate_ledger_dataframe(
        ledgers["payment_gateway"], GatewayLedgerLine, "payment_gateway"
    )
    bank_valid, bank_quarantine = validate_ledger_dataframe(
        ledgers["bank_statement"],
        BankLedgerLine,
        "bank_statement",
        context={"refunded_orders": refunded_orders},
    )

    all_quarantine = erp_quarantine + gw_quarantine + bank_quarantine

    ledger_stats = []
    for name, raw_df, clean_df, q_list in (
        ("orders_erp", ledgers["orders_erp"], erp_valid, erp_quarantine),
        ("payment_gateway", ledgers["payment_gateway"], gw_valid, gw_quarantine),
        ("bank_statement", ledgers["bank_statement"], bank_valid, bank_quarantine),
    ):
        in_rows = int(len(raw_df))
        ok_rows = int(len(clean_df))
        q_rows = int(len(q_list))
        pass_pct = round(100.0 * ok_rows / in_rows, 2) if in_rows else 100.0
        ledger_stats.append(
            {
                "ledger": name,
                "input_rows": in_rows,
                "valid_rows": ok_rows,
                "quarantined_rows": q_rows,
                "pass_rate_pct": pass_pct,
            }
        )

    total_in = sum(s["input_rows"] for s in ledger_stats)
    total_ok = sum(s["valid_rows"] for s in ledger_stats)
    total_q = sum(s["quarantined_rows"] for s in ledger_stats)

    return {
        "clean_ledgers": {
            "orders_erp": erp_valid,
            "payment_gateway": gw_valid,
            "bank_statement": bank_valid,
        },
        "quarantine_records": all_quarantine,
        "contract_report": {
            "total_input_rows": total_in,
            "total_valid_rows": total_ok,
            "total_quarantined_rows": total_q,
            "overall_pass_rate_pct": round(100.0 * total_ok / total_in, 2) if total_in else 100.0,
            "ledgers": ledger_stats,
            "quarantine_preview": all_quarantine[:25],
        },
    }


def compute_psi(prior_probs: np.ndarray, current_probs: np.ndarray, eps: float = 1e-6) -> float:
    """Compute Population Stability Index (PSI) between prior and current probability vectors."""
    p = np.asarray(prior_probs, dtype=float)
    c = np.asarray(current_probs, dtype=float)
    p = np.clip(p / max(p.sum(), eps), eps, None)
    c = np.clip(c / max(c.sum(), eps), eps, None)
    p = p / p.sum()
    c = c / c.sum()
    psi = float(np.sum((c - p) * np.log(c / p)))
    return round(psi, 4)


def classify_psi(psi_value: float) -> str:
    """Classify PSI value into governance drift severity tiers."""
    if psi_value >= PSI_ALERT_THRESHOLD:
        return "DRIFT_ALERT"
    if psi_value >= PSI_WATCH_THRESHOLD:
        return "MODERATE_SHIFT"
    return "STABLE"


def _share_vector(series: pd.Series, categories: Tuple[str, ...]) -> np.ndarray:
    counts = series.value_counts()
    vec = np.array([float(counts.get(cat, 0)) for cat in categories], dtype=float)
    total = vec.sum()
    return vec / total if total > 0 else np.full(len(categories), 1.0 / len(categories))


def compute_mis_psi_monitor(
    reconciliation_df: pd.DataFrame,
    orders_erp: pd.DataFrame,
    prior_month: str = PRIOR_MONTH,
    current_month: str = CURRENT_MONTH,
) -> Dict[str, Any]:
    """Compute MoM PSI drift across exception categories, payment channels, and discount-rate leakage."""
    rec_p = reconciliation_df[reconciliation_df["month"] == prior_month]
    rec_c = reconciliation_df[reconciliation_df["month"] == current_month]

    erp_p = orders_erp[orders_erp["month"] == prior_month].copy()
    erp_c = orders_erp[orders_erp["month"] == current_month].copy()

    # 1. Exception category distribution
    exc_p = _share_vector(rec_p["exception_type"], EXCEPTION_BUCKETS)
    exc_c = _share_vector(rec_c["exception_type"], EXCEPTION_BUCKETS)

    # 2. Payment channel mix
    channels = tuple(sorted(set(orders_erp["payment_method"].unique())))
    pm_p = _share_vector(rec_p["payment_method"], channels)
    pm_c = _share_vector(rec_c["payment_method"], channels)

    # 3. Discount-rate leakage buckets (discount_inr / gross_value_inr)
    bins = [-0.001, 0.05, 0.10, 0.15, 0.20, 1.01]
    erp_p["disc_rate"] = np.where(erp_p["gross_value_inr"] > 0, erp_p["discount_inr"] / erp_p["gross_value_inr"], 0.0)
    erp_c["disc_rate"] = np.where(erp_c["gross_value_inr"] > 0, erp_c["discount_inr"] / erp_c["gross_value_inr"], 0.0)

    disc_cat_p = pd.cut(erp_p["disc_rate"], bins=bins, labels=DISCOUNT_BUCKET_LABELS)
    disc_cat_c = pd.cut(erp_c["disc_rate"], bins=bins, labels=DISCOUNT_BUCKET_LABELS)
    disc_p = _share_vector(disc_cat_p.astype(str), DISCOUNT_BUCKET_LABELS)
    disc_c = _share_vector(disc_cat_c.astype(str), DISCOUNT_BUCKET_LABELS)

    dimensions_spec = [
        ("Exception Categories", EXCEPTION_BUCKETS, exc_p, exc_c, "MoM shift across SQL reconciliation outcomes"),
        ("Payment Channels", channels, pm_p, pm_c, "MoM shift across UPI / Card / NetBanking mix"),
        ("Discount-Rate Leakage", DISCOUNT_BUCKET_LABELS, disc_p, disc_c, "MoM shift across order discount-rate tiers"),
    ]

    dimensions: List[Dict[str, Any]] = []
    breakdown_rows: List[Dict[str, Any]] = []

    for dim_name, labels, p_vec, c_vec, notes in dimensions_spec:
        psi_val = compute_psi(p_vec, c_vec)
        status = classify_psi(psi_val)
        p_clip = np.clip(p_vec, 1e-6, None)
        c_clip = np.clip(c_vec, 1e-6, None)
        p_clip /= p_clip.sum()
        c_clip /= c_clip.sum()

        dimensions.append(
            {
                "dimension": dim_name,
                "psi": psi_val,
                "status": status,
                "prior_top_bucket": labels[int(np.argmax(p_vec))],
                "current_top_bucket": labels[int(np.argmax(c_vec))],
                "notes": notes,
            }
        )
        for idx, bucket in enumerate(labels):
            bin_psi = float((c_clip[idx] - p_clip[idx]) * np.log(c_clip[idx] / p_clip[idx]))
            breakdown_rows.append(
                {
                    "dimension": dim_name,
                    "bucket": bucket,
                    "prior_share_pct": round(float(p_vec[idx]) * 100.0, 2),
                    "current_share_pct": round(float(c_vec[idx]) * 100.0, 2),
                    "delta_pp": round(float(c_vec[idx] - p_vec[idx]) * 100.0, 2),
                    "bin_psi": round(bin_psi, 4),
                }
            )

    prior_disc_pct = round(100.0 * float(erp_p["discount_inr"].sum() / max(erp_p["gross_value_inr"].sum(), 1.0)), 2)
    curr_disc_pct = round(100.0 * float(erp_c["discount_inr"].sum() / max(erp_c["gross_value_inr"].sum(), 1.0)), 2)
    prior_exc_pct = round(100.0 * float((rec_p["exception_type"] != "RECONCILED_OK").mean()), 2) if len(rec_p) else 0.0
    curr_exc_pct = round(100.0 * float((rec_c["exception_type"] != "RECONCILED_OK").mean()), 2) if len(rec_c) else 0.0

    max_psi = max((d["psi"] for d in dimensions), default=0.0)
    return {
        "prior_month": prior_month,
        "current_month": current_month,
        "watch_threshold": PSI_WATCH_THRESHOLD,
        "alert_threshold": PSI_ALERT_THRESHOLD,
        "max_psi": round(max_psi, 4),
        "overall_status": classify_psi(max_psi),
        "prior_avg_discount_pct": prior_disc_pct,
        "current_avg_discount_pct": curr_disc_pct,
        "discount_leakage_delta_bps": round((curr_disc_pct - prior_disc_pct) * 100.0, 1),
        "prior_exception_rate_pct": prior_exc_pct,
        "current_exception_rate_pct": curr_exc_pct,
        "dimensions": dimensions,
        "breakdown_rows": breakdown_rows,
    }


def save_contract_and_psi_chart(
    contract_report: Dict[str, Any],
    psi_report: Dict[str, Any],
    out_path: Path,
) -> Path:
    """Render 2-panel Pydantic Contract Gate & MoM PSI Drift Monitor chart with text.parse_math=False."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    dims = pd.DataFrame(psi_report["dimensions"]).sort_values("psi", ascending=True)
    disc_rows = pd.DataFrame(
        [r for r in psi_report["breakdown_rows"] if r["dimension"] == "Discount-Rate Leakage"]
    )

    color_map = {
        "STABLE": "#16a34a",
        "MODERATE_SHIFT": "#d97706",
        "DRIFT_ALERT": "#dc2626",
    }
    bar_colors = [color_map.get(s, "#2563eb") for s in dims["status"]]

    with plt.rc_context({"text.parse_math": False}):
        fig, axes = plt.subplots(1, 2, figsize=(14.2, 5.2))

        # Left panel: MoM PSI across governance dimensions
        y_pos = np.arange(len(dims))
        axes[0].axvline(
            PSI_WATCH_THRESHOLD, color="#d97706", linestyle="--", linewidth=1.3, zorder=1, label="Watch (0.10)"
        )
        axes[0].axvline(
            PSI_ALERT_THRESHOLD, color="#dc2626", linestyle="--", linewidth=1.3, zorder=1, label="Drift Alert (0.25)"
        )
        axes[0].barh(y_pos, dims["psi"], color=bar_colors, height=0.50, edgecolor="#0f172a", linewidth=0.6, zorder=3)
        axes[0].set_yticks(y_pos)
        axes[0].set_yticklabels(dims["dimension"], fontsize=10, fontweight="bold")
        axes[0].set_xlabel("Population Stability Index (PSI)", fontsize=10)
        axes[0].set_title(
            f"MoM Close PSI Drift Monitor ({psi_report['prior_month']} vs {psi_report['current_month']})",
            fontweight="bold",
            fontsize=11,
            pad=10,
        )
        max_x = max(float(dims["psi"].max()), PSI_ALERT_THRESHOLD) * 1.62
        axes[0].set_xlim(0, max_x)
        for idx, (_, row) in enumerate(dims.iterrows()):
            axes[0].text(
                float(row["psi"]) + max_x * 0.025,
                idx,
                f"PSI {row['psi']:.4f} [{row['status']}]",
                va="center",
                fontsize=9,
                fontweight="bold",
                color="#0f172a",
                zorder=5,
                bbox={"facecolor": "white", "alpha": 0.92, "edgecolor": "none", "pad": 1.8},
            )
        axes[0].legend(loc="lower right", frameon=True, fontsize=8.5)
        axes[0].grid(axis="x", alpha=0.3, zorder=0)

        # Right panel: Discount-rate leakage distribution shift
        x = np.arange(len(disc_rows))
        width = 0.36
        b1 = axes[1].bar(
            x - width / 2,
            disc_rows["prior_share_pct"],
            width,
            label=f"Prior ({psi_report['prior_month']}) - Avg {psi_report['prior_avg_discount_pct']}%",
            color="#64748b",
            edgecolor="#0f172a",
            linewidth=0.5,
        )
        b2 = axes[1].bar(
            x + width / 2,
            disc_rows["current_share_pct"],
            width,
            label=f"Current ({psi_report['current_month']}) - Avg {psi_report['current_avg_discount_pct']}%",
            color="#2563eb",
            edgecolor="#0f172a",
            linewidth=0.5,
        )
        axes[1].set_xticks(x)
        axes[1].set_xticklabels(disc_rows["bucket"], fontsize=9.5)
        axes[1].set_ylabel("Share of Orders (%)", fontsize=10)
        axes[1].set_xlabel("Discount Rate Tier (Discount / Gross Value)", fontsize=10)
        axes[1].set_title(
            f"Discount Leakage Shift | Contracts: {contract_report['overall_pass_rate_pct']}% Valid "
            f"({contract_report['total_quarantined_rows']} Quarantined)",
            fontweight="bold",
            fontsize=11,
            pad=10,
        )
        top_y = max(float(disc_rows["prior_share_pct"].max()), float(disc_rows["current_share_pct"].max())) * 1.24
        axes[1].set_ylim(0, top_y)
        for bars in (b1, b2):
            for bar in bars:
                h = bar.get_height()
                axes[1].text(
                    bar.get_x() + bar.get_width() / 2,
                    h + top_y * 0.018,
                    f"{h:.1f}%",
                    ha="center",
                    va="bottom",
                    fontsize=8,
                )
        axes[1].legend(loc="upper right", frameon=True, fontsize=8.5)
        axes[1].grid(axis="y", alpha=0.3)

        plt.tight_layout(pad=1.6)
        fig.savefig(out_path, dpi=150, bbox_inches="tight")
        plt.close(fig)

    return out_path
