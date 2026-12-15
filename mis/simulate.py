"""Generate 2-month ERP, Payment Gateway, and Bank ledgers with 6 planted reconciliation exceptions."""

from __future__ import annotations

from typing import Dict

import numpy as np
import pandas as pd

from mis.config import (
    CATEGORIES,
    CONTRACTED_MDR_RATE,
    CURRENT_MONTH,
    N_ORDERS_PER_MONTH,
    PAYMENT_METHODS,
    PRIOR_MONTH,
    REGIONS,
    SEED,
)


def generate_three_way_ledgers(
    n_per_month: int = N_ORDERS_PER_MONTH,
    seed: int = SEED,
) -> Dict[str, pd.DataFrame]:
    """Generate orders_erp, payment_gateway, and bank_statement DataFrames."""
    rng = np.random.default_rng(seed)

    cat_unit_price = {"Electronics": 4200.0, "Fashion": 1450.0, "Home & Living": 2100.0, "Beauty & Personal Care": 890.0}
    cat_cogs_ratio = {"Electronics": 0.74, "Fashion": 0.46, "Home & Living": 0.56, "Beauty & Personal Care": 0.38}
    cat_gst = {"Electronics": 0.18, "Fashion": 0.12, "Home & Living": 0.18, "Beauty & Personal Care": 0.18}

    erp_rows = []
    gw_rows = []
    bank_rows = []

    order_seq = 500_001
    for month_str, cat_probs, disc_mean, cogs_mult, refund_rate in (
        (PRIOR_MONTH, [0.22, 0.34, 0.24, 0.20], 0.08, 1.00, 0.025),
        # Current month shifts mix toward lower-margin Electronics + deeper promo discounting + higher COGS pressure
        (CURRENT_MONTH, [0.31, 0.27, 0.24, 0.18], 0.12, 1.03, 0.032),
    ):
        month_start = pd.Timestamp(f"{month_str}-01")
        n = int(n_per_month * (1.08 if month_str == CURRENT_MONTH else 1.0))
        cats = rng.choice(CATEGORIES, size=n, p=cat_probs)
        regs = rng.choice(REGIONS, size=n, p=[0.35, 0.30, 0.22, 0.13])
        pms = rng.choice(PAYMENT_METHODS, size=n, p=[0.46, 0.28, 0.16, 0.10])
        days = rng.integers(0, 28, size=n)
        units = rng.integers(1, 4, size=n)

        for idx in range(n):
            oid = f"ORD-{order_seq}"
            order_seq += 1
            cat = cats[idx]
            reg = regs[idx]
            pm = pms[idx]
            odate = month_start + pd.Timedelta(days=int(days[idx]))
            u = int(units[idx])

            base_price = cat_unit_price[cat] * float(rng.uniform(0.88, 1.14))
            gross_val = round(u * base_price, 2)
            disc_pct = float(np.clip(rng.normal(disc_mean, 0.03), 0.0, 0.35))
            disc_inr = round(gross_val * disc_pct, 2)
            net_inv = round(gross_val - disc_inr, 2)
            gst_r = cat_gst[cat]
            gst_amt = round(net_inv * gst_r, 2)
            billed = round(net_inv + gst_amt, 2)
            cogs = round(gross_val * cat_cogs_ratio[cat] * cogs_mult, 2)

            is_refund = int(rng.random() < refund_rate)
            refund_amt = billed if is_refund else 0.0

            erp_rows.append(
                {
                    "order_id": oid,
                    "order_date": odate.strftime("%Y-%m-%d"),
                    "month": month_str,
                    "region": reg,
                    "category": cat,
                    "payment_method": pm,
                    "units": u,
                    "gross_value_inr": gross_val,
                    "discount_inr": disc_inr,
                    "net_invoice_inr": net_inv,
                    "gst_rate": gst_r,
                    "gst_amount_inr": gst_amt,
                    "billed_total_inr": billed,
                    "cogs_inr": cogs,
                    "refund_flag": is_refund,
                    "refund_amount_inr": refund_amt,
                }
            )

            # Default clean gateway + bank records
            mdr_rate = 0.0 if pm == "UPI" else CONTRACTED_MDR_RATE
            mdr_fee = round(billed * mdr_rate, 2)
            net_gw = round(billed - mdr_fee - refund_amt, 2)
            settle_lag = 1 if pm == "UPI" else 2
            sdate = (odate + pd.Timedelta(days=settle_lag)).strftime("%Y-%m-%d")

            gw_rows.append(
                {
                    "gateway_txn_id": f"GW-{order_seq}",
                    "order_id": oid,
                    "txn_date": odate.strftime("%Y-%m-%d"),
                    "settlement_date": sdate,
                    "gross_captured_inr": billed,
                    "mdr_fee_inr": mdr_fee,
                    "net_gateway_inr": net_gw,
                    "gateway_refund_inr": refund_amt,
                }
            )
            bank_rows.append(
                {
                    "utr_ref": f"UTR-{order_seq}",
                    "order_id": oid,
                    "bank_credit_date": sdate,
                    "credited_amount_inr": net_gw,
                }
            )

    erp_df = pd.DataFrame(erp_rows)
    gw_df = pd.DataFrame(gw_rows)
    bank_df = pd.DataFrame(bank_rows)

    # Inject 6 realistic reconciliation exception types cleanly on deterministic slices
    # 1. MISSING_GATEWAY_TXN (drop 18 orders from gateway & bank)
    drop_oids = set(erp_df.iloc[100:118]["order_id"])
    gw_df = gw_df[~gw_df["order_id"].isin(drop_oids)].reset_index(drop=True)
    bank_df = bank_df[~bank_df["order_id"].isin(drop_oids)].reset_index(drop=True)

    # 2. DUPLICATE_SETTLEMENT (duplicate 12 gateway rows)
    dup_gw = gw_df.iloc[200:212].copy()
    dup_gw["gateway_txn_id"] = dup_gw["gateway_txn_id"] + "-DUP"
    gw_df = pd.concat([gw_df, dup_gw], ignore_index=True)

    # 3. MDR_FEE_OVERCHARGE (bump mdr_fee on 25 non-UPI orders by +Rs 140)
    over_idx = gw_df[gw_df["mdr_fee_inr"] > 0].index[:25]
    gw_df.loc[over_idx, "mdr_fee_inr"] = (gw_df.loc[over_idx, "mdr_fee_inr"] + 140.0).round(2)

    # 4. UNMATCHED_BANK_SHORTFALL (short-credit 20 bank records by Rs 350)
    short_idx = bank_df[bank_df["credited_amount_inr"] > 500].index[:20]
    bank_df.loc[short_idx, "credited_amount_inr"] = (bank_df.loc[short_idx, "credited_amount_inr"] - 350.0).round(2)

    # 5. SETTLEMENT_TIMING_LAG (delay bank credit by 5 days on 30 orders)
    lag_idx = bank_df.index[400:430]
    bank_df.loc[lag_idx, "bank_credit_date"] = (
        pd.to_datetime(bank_df.loc[lag_idx, "bank_credit_date"]) + pd.Timedelta(days=5)
    ).dt.strftime("%Y-%m-%d")

    # 6. GST_CALC_MISMATCH (corrupt gst_amount_inr on 15 ERP rows by +Rs 220)
    gst_idx = erp_df.index[500:515]
    erp_df.loc[gst_idx, "gst_amount_inr"] = (erp_df.loc[gst_idx, "gst_amount_inr"] + 220.0).round(2)

    return {
        "orders_erp": erp_df,
        "payment_gateway": gw_df,
        "bank_statement": bank_df,
    }
