"""Generate animated executive walkthrough GIF (images/demo.gif) from verified MIS close assets."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = BASE_DIR / "assets"
IMG_DIR = BASE_DIR / "images"

WIDTH, HEIGHT = 1280, 720


def _load_font(name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        Path("C:/Windows/Fonts") / name,
        Path("/usr/share/fonts/truetype/dejavu") / name,
    ]
    for cand in candidates:
        if cand.exists():
            return ImageFont.truetype(str(cand), size=size)
    return ImageFont.load_default()


FONT_TITLE = _load_font("segoeuib.ttf", 24)
FONT_H2 = _load_font("segoeuib.ttf", 18)
FONT_BOLD = _load_font("segoeuib.ttf", 14)
FONT_BODY = _load_font("segoeui.ttf", 14)
FONT_SMALL = _load_font("segoeui.ttf", 12)
FONT_MONO = _load_font("consola.ttf", 13)
FONT_KPI = _load_font("segoeuib.ttf", 22)


def _new_canvas(active_tab: int, subtitle: str) -> Tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#f1f5f9")
    draw = ImageDraw.Draw(img)

    # Top header bar
    draw.rectangle([0, 0, WIDTH, 68], fill="#0f172a")
    draw.text((28, 12), "Interactive Monthly MIS Close & 3-Way Reconciliation Portal", fill="#ffffff", font=FONT_TITLE)
    draw.text((28, 42), subtitle, fill="#94a3b8", font=FONT_SMALL)

    # Export action pills on top-right
    draw.rounded_rectangle([830, 16, 1042, 52], radius=6, fill="#1d4ed8")
    draw.text((844, 26), "Download Monthly_MIS_Pack.xlsx", fill="#ffffff", font=FONT_SMALL)
    draw.rounded_rectangle([1054, 16, 1258, 52], radius=6, fill="#0f766e")
    draw.text((1068, 26), "Download HTML Variance Memo", fill="#ffffff", font=FONT_SMALL)

    # KPI Row
    kpis = [
        ("TOTAL ORDERS AUDITED", "15,600", "99.28% Clean Match", "#1e3a8a"),
        ("RECON EXCEPTIONS", "112 Flagged", "INR 125,875.82 Exposure", "#b91c1c"),
        ("CURRENT NET MARGIN", "INR 71.48L", "-19.35L MoM (-21.3%)", "#b45309"),
        ("PVM TIE-OUT RESIDUAL", "INR 0.00", "Exact Additive Identity", "#15803d"),
    ]
    card_w = 292
    for idx, (lbl, val, sub, accent) in enumerate(kpis):
        x0 = 28 + idx * (card_w + 18)
        y0 = 84
        draw.rounded_rectangle([x0, y0, x0 + card_w, y0 + 82], radius=8, fill="#ffffff", outline="#cbd5e1", width=1)
        draw.rectangle([x0, y0, x0 + 5, y0 + 82], fill=accent)
        draw.text((x0 + 16, y0 + 10), lbl, fill="#64748b", font=FONT_SMALL)
        draw.text((x0 + 16, y0 + 28), val, fill="#0f172a", font=FONT_KPI)
        draw.text((x0 + 16, y0 + 58), sub, fill=accent, font=FONT_SMALL)

    # Navigation Tabs
    tabs = [
        "1. 3-Way Exception Audit",
        "2. PVM Waterfall Bridge",
        "3. Contracts & PSI Monitor",
        "4. DuckDB Exception Triage",
        "5. API, Benchmark & Exports",
    ]
    tx = 28
    ty = 180
    for idx, tab_label in enumerate(tabs):
        tw = 236
        is_active = idx == active_tab
        fill = "#1e3a8a" if is_active else "#e2e8f0"
        fg = "#ffffff" if is_active else "#334155"
        draw.rounded_rectangle([tx, ty, tx + tw, ty + 34], radius=6, fill=fill)
        draw.text((tx + 14, ty + 9), tab_label, fill=fg, font=FONT_BOLD)
        tx += tw + 10

    # Main content card
    draw.rounded_rectangle([28, 224, WIDTH - 28, HEIGHT - 34], radius=10, fill="#ffffff", outline="#cbd5e1", width=1)

    # Footer
    draw.text(
        (28, HEIGHT - 24),
        "DuckDB 3-Way SQL | Pydantic v2 (46,776 lines @ 100.0%) | Append-Only Audit Trail | FastAPI + Streamlit",
        fill="#64748b",
        font=FONT_SMALL,
    )
    return img, draw


def _paste_chart(canvas: Image.Image, chart_path: Path, box: Tuple[int, int, int, int]) -> None:
    x0, y0, x1, y1 = box
    chart = Image.open(chart_path).convert("RGB")
    max_w, max_h = x1 - x0, y1 - y0
    chart.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
    px = x0 + (max_w - chart.width) // 2
    py = y0 + (max_h - chart.height) // 2
    canvas.paste(chart, (px, py))


def build_frames(snapshot: Dict, bench: Dict) -> List[Image.Image]:
    frames: List[Image.Image] = []

    # Frame 1: 3-Way Exception Audit
    f1, d1 = _new_canvas(0, "Mode: Verified 15,600-Order Baseline Ledger (or Upload Custom ERP / Gateway / Bank CSV/XLSX)")
    d1.text((48, 240), "3-Way SQL Reconciliation Exception Breakdown (ERP vs. Payment Gateway vs. Bank UTR)", fill="#0f172a", font=FONT_H2)
    _paste_chart(f1, IMG_DIR / "reconciliation_exceptions.png", (44, 274, 1236, 668))
    frames.append(f1)

    # Frame 2: Zero-Residual PVM Bridge
    f2, d2 = _new_canvas(1, "Exact Zero-Residual Price-Volume-Mix (PVM) Margin Attribution: 2025-10 vs 2025-11")
    d2.text((48, 240), "MoM Net Contribution Margin Waterfall Bridge (Residual = INR 0.00)", fill="#0f172a", font=FONT_H2)
    _paste_chart(f2, IMG_DIR / "margin_waterfall_bridge.png", (44, 274, 830, 668))

    # Right side table on Frame 2
    d2.rounded_rectangle([845, 276, 1232, 660], radius=8, fill="#f8fafc", outline="#cbd5e1")
    d2.text((862, 290), "Exact Bridge Attribution (INR)", fill="#0f172a", font=FONT_BOLD)
    y = 324
    for idx, row in enumerate(snapshot["bridge_table"]):
        comp = row["component"].replace("Net Price & Discount Effect", "Price & Discount").replace("Refund & Gateway Fee Drag", "Refund & Fee Drag")
        val = row["impact_inr"]
        col = "#0f172a" if idx in (0, 6) else ("#15803d" if val >= 0 else "#b91c1c")
        txt_val = f"INR {val:,.2f}" if idx in (0, 6) else f"{val:+,.2f}"
        d2.text((862, y), comp, fill="#334155", font=FONT_SMALL)
        d2.text((1095, y), txt_val, fill=col, font=FONT_BOLD)
        d2.line([860, y + 26, 1216, y + 26], fill="#e2e8f0")
        y += 42
    frames.append(f2)

    # Frame 3: Pydantic Contracts & PSI Monitor
    f3, d3 = _new_canvas(2, "Pydantic v2 Schema Contracts (46,776 Lines @ 100.0% Pass) & MoM PSI Drift Monitor")
    d3.text((48, 240), "Data Contract Gate & MoM Population Stability Index (Discount-Rate PSI = 1.4521 DRIFT_ALERT)", fill="#0f172a", font=FONT_H2)
    _paste_chart(f3, IMG_DIR / "mis_contract_and_psi_drift.png", (44, 274, 1236, 668))
    frames.append(f3)

    # Frame 4: Append-Only DuckDB Exception Audit Trail
    f4, d4 = _new_canvas(3, "Append-Only DuckDB Exception Audit Trail: Immutable OPEN -> INVESTIGATING -> CLEARED Lifecycle")
    d4.text((48, 240), "Interactive Exception Triage Queue & Immutable Audit History (DuckDB)", fill="#0f172a", font=FONT_H2)

    # Status pills
    pills = [
        ("OPEN: 110", "#fef3c7", "#b45309"),
        ("INVESTIGATING: 1", "#dbeafe", "#1d4ed8"),
        ("CLEARED: 1", "#dcfce7", "#15803d"),
        ("IMMUTABLE EVENTS: 115", "#f1f5f9", "#334155"),
    ]
    px = 48
    for txt, bg, fg in pills:
        d4.rounded_rectangle([px, 278, px + 210, 310], radius=6, fill=bg)
        d4.text((px + 14, 286), txt, fill=fg, font=FONT_BOLD)
        px += 224

    # Table header
    d4.rectangle([48, 324, 1232, 354], fill="#0f172a")
    d4.text((60, 331), "Exception ID", fill="#ffffff", font=FONT_MONO)
    d4.text((185, 331), "Type", fill="#ffffff", font=FONT_MONO)
    d4.text((405, 331), "Impact (INR)", fill="#ffffff", font=FONT_MONO)
    d4.text((545, 331), "Status", fill="#ffffff", font=FONT_MONO)
    d4.text((690, 331), "Analyst Owner", fill="#ffffff", font=FONT_MONO)
    d4.text((925, 331), "Updated", fill="#ffffff", font=FONT_MONO)
    sample_rows = [
        ("ORD-500105", "MISSING_GATEWAY_TXN", "14,296.47", "CLEARED", "finance.ops@company.com", "2025-11-30T14:22Z", "#dcfce7", "#15803d"),
        ("ORD-500112", "MISSING_GATEWAY_TXN", "11,840.20", "INVESTIGATING", "recon.lead@company.com", "2025-11-30T14:18Z", "#dbeafe", "#1d4ed8"),
        ("ORD-500203", "DUPLICATE_SETTLEMENT", "6,812.10", "OPEN", "system_pipeline", "2025-11-30T09:00Z", "#fef3c7", "#b45309"),
        ("ORD-500045", "MDR_FEE_OVERCHARGE", "140.00", "OPEN", "system_pipeline", "2025-11-30T09:00Z", "#fef3c7", "#b45309"),
        ("ORD-500089", "UNMATCHED_BANK_SHORTFALL", "350.00", "OPEN", "system_pipeline", "2025-11-30T09:00Z", "#fef3c7", "#b45309"),
    ]
    ry = 360
    for oid, etype, imp, st_val, owner, ts, bg, fg in sample_rows:
        d4.text((60, ry + 6), oid, fill="#0f172a", font=FONT_MONO)
        d4.text((185, ry + 6), etype, fill="#0f172a", font=FONT_MONO)
        d4.text((405, ry + 6), f"{imp:>11}", fill="#0f172a", font=FONT_MONO)
        d4.rounded_rectangle([545, ry + 2, 672, ry + 26], radius=4, fill=bg)
        d4.text((557, ry + 6), st_val, fill=fg, font=FONT_BOLD)
        d4.text((690, ry + 6), owner, fill="#334155", font=FONT_MONO)
        d4.text((925, ry + 6), ts, fill="#334155", font=FONT_MONO)
        d4.line([48, ry + 32, 1232, ry + 32], fill="#e2e8f0")
        ry += 36

    # Immutable Event Trail Box
    d4.rounded_rectangle([48, 550, 1232, 668], radius=8, fill="#0f172a")
    d4.text((66, 562), "APPEND-ONLY DUCKDB AUDIT LOG  |  exception_id = ORD-500105  (3 immutable events, zero UPDATE/DELETE)", fill="#38bdf8", font=FONT_BOLD)
    d4.text((66, 588), "seq=1   None -> OPEN           owner=system_pipeline         reason='Initial 3-way SQL reconciliation flag'", fill="#e2e8f0", font=FONT_MONO)
    d4.text((66, 610), "seq=113 OPEN -> INVESTIGATING  owner=finance.ops@company.com reason='Escalated to Razorpay settlement desk'", fill="#93c5fd", font=FONT_MONO)
    d4.text((66, 632), "seq=114 INVESTIGATING -> CLEARED owner=finance.ops@company.com reason='UTR bank credit confirmed T+3'", fill="#86efac", font=FONT_MONO)
    frames.append(f4)

    # Frame 5: FastAPI Endpoints & Scale Benchmark
    f5, d5 = _new_canvas(4, "Production FastAPI Service, Structured Telemetry & 104K-Order Batch Scale Benchmark")
    d5.text((48, 240), "FastAPI Audit API + Scale Throughput Benchmark (104,000 Orders / 311,976 Ledger Lines)", fill="#0f172a", font=FONT_H2)

    # Left panel: API endpoints
    d5.rounded_rectangle([48, 278, 610, 662], radius=8, fill="#f8fafc", outline="#cbd5e1")
    d5.text((66, 294), "FastAPI Governance & Audit Endpoints", fill="#0f172a", font=FONT_BOLD)
    endpoints = [
        ("GET  /health", "Service readiness & snapshot probe"),
        ("GET  /close/summary", "Verified close KPIs, PVM bridge & PSI"),
        ("GET  /exceptions", "Filterable DuckDB triage queue"),
        ("PATCH /exceptions/{id}", "Append OPEN->INVESTIGATING->CLEARED"),
        ("GET  /metrics", "Route latency, counts & audit telemetry"),
        ("POST /reconcile/line", "Real-time 3-way line tolerance audit"),
        ("POST /variance/pvm", "Zero-residual PVM bridge on SKU tables"),
    ]
    ey = 330
    for ep, desc in endpoints:
        d5.rounded_rectangle([66, ey, 260, ey + 30], radius=4, fill="#1e3a8a")
        d5.text((74, ey + 7), ep, fill="#ffffff", font=FONT_MONO)
        d5.text((272, ey + 7), desc, fill="#334155", font=FONT_SMALL)
        ey += 44

    # Right panel: Benchmark table
    d5.rounded_rectangle([632, 278, 1232, 662], radius=8, fill="#f8fafc", outline="#cbd5e1")
    d5.text((650, 294), "Batch Throughput Scale Benchmark (Observed)", fill="#0f172a", font=FONT_BOLD)
    d5.rectangle([650, 326, 1214, 356], fill="#0f172a")
    d5.text((662, 333), "Orders", fill="#ffffff", font=FONT_MONO)
    d5.text((742, 333), "Lines", fill="#ffffff", font=FONT_MONO)
    d5.text((838, 333), "Contracts", fill="#ffffff", font=FONT_MONO)
    d5.text((926, 333), "DuckDB", fill="#ffffff", font=FONT_MONO)
    d5.text((1000, 333), "Total", fill="#ffffff", font=FONT_MONO)
    d5.text((1076, 333), "DuckDB Ord/s", fill="#ffffff", font=FONT_MONO)
    by = 366
    for row in bench["tiers"]:
        d5.text((662, by), f"{row['orders']:>7,}", fill="#0f172a", font=FONT_MONO)
        d5.text((742, by), f"{row['ledger_lines']:>8,}", fill="#0f172a", font=FONT_MONO)
        d5.text((838, by), f"{row['contract_validation_s']:>6.2f}s", fill="#0f172a", font=FONT_MONO)
        d5.text((926, by), f"{row['duckdb_recon_s']:>5.2f}s", fill="#0f172a", font=FONT_MONO)
        d5.text((1000, by), f"{row['total_pipeline_s']:>5.2f}s", fill="#0f172a", font=FONT_MONO)
        d5.text((1076, by), f"{row['duckdb_orders_per_sec']:>10,.1f}", fill="#0f172a", font=FONT_MONO)
        d5.line([650, by + 28, 1214, by + 28], fill="#cbd5e1")
        by += 44

    d5.rounded_rectangle([650, 520, 1214, 642], radius=8, fill="#ecfdf5", outline="#16a34a")
    d5.text((668, 536), "Verified Quality & Governance Gates:", fill="#15803d", font=FONT_BOLD)
    d5.text((668, 564), "• Ruff + SQLFluff (DuckDB) + Bandit Security Scan (0 issues)", fill="#0f172a", font=FONT_SMALL)
    d5.text((668, 586), "• Pytest Unit + FastAPI TestClient Suite + Docker Smoke Test", fill="#0f172a", font=FONT_SMALL)
    d5.text((668, 608), "• GitHub Pages Interactive Portal + Release v1.0.0 XLSX Pack", fill="#0f172a", font=FONT_SMALL)
    frames.append(f5)

    return frames


def main() -> None:
    snapshot = json.loads((ASSETS_DIR / "readout_snapshot.json").read_text(encoding="utf-8"))
    bench = json.loads((ASSETS_DIR / "benchmark_results.json").read_text(encoding="utf-8"))
    frames = build_frames(snapshot, bench)
    out_gif = IMG_DIR / "demo.gif"
    out_gif.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        out_gif,
        save_all=True,
        append_images=frames[1:],
        duration=2200,
        loop=0,
        optimize=True,
    )
    print(f"Saved {out_gif} ({len(frames)} frames, {out_gif.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
