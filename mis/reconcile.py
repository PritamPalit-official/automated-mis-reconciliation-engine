"""DuckDB 3-way reconciliation execution engine."""

from __future__ import annotations

from pathlib import Path
from typing import Dict

import duckdb
import pandas as pd

SQL_PATH = Path(__file__).resolve().parent.parent / "sql" / "reconcile.sql"


def run_three_way_reconciliation(
    ledgers: Dict[str, pd.DataFrame],
    db_path: str = ":memory:",
    sql_path: Path = SQL_PATH,
) -> Dict[str, pd.DataFrame]:
    """Load ledgers into DuckDB, execute reconciliation views, and return materialized tables."""
    con = duckdb.connect(db_path)
    for name, df in ledgers.items():
        con.register(f"df_{name}", df)
        con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM df_{name}")
        con.unregister(f"df_{name}")

    con.execute(Path(sql_path).read_text(encoding="utf-8"))
    results = {
        "reconciliation": con.execute("SELECT * FROM v_three_way_reconciliation").df(),
        "exception_summary": con.execute("SELECT * FROM v_exception_summary").df(),
        "monthly_pnl": con.execute("SELECT * FROM v_monthly_category_pnl").df(),
    }
    con.close()
    return results
