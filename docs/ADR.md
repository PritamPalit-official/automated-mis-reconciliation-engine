# Architecture Decision Records (ADR)

## ADR-001: 3-Way Reconciliation Matching Precedence & Tolerance Bounds

### Context
Month-end MIS close reconciles three independent operational ledgers:
1. `orders_erp` (order capture, discounts, GST, COGS, refunds)
2. `payment_gateway` (gateway capture, Merchant Discount Rate fees, gateway refunds)
3. `bank_statement` (UTR bank settlement credits)

Minor rounding differences arise across payment processors, tax engines, and bank settlement batches. Without explicit tolerance bounds and deterministic rule precedence, finance operations teams are flooded with false-positive alerts or double-count overlapping anomalies.

### Decision
Apply deterministic, single-assignment precedence in `sql/reconcile.sql` with explicit financial tolerance bounds defined in `mis/config.py`:

| Parameter / Exception Rule | Threshold / Precedence | Financial Governance Rationale |
| :--- | :--- | :--- |
| `MISSING_GATEWAY_TXN` | `gw_txn_count = 0` | Order billed in ERP has zero gateway capture; full net invoice exposure (`billed_total_inr - refund_amount_inr`). |
| `DUPLICATE_SETTLEMENT` | `gw_txn_count > 1` | Multiple gateway captures for one `order_id`; exposure is `ABS(gw_gross_captured_inr - billed_total_inr)`. |
| `GST_CALC_MISMATCH` | `ABS(gst_amount_inr - expected_gst_inr) > INR 2.00` | Allows `<= INR 2.00` line-level tax rounding while flagging posting drift pre-GST filing. |
| `MDR_FEE_OVERCHARGE` | `(gw_mdr_fee_inr - expected_mdr_fee_inr) > INR 5.00` | Contracted MDR is `0.0%` for UPI and `2.0%` for Card/NetBanking; flags overcharges beyond `INR 5.00`. |
| `UNMATCHED_BANK_SHORTFALL` | `ABS(bank_credited_inr - gw_net_gateway_inr) > INR 1.00` | Allows `<= INR 1.00` bank settlement rounding; flags short-credits or uncollected payouts. |
| `SETTLEMENT_TIMING_LAG` | `DATE_DIFF('day', order_date, bank_credit_date) > 2` | Enforces `T+2` settlement SLA; flags treasury cash-flow lag with `INR 0.00` principal exposure. |

### Consequences
- Every order maps to exactly one primary audit status (`RECONCILED_OK` or one of the 6 exception classes), preventing double-counting in `total_rupee_exposure_inr`.
- Real-time line-level API checks (`POST /reconcile/line`) use parameterized `tolerance_inr` (default `INR 1.00`) to classify arbitrary triples into `MATCHED`, `TIMING_DIFF`, or `EXCEPTION`.

---

## ADR-002: Zero-Residual Additive Price-Volume-Mix (PVM) Attribution Math

### Context
Executives require an exact, auditable decomposition of Month-over-Month net contribution margin change ($\Delta M = M_1 - M_0$) without unexplained "plug" or residual terms.

### Decision
Implement an exact additive Laspeyres/Paasche-consistent PVM + Cost-Drag identity in `mis/variance.py`:

Let $q_{0,i}, q_{1,i}$ be units sold for SKU/category $i$ in Prior ($0$) and Current ($1$) periods, with totals $Q_0 = \sum_i q_{0,i}$ and $Q_1 = \sum_i q_{1,i}$.
Define period unit economics for item $i$:
- Realized net price per unit: $p_{t,i} = \text{Net Revenue}_{t,i} / q_{t,i}$
- Unit COGS: $c_{t,i} = \text{COGS}_{t,i} / q_{t,i}$
- Unit operational drag (refunds + gateway/ops fees): $o_{t,i} = (\text{Refund}_{t,i} + \text{Gateway Fee}_{t,i}) / q_{t,i}$
- Unit contribution margin: $m_{t,i} = p_{t,i} - c_{t,i} - o_{t,i}$
- Prior blended margin per unit: $\bar{m}_0 = M_0 / Q_0 = \sum_i s_{0,i} m_{0,i}$, where $s_{t,i} = q_{t,i} / Q_t$.

The five bridge components are:
1. **Volume Growth Effect:** $\Delta_{\text{vol}} = (Q_1 - Q_0)\,\bar{m}_0$
2. **Category / SKU Mix Shift:** $\Delta_{\text{mix}} = Q_1 \sum_i (s_{1,i} - s_{0,i})(m_{0,i} - \bar{m}_0)$
3. **Net Price & Discount Effect:** $\Delta_{\text{price}} = \sum_i q_{1,i}(p_{1,i} - p_{0,i})$
4. **COGS Inflation Drag:** $\Delta_{\text{cogs}} = -\sum_i q_{1,i}(c_{1,i} - c_{0,i})$
5. **Refund & Gateway Fee Drag:** $\Delta_{\text{ops}} = -\sum_i q_{1,i}(o_{1,i} - o_{0,i})$

### Proof of Zero Residual
Because $\sum_i s_{0,i}(m_{0,i} - \bar{m}_0) = \bar{m}_0 - \bar{m}_0 = 0$ and $\sum_i s_{1,i}\bar{m}_0 = \bar{m}_0$:
$$\Delta_{\text{vol}} + \Delta_{\text{mix}} = (Q_1 - Q_0)\bar{m}_0 + Q_1\sum_i s_{1,i}m_{0,i} - Q_1\bar{m}_0 = \sum_i q_{1,i} m_{0,i} - M_0$$
Adding the three rate/cost effects gives:
$$\Delta_{\text{price}} + \Delta_{\text{cogs}} + \Delta_{\text{ops}} = \sum_i q_{1,i}(m_{1,i} - m_{0,i}) = M_1 - \sum_i q_{1,i}m_{0,i}$$
Summing all five components cancels $\sum_i q_{1,i}m_{0,i}$ identically:
$$\Delta_{\text{vol}} + \Delta_{\text{mix}} + \Delta_{\text{price}} + \Delta_{\text{cogs}} + \Delta_{\text{ops}} \equiv M_1 - M_0$$
Thus `residual_inr = 0.00` by algebraic identity (verified in unit tests and `POST /variance/pvm` within floating-point rounding `<= INR 0.10`).

---

## ADR-003: Pydantic v2 Ledger Contracts & MoM PSI Drift Governance

### Decision
1. **Strict Ingestion Contracts (`mis/contracts.py`):** Incoming rows across `orders_erp`, `payment_gateway`, and `bank_statement` are validated via Pydantic v2 models (`ERPLedgerLine`, `GatewayLedgerLine`, `BankLedgerLine`, and canonical `LedgerLineContract`) enforcing non-empty `order_id`, non-negative monetary values (`amount >= 0`, allowing bounded MDR chargebacks only on ERP-verified refunded orders), `currency == 'INR'`, and valid ISO dates. Malformed records are isolated into a quarantine log rather than silently corrupting DuckDB aggregations.
2. **MoM PSI Drift Monitor:** Computes Population Stability Index ($\text{PSI} = \sum (c_i - p_i)\ln(c_i / p_i)$ with `1e-6` smoothing) across **Exception Categories**, **Payment Channels**, and **Discount-Rate Leakage** tiers (`0-5%`, `5-10%`, `10-15%`, `15-20%`, `20%+`).
   - `PSI < 0.10`: `STABLE`
   - `0.10 <= PSI < 0.25`: `MODERATE_SHIFT`
   - `PSI >= 0.25`: `DRIFT_ALERT` (triggers promotional/margin leakage audit)
