"""Generate formatted multi-tab Executive Monthly MIS Pack workbook (openpyxl)."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pandas as pd
from openpyxl.styles import Font, PatternFill


def write_formatted_mis_workbook(
    out_path: Path,
    monthly_pnl: pd.DataFrame,
    bridge_df: pd.DataFrame,
    exception_summary: pd.DataFrame,
    reconciliation_df: pd.DataFrame,
) -> Path:
    """Export 4 executive-ready, auto-width formatted worksheets into one Excel pack."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    exec_kpi = (
        monthly_pnl.groupby("month", as_index=False)[
            ["orders", "total_units", "gross_revenue_inr", "discount_inr", "net_revenue_inr", "cogs_inr", "refund_cost_inr", "gateway_fee_inr", "net_contribution_margin_inr"]
        ]
        .sum()
    )
    exceptions_only = (
        reconciliation_df[reconciliation_df["exception_type"] != "RECONCILED_OK"]
        .sort_values("rupee_impact_inr", ascending=False)
        .head(500)
    )

    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        exec_kpi.to_excel(writer, sheet_name="Executive_Monthly_KPI", index=False)
        bridge_df.to_excel(writer, sheet_name="Margin_Waterfall_Bridge", index=False)
        exception_summary.to_excel(writer, sheet_name="Exception_Summary", index=False)
        exceptions_only.to_excel(writer, sheet_name="Exception_Triage_Queue", index=False)

    wb = openpyxl.load_workbook(out_path)
    header_fill = PatternFill("solid", fgColor="0F172A")
    header_font = Font(bold=True, color="FFFFFF")
    for name in wb.sheetnames:
        ws = wb[name]
        ws.freeze_panes = "A2"
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
        for col in ws.columns:
            max_len = max(len(str(c.value or "")) for c in col)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 30)
    wb.save(out_path)
    return out_path
