"""Statistical analysis and publication-quality plotting for MiniOS M6 benchmarks."""

from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from minios.bench import (
    WORKLOAD_TYPES,
    demonstrate_starvation_and_aging,
    generate_workload,
    verify_littles_law,
)
from minios.scheduler import schedule

# Exact two-sided Student's t critical values (alpha=0.05, 95% CI) for df=1..30.
_T_CRIT_95: dict[int, float] = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
    11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
    16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
    26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}

EXPECTED_COLUMNS: tuple[str, ...] = (
    "workload",
    "seed",
    "algo",
    "quantum",
    "avg_wt",
    "avg_tat",
    "avg_rt",
    "cpu_util",
    "throughput",
    "switches",
)
PLOT_FILENAMES: tuple[str, ...] = (
    "avg_wt_by_algo.png",
    "rr_quantum_sweep.png",
    "metrics_tradeoff.png",
)


@dataclass
class MetricStats:
    """Sample mean and symmetric 95% confidence interval half-width."""

    mean: float
    ci95: float
    n: int


@dataclass
class PolicySummary:
    """Aggregated performance stats for one (workload, algo_label) configuration."""

    workload: str
    algo_label: str
    avg_wt: MetricStats
    avg_tat: MetricStats
    avg_rt: MetricStats
    cpu_util: MetricStats
    throughput: MetricStats
    switches: MetricStats


def t_critical_95(n: int) -> float:
    """Return the two-sided 95% Student's t critical value for sample size n."""
    if n <= 1:
        return 0.0
    df = n - 1
    return _T_CRIT_95.get(df, 1.96)


def mean_ci95(values: Sequence[float]) -> MetricStats:
    """Compute sample mean and 95% confidence interval half-width."""
    # Lecture 6 (Ch. 5): Statistical Confidence Intervals Across Benchmark Seeds
    n = len(values)
    if n == 0:
        raise ValueError("Cannot compute mean/CI of an empty sequence")
    avg = statistics.mean(values)
    if n == 1:
        return MetricStats(mean=avg, ci95=0.0, n=1)
    stdev = statistics.stdev(values)
    half_width = t_critical_95(n) * (stdev / math.sqrt(n))
    return MetricStats(mean=avg, ci95=half_width, n=n)


def format_algo_label(algo: str, quantum: str | int | float | None) -> str:
    """Normalize (algo, quantum) into a consistent display label."""
    if algo == "rr" and quantum is not None and str(quantum).strip() != "":
        q_int = int(float(quantum))
        return f"rr(q={q_int})"
    return algo


def read_bench_csv_stdlib(csv_path: str | Path) -> list[dict[str, Any]]:
    """Read and validate results/bench.csv using Python's standard csv module."""
    # Lecture 6 (Ch. 5): Benchmark CSV Ingestion & Schema Validation
    path = Path(csv_path)
    if not path.is_file():
        raise FileNotFoundError(f"Benchmark CSV not found: {path}")

    with path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or tuple(reader.fieldnames) != EXPECTED_COLUMNS:
            raise ValueError(
                f"Invalid CSV header: expected {list(EXPECTED_COLUMNS)}, got {reader.fieldnames}"
            )
        rows: list[dict[str, Any]] = []
        for raw in reader:
            q_raw = (raw["quantum"] or "").strip()
            rows.append(
                {
                    "workload": raw["workload"].strip(),
                    "seed": int(raw["seed"]),
                    "algo": raw["algo"].strip(),
                    "quantum": int(q_raw) if q_raw else None,
                    "algo_label": format_algo_label(raw["algo"].strip(), q_raw),
                    "avg_wt": float(raw["avg_wt"]),
                    "avg_tat": float(raw["avg_tat"]),
                    "avg_rt": float(raw["avg_rt"]),
                    "cpu_util": float(raw["cpu_util"]),
                    "throughput": float(raw["throughput"]),
                    "switches": int(raw["switches"]),
                }
            )
    if not rows:
        raise ValueError(f"Benchmark CSV contains no data rows: {path}")
    return rows


def summarize_bench_rows(rows: Sequence[dict[str, Any]]) -> list[PolicySummary]:
    """Aggregate benchmark rows by (workload, algo_label) with means and 95% CIs."""
    # Lecture 6-7 (Ch. 5): Multi-Seed Scheduler Aggregation & Confidence Estimation
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    order: list[tuple[str, str]] = []
    for row in rows:
        key = (row["workload"], row["algo_label"])
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(row)

    summaries: list[PolicySummary] = []
    for workload, label in order:
        bucket = grouped[(workload, label)]
        summaries.append(
            PolicySummary(
                workload=workload,
                algo_label=label,
                avg_wt=mean_ci95([r["avg_wt"] for r in bucket]),
                avg_tat=mean_ci95([r["avg_tat"] for r in bucket]),
                avg_rt=mean_ci95([r["avg_rt"] for r in bucket]),
                cpu_util=mean_ci95([r["cpu_util"] for r in bucket]),
                throughput=mean_ci95([r["throughput"] for r in bucket]),
                switches=mean_ci95([float(r["switches"]) for r in bucket]),
            )
        )
    return summaries


def recommend_policies(summaries: Sequence[PolicySummary]) -> dict[str, PolicySummary]:
    """Select the recommended scheduling policy per workload based on workload objectives."""
    # Lecture 6-7 (Ch. 5): Workload-Aware Scheduling Policy Selection
    by_workload: dict[str, list[PolicySummary]] = {}
    for item in summaries:
        by_workload.setdefault(item.workload, []).append(item)

    recommendations: dict[str, PolicySummary] = {}
    for workload, candidates in by_workload.items():
        if workload == "interactive":
            # Interactive workloads prioritize low response time, breaking ties on waiting time.
            best = min(candidates, key=lambda c: (c.avg_rt.mean, c.avg_wt.mean, c.switches.mean))
        elif workload == "mixed":
            # Mixed workloads balance response time for short bursts and waiting time for all jobs.
            best = min(
                candidates,
                key=lambda c: (0.5 * c.avg_rt.mean + 0.5 * c.avg_wt.mean, c.switches.mean),
            )
        else:
            # CPU-heavy batch workloads minimize average waiting and turnaround time.
            best = min(candidates, key=lambda c: (c.avg_wt.mean, c.avg_tat.mean, c.switches.mean))
        recommendations[workload] = best
    return recommendations


def compute_littles_law_summary(num_processes: int = 50, seed: int = 0) -> list[str]:
    """Run Little's Law verification on representative schedules for each workload."""
    # Lecture 6 (Ch. 5): Little's Law Analytical Validation Across Workloads
    lines: list[str] = []
    for workload in WORKLOAD_TYPES:
        procs = generate_workload(workload, num_processes=num_processes, seed=seed)
        res = schedule(procs, "fcfs")
        check = verify_littles_law(res)
        lines.append(f"[{workload}] {check.summary}")
    return lines


def format_analysis_report(
    summaries: Sequence[PolicySummary],
    recommendations: dict[str, PolicySummary],
    little_lines: Sequence[str],
    starvation_summary: str,
) -> str:
    """Format the full statistical report: per-workload recommendations, CIs, and Little's Law."""
    # Lecture 6-7 (Ch. 5): Empirical Scheduling Analysis Report
    lines = ["=== MiniOS M6 Benchmark Analysis ===", ""]
    lines.append("Recommended Policy per Workload (mean +/- 95% CI):")
    for workload in WORKLOAD_TYPES:
        rec = recommendations.get(workload)
        if rec is None:
            continue
        rationale = {
            "cpu-heavy": "minimizes batch waiting/turnaround time",
            "interactive": "minimizes interactive response time & waiting time",
            "mixed": "balances fast short-job response with low overall waiting time",
        }.get(workload, "best overall objective")
        lines.append(
            f"  - {workload}: {rec.algo_label} ({rationale}) | "
            f"WT={rec.avg_wt.mean:.2f}+/-{rec.avg_wt.ci95:.2f} ticks, "
            f"TAT={rec.avg_tat.mean:.2f}+/-{rec.avg_tat.ci95:.2f} ticks, "
            f"RT={rec.avg_rt.mean:.2f}+/-{rec.avg_rt.ci95:.2f} ticks, "
            f"CPU={rec.cpu_util.mean:.2f}%, "
            f"Switches={rec.switches.mean:.1f}"
        )

    lines.append("")
    lines.append("Little's Law Verification Summary:")
    for item in little_lines:
        lines.append(f"  {item}")

    lines.append("")
    lines.append("Priority Starvation & Aging Verification:")
    lines.append(f"  {starvation_summary}")

    lines.append("")
    lines.append(f"Total (workload, policy) configurations analyzed: {len(summaries)}")
    return "\n".join(lines)


def _require_plotting_libs() -> tuple[Any, Any]:
    """Import pandas and matplotlib lazily, raising a clear installation message if missing."""
    try:
        import pandas as pd  # type: ignore[import-not-found]
        import matplotlib  # type: ignore[import-not-found]

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Missing required plotting dependencies (pandas and/or matplotlib). "
            "Install them with: pip install pandas matplotlib "
            "(or run `python3 analysis.py --dry-run` for stdlib-only statistics)."
        ) from exc
    return pd, plt


def _ci95_series(series: Any) -> float:
    """Compute 95% CI half-width for a pandas Series."""
    n = len(series)
    if n <= 1:
        return 0.0
    return t_critical_95(n) * float(series.std(ddof=1)) / math.sqrt(n)


def generate_plots(
    csv_path: str | Path = "results/bench.csv",
    output_dir: str | Path = "results/plots",
) -> list[Path]:
    """Load bench.csv with pandas and render 3 publication-quality plots via matplotlib."""
    # Lecture 6-7 (Ch. 5): Visualization of Scheduler Waiting Time, RR Quantum Sweep & Tradeoffs
    pd, plt = _require_plotting_libs()

    df = pd.read_csv(Path(csv_path))
    missing = set(EXPECTED_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"bench.csv missing expected columns: {sorted(missing)}")

    df["algo_label"] = [
        format_algo_label(str(a), None if pd.isna(q) else q)
        for a, q in zip(df["algo"], df["quantum"])
    ]

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    workloads = [w for w in WORKLOAD_TYPES if w in set(df["workload"])]
    saved_paths: list[Path] = []

    # Plot 1: avg_wt_by_algo.png (mean + 95% CI across seeds)
    algos_order = list(dict.fromkeys(df["algo_label"].tolist()))
    fig, ax = plt.subplots(figsize=(13, 6))
    bar_width = 0.8 / max(1, len(workloads))
    x_positions = list(range(len(algos_order)))
    for idx, workload in enumerate(workloads):
        sub = df[df["workload"] == workload]
        means: list[float] = []
        errs: list[float] = []
        for label in algos_order:
            vals = sub[sub["algo_label"] == label]["avg_wt"]
            means.append(float(vals.mean()) if len(vals) else 0.0)
            errs.append(_ci95_series(vals) if len(vals) else 0.0)
        offsets = [x + (idx - (len(workloads) - 1) / 2.0) * bar_width for x in x_positions]
        ax.bar(offsets, means, width=bar_width, yerr=errs, capsize=3, label=workload, alpha=0.9)

    ax.set_title("Average Waiting Time by Scheduling Algorithm and Workload (95% CI)")
    ax.set_xlabel("Scheduling Algorithm")
    ax.set_ylabel("Average Waiting Time (ticks)")
    ax.set_xticks(x_positions)
    ax.set_xticklabels(algos_order, rotation=25, ha="right")
    ax.legend(title="Workload")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    fig.tight_layout()
    p1 = out_dir / "avg_wt_by_algo.png"
    fig.savefig(p1, dpi=300)
    plt.close(fig)
    saved_paths.append(p1)

    # Plot 2: rr_quantum_sweep.png (RR quantum vs waiting time & context switches)
    rr_df = df[df["algo"] == "rr"].copy()
    rr_df["quantum"] = rr_df["quantum"].astype(int)
    quanta = sorted(rr_df["quantum"].unique().tolist())
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))
    for workload in workloads:
        w_df = rr_df[rr_df["workload"] == workload]
        wt_means = [float(w_df[w_df["quantum"] == q]["avg_wt"].mean()) for q in quanta]
        wt_cis = [_ci95_series(w_df[w_df["quantum"] == q]["avg_wt"]) for q in quanta]
        sw_means = [float(w_df[w_df["quantum"] == q]["switches"].mean()) for q in quanta]
        sw_cis = [_ci95_series(w_df[w_df["quantum"] == q]["switches"]) for q in quanta]
        ax1.errorbar(quanta, wt_means, yerr=wt_cis, marker="o", capsize=4, label=workload)
        ax2.errorbar(quanta, sw_means, yerr=sw_cis, marker="s", capsize=4, label=workload)

    ax1.set_title("RR Waiting Time vs. Time Quantum (95% CI)")
    ax1.set_xlabel("Time Quantum (ticks)")
    ax1.set_ylabel("Average Waiting Time (ticks)")
    ax1.set_xticks(quanta)
    ax1.legend(title="Workload")
    ax1.grid(True, linestyle="--", alpha=0.4)

    ax2.set_title("RR Context Switches vs. Time Quantum (95% CI)")
    ax2.set_xlabel("Time Quantum (ticks)")
    ax2.set_ylabel("Context Switches (count)")
    ax2.set_xticks(quanta)
    ax2.legend(title="Workload")
    ax2.grid(True, linestyle="--", alpha=0.4)

    fig.suptitle("Round-Robin Quantum Sweep: Latency vs. Context-Switch Overhead", fontsize=13)
    fig.tight_layout()
    p2 = out_dir / "rr_quantum_sweep.png"
    fig.savefig(p2, dpi=300)
    plt.close(fig)
    saved_paths.append(p2)

    # Plot 3: metrics_tradeoff.png (Response vs Waiting Time & Throughput / CPU Utilization)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.5))
    markers = {"cpu-heavy": "o", "interactive": "^", "mixed": "s"}
    for workload in workloads:
        sub = df[df["workload"] == workload]
        grouped = sub.groupby("algo_label", as_index=False)[
            ["avg_rt", "avg_wt", "throughput", "cpu_util"]
        ].mean()
        ax1.scatter(
            grouped["avg_rt"],
            grouped["avg_wt"],
            marker=markers.get(workload, "o"),
            s=70,
            alpha=0.85,
            label=workload,
        )
        for _, row in grouped.iterrows():
            ax1.annotate(
                str(row["algo_label"]),
                (float(row["avg_rt"]), float(row["avg_wt"])),
                fontsize=7,
                alpha=0.8,
            )

    ax1.set_title("Response Time vs. Waiting Time Tradeoff")
    ax1.set_xlabel("Average Response Time (ticks)")
    ax1.set_ylabel("Average Waiting Time (ticks)")
    ax1.legend(title="Workload")
    ax1.grid(True, linestyle="--", alpha=0.4)

    # Right panel: Mean Throughput (proc/tick) per algorithm across workloads + CPU util annotation
    for idx, workload in enumerate(workloads):
        sub = df[df["workload"] == workload]
        tp_means = [
            float(sub[sub["algo_label"] == label]["throughput"].mean()) for label in algos_order
        ]
        offsets = [x + (idx - (len(workloads) - 1) / 2.0) * bar_width for x in x_positions]
        ax2.bar(offsets, tp_means, width=bar_width, label=workload, alpha=0.9)

    ax2.set_title("Throughput Comparison Across Algorithms and Workloads")
    ax2.set_xlabel("Scheduling Algorithm")
    ax2.set_ylabel("Throughput (processes / tick)")
    ax2.set_xticks(x_positions)
    ax2.set_xticklabels(algos_order, rotation=25, ha="right")
    ax2.legend(title="Workload")
    ax2.grid(axis="y", linestyle="--", alpha=0.4)

    fig.suptitle("Scheduling Tradeoffs: Responsiveness, Waiting Time, and Throughput", fontsize=13)
    fig.tight_layout()
    p3 = out_dir / "metrics_tradeoff.png"
    fig.savefig(p3, dpi=300)
    plt.close(fig)
    saved_paths.append(p3)

    return saved_paths


def run_analysis(
    csv_path: str | Path = "results/bench.csv",
    output_dir: str | Path = "results/plots",
    dry_run: bool = False,
) -> tuple[str, list[Path]]:
    """Compute statistical summary, policy recommendations, Little's Law, and optionally plots."""
    # Lecture 6-7 (Ch. 5): Benchmark Analysis Pipeline (Stats + Plot Generation)
    rows = read_bench_csv_stdlib(csv_path)
    summaries = summarize_bench_rows(rows)
    recommendations = recommend_policies(summaries)
    little_lines = compute_littles_law_summary()
    starvation_demo = demonstrate_starvation_and_aging()
    report = format_analysis_report(
        summaries,
        recommendations,
        little_lines,
        starvation_demo.summary,
    )

    if dry_run:
        planned = [Path(output_dir) / name for name in PLOT_FILENAMES]
        report += "\n\n[dry-run] Skipped matplotlib rendering; planned plots:\n"
        report += "\n".join(f"  - {p}" for p in planned)
        return report, []

    plot_paths = generate_plots(csv_path=csv_path, output_dir=output_dir)
    report += "\n\nGenerated plots:\n" + "\n".join(f"  - {p}" for p in plot_paths)
    return report, plot_paths


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for M6 statistical analysis and plot generation."""
    # Lecture 6 (Ch. 5): Analysis CLI Driver with Graceful Missing-Dependency Handling
    parser = argparse.ArgumentParser(description="Analyze MiniOS M6 benchmark results.")
    parser.add_argument("--input", default="results/bench.csv", help="Input benchmark CSV path.")
    parser.add_argument("--output-dir", default="results/plots", help="Directory for output plots.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Compute statistical report and recommendations without generating matplotlib plots.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        report, _ = run_analysis(
            csv_path=args.input,
            output_dir=args.output_dir,
            dry_run=args.dry_run,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
