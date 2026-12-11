"""Configuration constants for the 3-Way MIS Reconciliation & Margin Bridge Engine."""

SEED: int = 42
N_ORDERS_PER_MONTH: int = 7_500
PRIOR_MONTH: str = "2025-10"
CURRENT_MONTH: str = "2025-11"

CONTRACTED_MDR_RATE: float = 0.020
SETTLEMENT_SLA_DAYS: int = 2
AMOUNT_TOLERANCE_INR: float = 1.0
FEE_TOLERANCE_INR: float = 5.0
GST_TOLERANCE_INR: float = 2.0

REGIONS = ("West", "South", "North", "East")
CATEGORIES = ("Electronics", "Fashion", "Home & Living", "Beauty & Personal Care")
PAYMENT_METHODS = ("UPI", "Credit Card", "Debit Card", "NetBanking")
