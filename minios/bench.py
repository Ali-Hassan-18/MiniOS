"""Benchmarking suite, workload generators, and analytical verifications for MiniOS (M6)."""

from __future__ import annotations

import argparse
import csv
import math
import random
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from minios.errors import MiniOSError
from minios.pcb import PCB, ProcessState
from minios.scheduler import ScheduleResult, schedule

WORKLOAD_TYPES: tuple[str, ...] = ("cpu-heavy", "interactive", "mixed")
BASE_ALGORITHMS: tuple[str, ...] = ("fcfs", "sjf", "srtf", "priority", "mlfq")
RR_QUANTA: tuple[int, ...] = (1, 2, 4, 8, 16)
BENCH_CSV_HEADER: list[str] = [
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
]


@dataclass
class BenchmarkRecord:
    """One simulation run's core CSV metrics plus stretch fairness/waiting stats."""

    workload: str
    seed: int
    algo: str
    quantum: int | None
    avg_wt: float
    avg_tat: float
    avg_rt: float
    cpu_util: float
    throughput: float
    switches: int
    jains_index: float
    max_wt: int
    total_time: int

    def to_csv_row(self) -> list[str]:
        """Format this record using the exact bench.csv column schema."""
        q_str = "" if self.quantum is None else str(self.quantum)
        return [
            self.workload,
            str(self.seed),
            self.algo,
            q_str,
            f"{self.avg_wt:.4f}",
            f"{self.avg_tat:.4f}",
            f"{self.avg_rt:.4f}",
            f"{self.cpu_util:.4f}",
            f"{self.throughput:.6f}",
            str(self.switches),
        ]


@dataclass
class StarvationDemoResult:
    """Comparison showing low-priority starvation vs. aging-based starvation prevention."""

    target_name: str
    starved_wt: int
    aged_wt: int
    starved_ct: int
    aged_ct: int
    starved_result: ScheduleResult
    aged_result: ScheduleResult
    summary: str

    def __str__(self) -> str:
        return self.summary


@dataclass
class LittlesLawResult:
    """Verification of Little's Law (L = lambda * W and Lq = lambda * Wq) on a run."""

    total_time: int
    num_processes: int
    arrival_rate: float
    avg_system_time: float
    avg_wait_time: float
    observed_L: float
    predicted_L: float
    abs_error_L: float
    observed_Lq: float
    predicted_Lq: float
    abs_error_Lq: float
    holds: bool
    summary: str

    def __str__(self) -> str:
        return self.summary


def _validate_positive_int(value: int, name: str) -> int:
    """Validate that an integer parameter is strictly positive."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise MiniOSError("INVALID_ARG", f"'{name}' must be a positive integer (> 0), got {value!r}")
    return value


def _validate_non_negative_int(value: int, name: str) -> int:
    """Validate that an integer parameter is non-negative."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise MiniOSError("INVALID_ARG", f"'{name}' must be >= 0, got {value!r}")
    return value


def generate_workload(workload: str, num_processes: int = 50, seed: int = 0) -> list[PCB]:
    """Generate a deterministic seeded synthetic workload of canonical NEW PCBs."""
    # Lecture 6-7 (Ch. 5): Workload Characterization (CPU-Heavy, Interactive, Mixed Bursts)
    if not isinstance(workload, str) or workload not in WORKLOAD_TYPES:
        raise MiniOSError(
            "INVALID_WORKLOAD",
            f"Unsupported workload {workload!r}; expected one of {', '.join(WORKLOAD_TYPES)}",
        )
    _validate_positive_int(num_processes, "num_processes")
    _validate_non_negative_int(seed, "seed")

    rng = random.Random(seed)
    if workload == "cpu-heavy":
        bursts = [rng.randint(20, 50) for _ in range(num_processes)]
        max_interarrival = 12
    elif workload == "interactive":
        bursts = [rng.randint(1, 6) for _ in range(num_processes)]
        max_interarrival = 3
    else:
        short_count = round(0.8 * num_processes)
        long_count = num_processes - short_count
        bursts = [rng.randint(1, 6) for _ in range(short_count)] + [
            rng.randint(20, 50) for _ in range(long_count)
        ]
        rng.shuffle(bursts)
        max_interarrival = 5

    pcbs: list[PCB] = []
    arrival = 0
    for idx in range(num_processes):
        if idx > 0:
            arrival += rng.randint(0, max_interarrival)
        burst = bursts[idx]
        priority = rng.randint(0, 9)
        pcbs.append(
            PCB(
                pid=idx + 1,
                name=f"P{idx + 1}",
                state=ProcessState.NEW,
                arrival=arrival,
                burst=burst,
                remaining=burst,
                priority=priority,
            )
        )
    return pcbs


def compute_jains_fairness(values: Sequence[int | float]) -> float:
    """Compute Jain's fairness index: (sum x_i)^2 / (n * sum x_i^2), in (0, 1]."""
    n = len(values)
    if n == 0:
        return 1.0
    total = sum(values)
    sq_total = sum(v * v for v in values)
    if sq_total == 0:
        return 1.0
    return (total * total) / (n * sq_total)


def verify_littles_law(result: ScheduleResult, tolerance: float = 1e-6) -> LittlesLawResult:
    """Verify Little's Law (L = lambda * W and Lq = lambda * Wq) via tick-level occupancy."""
    # Lecture 6 (Ch. 5): Queueing Theory & Little's Law (L = lambda * W)
    total_time = result.total_time
    num_processes = len(result.process_metrics)
    if total_time <= 0 or num_processes == 0:
        raise MiniOSError("INVALID_ARG", "Cannot verify Little's Law on an empty schedule")

    # Difference array computes exact number of active processes in system at each tick t.
    sys_diff = [0] * (total_time + 1)
    for metric in result.process_metrics:
        start = max(0, min(metric.arrival, total_time))
        end = max(start, min(metric.ct, total_time))
        sys_diff[start] += 1
        sys_diff[end] -= 1

    busy_ticks = [0] * total_time
    for start, label, end in result.gantt:
        if label != "IDLE":
            for tick in range(max(0, start), min(end, total_time)):
                busy_ticks[tick] = 1

    in_system = 0
    sum_sys_occupancy = 0
    sum_queue_occupancy = 0
    for tick in range(total_time):
        in_system += sys_diff[tick]
        sum_sys_occupancy += in_system
        sum_queue_occupancy += max(0, in_system - busy_ticks[tick])

    observed_L = sum_sys_occupancy / total_time
    observed_Lq = sum_queue_occupancy / total_time
    arrival_rate = num_processes / total_time
    avg_system_time = result.avg_tat
    avg_wait_time = result.avg_wt
    predicted_L = arrival_rate * avg_system_time
    predicted_Lq = arrival_rate * avg_wait_time
    abs_error_L = abs(observed_L - predicted_L)
    abs_error_Lq = abs(observed_Lq - predicted_Lq)
    holds = abs_error_L <= tolerance and abs_error_Lq <= tolerance

    summary = (
        f"Little's Law ({result.algorithm or 'sched'}): "
        f"lambda={arrival_rate:.4f} proc/tick, W={avg_system_time:.2f} ticks, "
        f"L_obs={observed_L:.4f} vs lambda*W={predicted_L:.4f} (err={abs_error_L:.2e}); "
        f"Wq={avg_wait_time:.2f} ticks, Lq_obs={observed_Lq:.4f} vs lambda*Wq={predicted_Lq:.4f} "
        f"(err={abs_error_Lq:.2e}) -> {'HOLDS' if holds else 'MISMATCH'}"
    )
    return LittlesLawResult(
        total_time=total_time,
        num_processes=num_processes,
        arrival_rate=arrival_rate,
        avg_system_time=avg_system_time,
        avg_wait_time=avg_wait_time,
        observed_L=observed_L,
        predicted_L=predicted_L,
        abs_error_L=abs_error_L,
        observed_Lq=observed_Lq,
        predicted_Lq=predicted_Lq,
        abs_error_Lq=abs_error_Lq,
        holds=holds,
        summary=summary,
    )


def demonstrate_starvation_and_aging(
    num_high: int = 20,
    high_burst: int = 4,
    arrival_step: int = 3,
    aging_interval: int = 4,
) -> StarvationDemoResult:
    """Demonstrate starvation under non-preemptive priority scheduling and its fix via aging."""
    # Lecture 6 (Ch. 5): Priority Scheduling Starvation (Indefinite Blocking) & Aging Fix
    _validate_positive_int(num_high, "num_high")
    _validate_positive_int(high_burst, "high_burst")
    _validate_positive_int(arrival_step, "arrival_step")
    _validate_positive_int(aging_interval, "aging_interval")

    procs: list[PCB] = [
        PCB(
            pid=1,
            name="High0",
            state=ProcessState.NEW,
            arrival=0,
            burst=high_burst,
            remaining=high_burst,
            priority=0,
        ),
        PCB(
            pid=2,
            name="LowPrio",
            state=ProcessState.NEW,
            arrival=0,
            burst=6,
            remaining=6,
            priority=10,
        ),
    ]
    for idx in range(1, num_high):
        procs.append(
            PCB(
                pid=idx + 2,
                name=f"High{idx}",
                state=ProcessState.NEW,
                arrival=idx * arrival_step,
                burst=high_burst,
                remaining=high_burst,
                priority=0,
            )
        )

    starved_res = schedule(procs, "priority", preempt=False, aging=False)
    aged_res = schedule(procs, "priority", preempt=False, aging=True, aging_interval=aging_interval)

    starved_low = next(m for m in starved_res.process_metrics if m.name == "LowPrio")
    aged_low = next(m for m in aged_res.process_metrics if m.name == "LowPrio")

    summary = (
        f"Starvation Demo (Non-Preemptive Priority, aging_interval={aging_interval}): "
        f"LowPrio WT without aging = {starved_low.wt} ticks (CT={starved_low.ct}), "
        f"WT with aging = {aged_low.wt} ticks (CT={aged_low.ct}); "
        f"waiting time reduced by {starved_low.wt - aged_low.wt} ticks."
    )
    return StarvationDemoResult(
        target_name="LowPrio",
        starved_wt=starved_low.wt,
        aged_wt=aged_low.wt,
        starved_ct=starved_low.ct,
        aged_ct=aged_low.ct,
        starved_result=starved_res,
        aged_result=aged_res,
        summary=summary,
    )


def _record_from_result(
    workload: str,
    seed: int,
    algo: str,
    quantum: int | None,
    res: ScheduleResult,
) -> BenchmarkRecord:
    """Extract a BenchmarkRecord from a completed ScheduleResult."""
    # Lecture 6 (Ch. 5): Scheduling Criteria Extraction for Benchmark Logging
    return BenchmarkRecord(
        workload=workload,
        seed=seed,
        algo=algo,
        quantum=quantum,
        avg_wt=res.avg_wt,
        avg_tat=res.avg_tat,
        avg_rt=res.avg_rt,
        cpu_util=res.cpu_util,
        throughput=res.throughput,
        switches=res.switches,
        jains_index=res.jains_index,
        max_wt=res.max_wt,
        total_time=res.total_time,
    )


def run_benchmark_suite(
    num_processes: int = 50,
    num_seeds: int = 10,
    base_seed: int = 0,
    include_mlfq: bool = True,
) -> tuple[list[BenchmarkRecord], list[LittlesLawResult]]:
    """Run all schedulers across all synthetic workloads and seeds, returning records and checks."""
    # Lecture 6-7 (Ch. 5): Empirical CPU Scheduler Benchmarking Across Workloads
    _validate_positive_int(num_processes, "num_processes")
    _validate_positive_int(num_seeds, "num_seeds")
    _validate_non_negative_int(base_seed, "base_seed")

    algos = BASE_ALGORITHMS if include_mlfq else ("fcfs", "sjf", "srtf", "priority")
    records: list[BenchmarkRecord] = []
    little_checks: list[LittlesLawResult] = []

    for workload in WORKLOAD_TYPES:
        for offset in range(num_seeds):
            seed = base_seed + offset
            procs = generate_workload(workload, num_processes=num_processes, seed=seed)

            for algo in algos:
                res = schedule(procs, algo)
                records.append(_record_from_result(workload, seed, algo, None, res))
                if offset == 0 and algo == "fcfs":
                    little_checks.append(verify_littles_law(res))

            for quantum in RR_QUANTA:
                res = schedule(procs, "rr", quantum=quantum)
                records.append(_record_from_result(workload, seed, "rr", quantum, res))

    return records, little_checks


def write_benchmark_csv(
    records: Sequence[BenchmarkRecord],
    output_csv: str | Path = "results/bench.csv",
) -> Path:
    """Write benchmark records to CSV using the exact manual header."""
    # Lecture 6 (Ch. 5): Experimental Benchmark Data Serialization
    path = Path(output_csv)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(BENCH_CSV_HEADER)
            for rec in records:
                writer.writerow(rec.to_csv_row())
    except OSError as exc:
        raise MiniOSError("IO_ERROR", f"Unable to write benchmark CSV {path}: {exc}") from exc
    return path


def _algo_label(algo: str, quantum: int | None) -> str:
    """Format an algorithm/quantum pair into a compact label."""
    if algo == "rr" and quantum is not None:
        return f"rr(q={quantum})"
    return algo


def format_benchmark_summary(
    records: Sequence[BenchmarkRecord],
    little_checks: Sequence[LittlesLawResult] | None = None,
    starvation_demo: StarvationDemoResult | None = None,
) -> str:
    """Render a crisp multi-workload summary table with core + stretch metrics."""
    # Lecture 6-7 (Ch. 5): Comparative Scheduler Performance Summary Table
    if not records:
        return "No benchmark records available."

    grouped: dict[tuple[str, str], list[BenchmarkRecord]] = {}
    order: list[tuple[str, str]] = []
    for rec in records:
        key = (rec.workload, _algo_label(rec.algo, rec.quantum))
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(rec)

    headers = [
        "WORKLOAD",
        "ALGO",
        "AVG_WT",
        "AVG_TAT",
        "AVG_RT",
        "CPU%",
        "THRUPUT",
        "SWITCHES",
        "JAINS",
        "MAX_WT",
    ]
    rows: list[list[str]] = []
    for workload, label in order:
        bucket = grouped[(workload, label)]
        rows.append(
            [
                workload,
                label,
                f"{statistics.mean(r.avg_wt for r in bucket):.2f}",
                f"{statistics.mean(r.avg_tat for r in bucket):.2f}",
                f"{statistics.mean(r.avg_rt for r in bucket):.2f}",
                f"{statistics.mean(r.cpu_util for r in bucket):.2f}",
                f"{statistics.mean(r.throughput for r in bucket):.4f}",
                f"{statistics.mean(r.switches for r in bucket):.1f}",
                f"{statistics.mean(r.jains_index for r in bucket):.4f}",
                f"{statistics.mean(r.max_wt for r in bucket):.1f}",
            ]
        )

    widths = [max(len(headers[i]), *(len(r[i]) for r in rows)) for i in range(len(headers))]
    lines = [
        "  ".join(headers[i].ljust(widths[i]) for i in range(len(headers))),
        "  ".join("-" * widths[i] for i in range(len(headers))),
    ]
    for row in rows:
        lines.append("  ".join(row[i].ljust(widths[i]) for i in range(len(headers))))

    if little_checks:
        lines.append("")
        lines.append("LITTLE'S LAW VERIFICATION:")
        for check in little_checks:
            lines.append(f"  {check.summary}")

    if starvation_demo is not None:
        lines.append("")
        lines.append("STARVATION & AGING DEMO:")
        lines.append(f"  {starvation_demo.summary}")

    return "\n".join(lines)


def run_benchmark(
    output_csv: str | Path = "results/bench.csv",
    num_processes: int = 50,
    num_seeds: int = 10,
    base_seed: int = 0,
) -> str:
    """Execute full M6 benchmark, write bench.csv, run verifications, and return summary."""
    # Lecture 6-7 (Ch. 5): End-to-End CPU Scheduling Benchmark & Analytical Verification
    records, little_checks = run_benchmark_suite(
        num_processes=num_processes,
        num_seeds=num_seeds,
        base_seed=base_seed,
    )
    csv_path = write_benchmark_csv(records, output_csv=output_csv)
    starvation_demo = demonstrate_starvation_and_aging()
    summary = format_benchmark_summary(
        records,
        little_checks=little_checks,
        starvation_demo=starvation_demo,
    )
    return f"Wrote {len(records)} benchmark rows to {csv_path}\n{summary}"


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for running the M6 benchmark suite directly."""
    # Lecture 6 (Ch. 5): Benchmark Suite CLI Runner
    parser = argparse.ArgumentParser(description="Run MiniOS M6 scheduling benchmark suite.")
    parser.add_argument("--output", default="results/bench.csv", help="Output CSV path.")
    parser.add_argument("--processes", type=int, default=50, help="Processes per workload.")
    parser.add_argument("--seeds", type=int, default=10, help="Number of seeds per workload.")
    parser.add_argument("--base-seed", type=int, default=0, help="Starting RNG seed.")
    args = parser.parse_args(list(argv) if argv is not None else None)
    print(
        run_benchmark(
            output_csv=args.output,
            num_processes=args.processes,
            num_seeds=args.seeds,
            base_seed=args.base_seed,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
