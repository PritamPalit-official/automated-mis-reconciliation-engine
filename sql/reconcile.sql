-- 3-Way Financial & Operations Reconciliation SQL Views (DuckDB)

CREATE OR REPLACE VIEW v_gateway_agg AS
SELECT
    order_id,
    COUNT(*) AS gw_txn_count,
    MIN(settlement_date) AS gw_settlement_date,
    SUM(gross_captured_inr) AS gw_gross_captured_inr,
    SUM(mdr_fee_inr) AS gw_mdr_fee_inr,
    SUM(net_gateway_inr) AS gw_net_gateway_inr,
    SUM(gateway_refund_inr) AS gw_refund_inr
FROM payment_gateway
GROUP BY order_id;


CREATE OR REPLACE VIEW v_bank_agg AS
SELECT
    order_id,
    COUNT(*) AS bank_credit_count,
    MAX(bank_credit_date) AS bank_credit_date,
    SUM(credited_amount_inr) AS bank_credited_inr
FROM bank_statement
GROUP BY order_id;


CREATE OR REPLACE VIEW v_three_way_reconciliation AS
WITH joined AS (
    SELECT
        e.order_id,
        CAST(e.order_date AS DATE) AS order_date,
        e.month,
        e.region,
        e.category,
        e.payment_method,
        e.billed_total_inr,
        e.net_invoice_inr,
        e.gst_rate,
        e.gst_amount_inr,
        ROUND(e.net_invoice_inr * e.gst_rate, 2) AS expected_gst_inr,
        e.refund_amount_inr,
        COALESCE(g.gw_txn_count, 0) AS gw_txn_count,
        COALESCE(g.gw_gross_captured_inr, 0.0) AS gw_gross_captured_inr,
        COALESCE(g.gw_mdr_fee_inr, 0.0) AS gw_mdr_fee_inr,
        ROUND(
            CASE WHEN e.payment_method = 'UPI' THEN 0.0 ELSE e.billed_total_inr * 0.020 END,
            2
        ) AS expected_mdr_fee_inr,
        COALESCE(g.gw_net_gateway_inr, 0.0) AS gw_net_gateway_inr,
        COALESCE(b.bank_credit_count, 0) AS bank_credit_count,
        CAST(b.bank_credit_date AS DATE) AS bank_credit_date,
        COALESCE(b.bank_credited_inr, 0.0) AS bank_credited_inr
    FROM orders_erp e
    LEFT JOIN v_gateway_agg g ON e.order_id = g.order_id
    LEFT JOIN v_bank_agg b ON e.order_id = b.order_id
)
SELECT
    *,
    CASE
        WHEN bank_credit_date IS NOT NULL THEN date_diff('day', order_date, bank_credit_date)
        ELSE NULL
    END AS settlement_lag_days,
    CASE
        WHEN gw_txn_count = 0 THEN 'MISSING_GATEWAY_TXN'
        WHEN gw_txn_count > 1 THEN 'DUPLICATE_SETTLEMENT'
        WHEN ABS(gst_amount_inr - expected_gst_inr) > 2.0 THEN 'GST_CALC_MISMATCH'
        WHEN (gw_mdr_fee_inr - expected_mdr_fee_inr) > 5.0 THEN 'MDR_FEE_OVERCHARGE'
        WHEN ABS(bank_credited_inr - gw_net_gateway_inr) > 1.0 THEN 'UNMATCHED_BANK_SHORTFALL'
        WHEN date_diff('day', order_date, bank_credit_date) > 2 THEN 'SETTLEMENT_TIMING_LAG'
        ELSE 'RECONCILED_OK'
    END AS exception_type,
    CASE
        WHEN gw_txn_count = 0 THEN billed_total_inr - refund_amount_inr
        WHEN gw_txn_count > 1 THEN ABS(gw_gross_captured_inr - billed_total_inr)
        WHEN ABS(gst_amount_inr - expected_gst_inr) > 2.0 THEN ABS(gst_amount_inr - expected_gst_inr)
        WHEN (gw_mdr_fee_inr - expected_mdr_fee_inr) > 5.0 THEN (gw_mdr_fee_inr - expected_mdr_fee_inr)
        WHEN ABS(bank_credited_inr - gw_net_gateway_inr) > 1.0 THEN ABS(gw_net_gateway_inr - bank_credited_inr)
        ELSE 0.0
    END AS rupee_impact_inr
FROM joined;


CREATE OR REPLACE VIEW v_exception_summary AS
SELECT
    exception_type,
    COUNT(*) AS order_count,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 3) AS share_pct,
    ROUND(SUM(rupee_impact_inr), 2) AS total_rupee_impact_inr
FROM v_three_way_reconciliation
GROUP BY exception_type
ORDER BY total_rupee_impact_inr DESC, order_count DESC;


CREATE OR REPLACE VIEW v_monthly_category_pnl AS
SELECT
    e.month,
    e.category,
    COUNT(*) AS orders,
    SUM(e.units) AS total_units,
    ROUND(SUM(e.gross_value_inr), 2) AS gross_revenue_inr,
    ROUND(SUM(e.discount_inr), 2) AS discount_inr,
    ROUND(SUM(e.net_invoice_inr), 2) AS net_revenue_inr,
    ROUND(SUM(e.cogs_inr), 2) AS cogs_inr,
    ROUND(SUM(e.refund_amount_inr), 2) AS refund_cost_inr,
    ROUND(SUM(COALESCE(g.gw_mdr_fee_inr, 0.0)), 2) AS gateway_fee_inr,
    ROUND(
        SUM(e.net_invoice_inr) - SUM(e.cogs_inr) - SUM(e.refund_amount_inr) - SUM(COALESCE(g.gw_mdr_fee_inr, 0.0)),
        2
    ) AS net_contribution_margin_inr
FROM orders_erp e
LEFT JOIN v_gateway_agg g ON e.order_id = g.order_id
GROUP BY e.month, e.category
ORDER BY e.month, e.category;
