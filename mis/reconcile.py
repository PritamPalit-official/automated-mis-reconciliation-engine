"""DuckDB 3-way reconciliation execution engine."""

from __future__ import annotations

from pathlib import Path
from typing import Dict

import duckdb
import pandas as pd

SQL_PATH = Path(__file__).resolve().parent.parent / "sql" / "reconcile.sql"

_TABLE_LOAD_SQL: Dict[str, str] = {
    "orders_erp": "CREATE OR REPLACE TABLE orders_erp AS SELECT * FROM df_orders_erp",
    "payment_gateway": "CREATE OR REPLACE TABLE payment_gateway AS SELECT * FROM df_payment_gateway",
    "bank_statement": "CREATE OR REPLACE TABLE bank_statement AS SELECT * FROM df_bank_statement",
}


def run_three_way_reconciliation(
    ledgers: Dict[str, pd.DataFrame],
    db_path: str = ":memory:",
    sql_path: Path = SQL_PATH,
) -> Dict[str, pd.DataFrame]:
    """Load ledgers into DuckDB, execute reconciliation views, and return materialized tables."""
    con = duckdb.connect(db_path)
    try:
        for name, df in ledgers.items():
            if name not in _TABLE_LOAD_SQL:
                raise ValueError(f"Unsupported ledger table name: {name}")
            view_name = f"df_{name}"
            con.register(view_name, df)
            con.execute(_TABLE_LOAD_SQL[name])
            con.unregister(view_name)

        con.execute(Path(sql_path).read_text(encoding="utf-8"))
        results = {
            "reconciliation": con.execute("SELECT * FROM v_three_way_reconciliation").df(),
            "exception_summary": con.execute("SELECT * FROM v_exception_summary").df(),
            "monthly_pnl": con.execute("SELECT * FROM v_monthly_category_pnl").df(),
        }
    finally:
        con.close()
    return results
