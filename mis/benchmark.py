"""Batch Throughput Scale Benchmark for 3-Way Contracts, DuckDB SQL Recon & PVM Bridge."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Sequence

from mis.contracts import compute_mis_psi_monitor, validate_three_way_ledgers
from mis.reconcile import run_three_way_reconciliation
from mis.simulate import generate_three_way_ledgers
from mis.variance import compute_margin_bridge

DEFAULT_N_PER_MONTH_TIERS: tuple[int, ...] = (7_500, 25_000, 50_000)
DEFAULT_OUTPUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "benchmark_results.json"


def benchmark_batch_tier(n_per_month: int, seed: int = 42) -> Dict[str, Any]:
    """Benchmark contracts, DuckDB 3-way reconciliation, PVM bridge, and PSI on one scale tier."""
    raw_ledgers = generate_three_way_ledgers(n_per_month=n_per_month, seed=seed)
    total_lines = sum(len(df) for df in raw_ledgers.values())
    total_orders = int(len(raw_ledgers["orders_erp"]))

    t0 = time.perf_counter()
    validation = validate_three_way_ledgers(raw_ledgers)
    t_contracts = time.perf_counter() - t0

    t1 = time.perf_counter()
    res = run_three_way_reconciliation(validation["clean_ledgers"])
    t_recon = time.perf_counter() - t1

    t2 = time.perf_counter()
    bridge = compute_margin_bridge(res["monthly_pnl"])
    psi = compute_mis_psi_monitor(res["reconciliation"], validation["clean_ledgers"]["orders_erp"])
    t_analytics = time.perf_counter() - t2

    total_s = t_contracts + t_recon + t_analytics
    orders_per_sec = round(total_orders / total_s, 1) if total_s > 0 else 0.0
    lines_per_sec = round(total_lines / total_s, 1) if total_s > 0 else 0.0
    recon_orders_per_sec = round(total_orders / t_recon, 1) if t_recon > 0 else 0.0

    return {
        "n_per_month": n_per_month,
        "orders": total_orders,
        "ledger_lines": total_lines,
        "contract_validation_s": round(t_contracts, 4),
        "duckdb_recon_s": round(t_recon, 4),
        "pvm_and_psi_s": round(t_analytics, 4),
        "total_pipeline_s": round(total_s, 4),
        "orders_per_sec": orders_per_sec,
        "ledger_lines_per_sec": lines_per_sec,
        "duckdb_orders_per_sec": recon_orders_per_sec,
        "pvm_residual_inr": float(bridge["residual_inr"]),
        "max_psi": float(psi["max_psi"]),
    }


def run_scale_benchmark(
    n_per_month_tiers: Sequence[int] = DEFAULT_N_PER_MONTH_TIERS,
    seed: int = 42,
    output_path: Path | None = DEFAULT_OUTPUT_PATH,
) -> Dict[str, Any]:
    """Run scale benchmarks across multiple batch tiers and optionally persist JSON results."""
    tiers: List[Dict[str, Any]] = [benchmark_batch_tier(n, seed=seed) for n in n_per_month_tiers]
    payload: Dict[str, Any] = {
        "tiers": tiers,
        "peak_orders": max((t["orders"] for t in tiers), default=0),
        "peak_ledger_lines": max((t["ledger_lines"] for t in tiers), default=0),
        "peak_orders_per_sec": max((t["orders_per_sec"] for t in tiers), default=0.0),
        "peak_duckdb_orders_per_sec": max((t["duckdb_orders_per_sec"] for t in tiers), default=0.0),
    }
    if output_path is not None:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="MIS Reconciliation Batch Throughput Scale Benchmark")
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Run lighter benchmark tiers suitable for fast CI smoke validation.",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="Do not overwrite assets/benchmark_results.json.",
    )
    args = parser.parse_args(argv)
    tiers = (2_500, 7_500) if args.quick else DEFAULT_N_PER_MONTH_TIERS
    out_path = None if (args.quick or args.no_write) else DEFAULT_OUTPUT_PATH
    result = run_scale_benchmark(tiers, output_path=out_path)

    print("Batch Throughput Scale Benchmark:")
    print(
        f"{'Orders':>10} | {'Lines':>10} | {'Contracts(s)':>12} | {'DuckDB(s)':>10} | "
        f"{'Total(s)':>9} | {'Lines/sec':>11} | {'DuckDB Ord/s':>12}"
    )
    for row in result["tiers"]:
        print(
            f"{row['orders']:>10,} | {row['ledger_lines']:>10,} | "
            f"{row['contract_validation_s']:>12.4f} | {row['duckdb_recon_s']:>10.4f} | "
            f"{row['total_pipeline_s']:>9.4f} | {row['ledger_lines_per_sec']:>11,.1f} | "
            f"{row['duckdb_orders_per_sec']:>12,.1f}"
        )


if __name__ == "__main__":
    main()
