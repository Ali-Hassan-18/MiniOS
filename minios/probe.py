"""M5: Ubuntu Kernel Validation Experiment (Linux /proc & CFS Scheduling Probe).

Launches CPU-bound and I/O-bound child processes across nice values (0, 5, 10),
optionally pinned to core 0 via ``taskset -c 0``, reads ``/proc/<pid>/status``
and ``/proc/<pid>/stat`` prior to process reaping, captures ``uname -r``,
``ps``, and ``pstree -p`` snapshots, and writes ``results/probe.csv`` and
``results/system.txt``.

Uses Python 3.10+ standard library only (C1).
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


CSV_FIELDS: tuple[str, ...] = (
    "group",
    "nice",
    "pid",
    "wall_time_s",
    "user_time_s",
    "sys_time_s",
    "voluntary_ctxt_switches",
    "nonvoluntary_ctxt_switches",
    "policy",
    "cores",
)

NICE_LEVELS: tuple[int, ...] = (0, 5, 10)
GROUPS: tuple[str, ...] = ("cpu", "io")


@dataclass(frozen=True)
class ProcMetrics:
    """Parsed kernel accounting metrics from ``/proc/<pid>/status`` and ``stat``."""

    voluntary_ctxt_switches: int
    nonvoluntary_ctxt_switches: int
    utime_ticks: int
    stime_ticks: int
    user_time_s: float
    sys_time_s: float
    state: str = "?"


@dataclass(frozen=True)
class ProbeRecord:
    """Single child experiment row written to ``probe.csv``."""

    group: str
    nice: int
    pid: int
    wall_time_s: float
    user_time_s: float
    sys_time_s: float
    voluntary_ctxt_switches: int
    nonvoluntary_ctxt_switches: int
    policy: str
    cores: str
    policy_note: str = ""

    def to_csv_row(self) -> dict[str, str | int]:
        """Serialize record into CSV row dictionary matching ``CSV_FIELDS``."""
        return {
            "group": self.group,
            "nice": self.nice,
            "pid": self.pid,
            "wall_time_s": f"{self.wall_time_s:.4f}",
            "user_time_s": f"{self.user_time_s:.4f}",
            "sys_time_s": f"{self.sys_time_s:.4f}",
            "voluntary_ctxt_switches": self.voluntary_ctxt_switches,
            "nonvoluntary_ctxt_switches": self.nonvoluntary_ctxt_switches,
            "policy": self.policy,
            "cores": self.cores,
        }


def parse_proc_status(text: str) -> tuple[int, int]:
    """Extract voluntary and nonvoluntary context switches from ``/proc/<pid>/status``.

    Returns ``(voluntary_ctxt_switches, nonvoluntary_ctxt_switches)``.
    """
    # Lecture 5-6 (Ch. 5): Context Switching & Kernel /proc Process Accounting
    voluntary: int | None = None
    nonvoluntary: int | None = None
    for line in text.splitlines():
        if line.startswith("voluntary_ctxt_switches:"):
            voluntary = int(line.split(":", 1)[1].strip())
        elif line.startswith("nonvoluntary_ctxt_switches:"):
            nonvoluntary = int(line.split(":", 1)[1].strip())
    if voluntary is None or nonvoluntary is None:
        raise ValueError("Missing context switch fields in /proc/<pid>/status")
    return voluntary, nonvoluntary


def parse_proc_stat(
    text: str, clk_tck: int | None = None
) -> tuple[int, int, float, float, str]:
    """Extract ``utime``, ``stime`` (ticks & seconds), and state from ``/proc/<pid>/stat``.

    Uses ``rfind(')')`` so process names containing spaces or parentheses parse safely.
    """
    # Lecture 5-6 (Ch. 5): CPU Accounting (User vs Kernel Time) via /proc/<pid>/stat
    stripped = text.strip()
    rparen = stripped.rfind(")")
    if rparen == -1:
        raise ValueError("Malformed /proc/<pid>/stat: missing ')' around comm")
    after = stripped[rparen + 1 :].split()
    if len(after) <= 12:
        raise ValueError("Malformed /proc/<pid>/stat: insufficient fields after comm")
    state = after[0]
    utime_ticks = int(after[11])
    stime_ticks = int(after[12])
    hz = clk_tck if clk_tck is not None else os.sysconf("SC_CLK_TCK")
    if hz <= 0:
        raise ValueError(f"Invalid SC_CLK_TCK value: {hz}")
    return utime_ticks, stime_ticks, utime_ticks / hz, stime_ticks / hz, state


def read_proc_metrics(
    pid: int | str = "self", clk_tck: int | None = None
) -> ProcMetrics:
    """Read and parse ``/proc/<pid>/status`` and ``/proc/<pid>/stat`` before process exit."""
    # Lecture 4-5 (Ch. 3 & Ch. 5): Kernel /proc Process Accounting Snapshot
    proc_dir = Path(f"/proc/{pid}")
    status_text = (proc_dir / "status").read_text(encoding="utf-8")
    stat_text = (proc_dir / "stat").read_text(encoding="utf-8")
    vol, nonvol = parse_proc_status(status_text)
    utime_t, stime_t, user_s, sys_s, state = parse_proc_stat(stat_text, clk_tck=clk_tck)
    return ProcMetrics(
        voluntary_ctxt_switches=vol,
        nonvoluntary_ctxt_switches=nonvol,
        utime_ticks=utime_t,
        stime_ticks=stime_t,
        user_time_s=user_s,
        sys_time_s=sys_s,
        state=state,
    )


def format_cpuset(cpus: set[int] | frozenset[int]) -> str:
    """Format a CPU affinity set (e.g. ``{0}`` -> ``'0'``, ``{0,1,2,3}`` -> ``'0-3'``)."""
    # Lecture 5-6 (Ch. 5): Multiprocessor Scheduling & Processor Affinity
    if not cpus:
        return ""
    ordered = sorted(cpus)
    ranges: list[str] = []
    start = prev = ordered[0]
    for cpu in ordered[1:]:
        if cpu == prev + 1:
            prev = cpu
        else:
            ranges.append(f"{start}" if start == prev else f"{start}-{prev}")
            start = prev = cpu
    ranges.append(f"{start}" if start == prev else f"{start}-{prev}")
    return ",".join(ranges)


def _policy_name_from_id(policy_id: int) -> str:
    """Map an ``os.SCHED_*`` integer constant to its symbolic name."""
    mapping = {
        getattr(os, "SCHED_OTHER", 0): "SCHED_OTHER",
        getattr(os, "SCHED_FIFO", 1): "SCHED_FIFO",
        getattr(os, "SCHED_RR", 2): "SCHED_RR",
        getattr(os, "SCHED_BATCH", 3): "SCHED_BATCH",
        getattr(os, "SCHED_IDLE", 5): "SCHED_IDLE",
    }
    return mapping.get(policy_id, f"SCHED_{policy_id}")


def apply_sched_policy(policy_name: str) -> tuple[str, str]:
    """Attempt to apply a Linux scheduling policy via ``os.sched_setscheduler``.

    Gracefully falls back to ``SCHED_OTHER`` if ``EPERM`` or unsupported.
    Returns ``(effective_policy_name, note)``.
    """
    # Lecture 5-6 (Ch. 5): Linux Scheduling Policies (CFS / SCHED_BATCH / Real-Time RR)
    normalized = policy_name.upper().strip()
    policy_map: dict[str, tuple[int | None, int]] = {
        "SCHED_OTHER": (getattr(os, "SCHED_OTHER", None), 0),
        "SCHED_BATCH": (getattr(os, "SCHED_BATCH", None), 0),
        "SCHED_RR": (getattr(os, "SCHED_RR", None), 1),
        "SCHED_FIFO": (getattr(os, "SCHED_FIFO", None), 1),
    }
    if normalized not in policy_map or policy_map[normalized][0] is None:
        current = _policy_name_from_id(os.sched_getscheduler(0))
        return current, f"unsupported policy {policy_name}; kept {current}"

    target_id, prio = policy_map[normalized]
    assert target_id is not None
    try:
        os.sched_setscheduler(0, target_id, os.sched_param(prio))
        return _policy_name_from_id(os.sched_getscheduler(0)), ""
    except OSError as exc:
        current = _policy_name_from_id(os.sched_getscheduler(0))
        return current, f"{normalized} fallback ({exc.strerror or exc}); using {current}"


def _run_cpu_workload(duration: float) -> float:
    """Execute a pure CPU-bound compute loop for ``duration`` seconds."""
    # Lecture 5-6 (Ch. 5): CPU-Bound Burst & Preemptive Time-Sharing (CFS)
    start = time.perf_counter()
    acc = 1
    modulus = 1_000_000_007
    while True:
        for i in range(1, 20_000):
            acc = (acc * 1664525 + i) % modulus
        elapsed = time.perf_counter() - start
        if elapsed >= duration:
            # Prevent dead-code assumptions; return actual wall elapsed time.
            if acc < 0:
                print(acc, file=sys.stderr)
            return elapsed


def _run_io_workload(duration: float) -> float:
    """Execute an I/O-bound loop with small file I/O and sleeps for ``duration`` seconds."""
    # Lecture 5-6 (Ch. 5): I/O-Bound Burst & Voluntary Context Switches
    start = time.perf_counter()
    payload = b"minios-kernel-probe-io-block\n" * 16
    with tempfile.NamedTemporaryFile(prefix="minios_probe_", delete=True) as tmp:
        while True:
            tmp.seek(0)
            tmp.write(payload)
            tmp.flush()
            tmp.seek(0)
            _ = tmp.read(len(payload))
            time.sleep(0.005)
            elapsed = time.perf_counter() - start
            if elapsed >= duration:
                return elapsed


def _worker_main(argv: list[str] | None = None) -> int:
    """Child process entry point for CPU/I/O kernel probe experiments."""
    # Lecture 4-6 (Ch. 3 & Ch. 5): Child Process Lifecycle, Nice Priority & Affinity
    parser = argparse.ArgumentParser(description="MiniOS M5 kernel probe child worker")
    parser.add_argument("--group", choices=GROUPS, required=True)
    parser.add_argument("--nice", type=int, required=True)
    parser.add_argument("--duration", type=float, required=True)
    parser.add_argument("--policy", default="SCHED_OTHER")
    parser.add_argument("--pin-core", action="store_true")
    args = parser.parse_args(argv)

    if args.pin_core:
        try:
            if os.sched_getaffinity(0) != {0}:
                os.sched_setaffinity(0, {0})
        except OSError:
            pass

    effective_nice = os.nice(0)
    if args.nice != effective_nice:
        try:
            effective_nice = os.nice(args.nice - effective_nice)
        except OSError:
            effective_nice = os.nice(0)

    effective_policy, policy_note = apply_sched_policy(args.policy)
    cores_str = format_cpuset(os.sched_getaffinity(0))

    # Handshake 1: wait until parent starts all 6 workers simultaneously.
    print("READY", flush=True)
    sys.stdin.readline()

    if args.group == "cpu":
        wall_time_s = _run_cpu_workload(args.duration)
    else:
        wall_time_s = _run_io_workload(args.duration)

    # Handshake 2: report metadata and wait for parent to read /proc/<pid> before exit.
    meta = {
        "nice": effective_nice,
        "wall_time_s": wall_time_s,
        "policy": effective_policy,
        "cores": cores_str,
        "policy_note": policy_note,
    }
    print(f"DONE {json.dumps(meta)}", flush=True)
    sys.stdin.readline()
    return 0


def _build_worker_command(
    group: str, nice: int, duration: float, policy: str, pin_core: bool
) -> list[str]:
    """Build subprocess argv for a child worker, wrapping with ``taskset -c 0`` when pinned."""
    # Lecture 5-6 (Ch. 5): CPU Pinning via taskset for Controlled Core Contention
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker",
        "--group",
        group,
        "--nice",
        str(nice),
        "--duration",
        str(duration),
        "--policy",
        policy,
    ]
    if pin_core:
        cmd.append("--pin-core")
        if shutil.which("taskset") is not None:
            cmd = ["taskset", "-c", "0", *cmd]
    return cmd


def _run_capture_command(cmd: list[str]) -> str:
    """Run a diagnostic system command safely and return its output or error text."""
    # Lecture 4 (Ch. 3): OS Process Inspection Utilities (uname, ps, pstree)
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
        out = completed.stdout.strip()
        err = completed.stderr.strip()
        if completed.returncode != 0 and not out:
            return f"[exit {completed.returncode}] {err}"
        return out if not err else f"{out}\n[stderr] {err}"
    except (OSError, subprocess.SubprocessError) as exc:
        return f"[unavailable: {exc}]"


def capture_system_snapshot(system_txt: str | Path, parent_pid: int | None = None) -> str:
    """Capture ``uname -r``, ``ps -eo pid,ni,pri,stat,comm``, and ``pstree -p`` to file."""
    # Lecture 4-5 (Ch. 3 & Ch. 5): Kernel Version, Process Table & Process Tree Inspection
    uname_out = _run_capture_command(["uname", "-r"])
    ps_out = _run_capture_command(["ps", "-eo", "pid,ni,pri,stat,comm"])
    pstree_out = _run_capture_command(["pstree", "-p"])

    sections = [
        "=== Kernel Release (uname -r) ===",
        uname_out,
        "",
        f"=== Probe Parent PID: {parent_pid or os.getpid()} ===",
        "=== Process Snapshot (ps -eo pid,ni,pri,stat,comm) ===",
        ps_out,
        "",
        "=== Process Tree (pstree -p) ===",
        pstree_out,
        "",
    ]
    content = "\n".join(sections)
    out_path = Path(system_txt)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    return content


def write_probe_csv(output_csv: str | Path, records: list[ProbeRecord]) -> Path:
    """Write ``ProbeRecord`` rows to CSV with exact M5 header columns."""
    out_path = Path(output_csv)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(CSV_FIELDS))
        writer.writeheader()
        for rec in records:
            writer.writerow(rec.to_csv_row())
    return out_path


def format_summary_table(records: list[ProbeRecord]) -> str:
    """Format experiment results as an aligned ASCII summary table with group averages."""
    # Lecture 5-6 (Ch. 5): Scheduler Fairness & CPU vs I/O Context-Switch Analysis
    header = (
        f"{'GROUP':<6} {'NICE':>4} {'PID':>7} {'WALL(s)':>8} {'USER(s)':>8} "
        f"{'SYS(s)':>8} {'VOL_CS':>8} {'NONVOL_CS':>10} {'POLICY':<12} {'CORES'}"
    )
    sep = "-" * len(header)
    lines = [header, sep]
    for r in records:
        lines.append(
            f"{r.group:<6} {r.nice:>4} {r.pid:>7} {r.wall_time_s:>8.4f} "
            f"{r.user_time_s:>8.4f} {r.sys_time_s:>8.4f} "
            f"{r.voluntary_ctxt_switches:>8} {r.nonvoluntary_ctxt_switches:>10} "
            f"{r.policy:<12} {r.cores}"
        )
    notes = sorted({r.policy_note for r in records if r.policy_note})
    if notes:
        lines.append(sep)
        for note in notes:
            lines.append(f"Note: {note}")
    return "\n".join(lines)


def _execute_probe_batch(
    duration: float,
    pin_core: bool,
    policy: str,
    system_txt: str | Path | None = None,
) -> list[ProbeRecord]:
    """Spawn all 6 child processes concurrently, capture system snapshot, and read /proc."""
    # Lecture 4-6 (Ch. 3 & Ch. 5): Concurrent Process Dispatch & Race-Free /proc Collection
    if duration <= 0:
        raise ValueError("duration must be positive")

    procs: list[tuple[str, int, subprocess.Popen[str]]] = []
    clk_tck = os.sysconf("SC_CLK_TCK")

    try:
        for group in GROUPS:
            for nice in NICE_LEVELS:
                cmd = _build_worker_command(group, nice, duration, policy, pin_core)
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                procs.append((group, nice, proc))

        # Wait for every child to finish setting nice/policy/affinity.
        for group, nice, proc in procs:
            assert proc.stdout is not None
            ready_line = proc.stdout.readline().strip()
            if ready_line != "READY":
                stderr_out = proc.stderr.read() if proc.stderr else ""
                raise RuntimeError(
                    f"Worker ({group}, nice={nice}) failed to initialize: "
                    f"{ready_line!r} {stderr_out}"
                )

        # Release all 6 workers simultaneously so they contend fairly under CFS.
        batch_start = time.perf_counter()
        for _, _, proc in procs:
            assert proc.stdin is not None
            proc.stdin.write("GO\n")
            proc.stdin.flush()

        # Snapshot live kernel state (uname, ps, pstree) mid-run while all 6 are active.
        if system_txt is not None:
            time.sleep(min(0.35, duration * 0.4))
            capture_system_snapshot(system_txt, parent_pid=os.getpid())

        records: list[ProbeRecord] = []
        for group, requested_nice, proc in procs:
            assert proc.stdout is not None and proc.stdin is not None
            done_line = proc.stdout.readline().strip()
            parent_wall_s = time.perf_counter() - batch_start
            if not done_line.startswith("DONE "):
                stderr_out = proc.stderr.read() if proc.stderr else ""
                raise RuntimeError(
                    f"Worker ({group}, nice={requested_nice}, pid={proc.pid}) "
                    f"terminated unexpectedly: {done_line!r} {stderr_out}"
                )
            meta = json.loads(done_line[5:])

            # Read /proc/<pid>/status & /proc/<pid>/stat BEFORE releasing child to exit/reap!
            metrics = read_proc_metrics(proc.pid, clk_tck=clk_tck)
            proc.stdin.write("EXIT\n")
            proc.stdin.flush()
            proc.stdin.close()
            proc.stdout.close()
            if proc.stderr is not None:
                proc.stderr.close()
            proc.wait(timeout=5.0)

            records.append(
                ProbeRecord(
                    group=group,
                    nice=int(meta.get("nice", requested_nice)),
                    pid=proc.pid,
                    wall_time_s=float(meta.get("wall_time_s", parent_wall_s)),
                    user_time_s=metrics.user_time_s,
                    sys_time_s=metrics.sys_time_s,
                    voluntary_ctxt_switches=metrics.voluntary_ctxt_switches,
                    nonvoluntary_ctxt_switches=metrics.nonvoluntary_ctxt_switches,
                    policy=str(meta["policy"]),
                    cores=str(meta["cores"]),
                    policy_note=str(meta.get("policy_note", "")),
                )
            )
        return records
    finally:
        for _, _, proc in procs:
            if proc.poll() is None:
                try:
                    proc.kill()
                except OSError:
                    pass
                proc.wait(timeout=2.0)
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                if pipe is not None and not pipe.closed:
                    try:
                        pipe.close()
                    except OSError:
                        pass


def compare_pinning(
    output_csv: str = "results/probe.csv",
    system_txt: str = "results/system.txt",
    duration: float = 1.5,
    policy: str = "SCHED_OTHER",
    print_summary: bool = True,
) -> str:
    """Run stretch comparison between 1-core pinning (core 0) and all-cores scheduling."""
    # Lecture 5-6 (Ch. 5): Single-Core Contention vs Multi-Core Parallel Scheduling
    pinned_records = _execute_probe_batch(
        duration=duration, pin_core=True, policy=policy, system_txt=system_txt
    )
    allcore_records = _execute_probe_batch(
        duration=duration, pin_core=False, policy=policy, system_txt=None
    )
    combined = pinned_records + allcore_records
    write_probe_csv(output_csv, combined)

    pinned_cpu_user = sum(r.user_time_s for r in pinned_records if r.group == "cpu")
    allcore_cpu_user = sum(r.user_time_s for r in allcore_records if r.group == "cpu")

    sections = [
        "=== M5 Kernel Probe: 1 Core (taskset -c 0) ===",
        format_summary_table(pinned_records),
        "",
        "=== M5 Kernel Probe: All Cores ===",
        format_summary_table(allcore_records),
        "",
        (
            f"Comparison: total CPU-group user_time_s = {pinned_cpu_user:.4f}s (1 core) "
            f"vs {allcore_cpu_user:.4f}s (all cores)"
        ),
    ]
    summary = "\n".join(sections)
    if print_summary:
        print(summary)
    return summary


def run_probe(
    output_csv: str = "results/probe.csv",
    system_txt: str = "results/system.txt",
    duration: float = 1.5,
    pin_core: bool = True,
    policy: str = "SCHED_OTHER",
    compare_cores: bool = False,
    print_summary: bool = True,
) -> str:
    """Run the M5 Linux kernel validation experiment and write ``probe.csv`` & ``system.txt``.

    Launches 3 CPU-bound and 3 I/O-bound child processes with nice values 0, 5, and 10,
    reads ``/proc/<pid>/status`` and ``/proc/<pid>/stat`` prior to ``wait()``, captures
    ``uname -r``, ``ps``, and ``pstree -p``, writes CSV/text outputs, and returns a
    formatted summary table.
    """
    # Lecture 5-6 (Ch. 5): CFS Scheduling, Nice Priorities, CPU Affinity & /proc Validation
    if compare_cores:
        return compare_pinning(
            output_csv=output_csv,
            system_txt=system_txt,
            duration=duration,
            policy=policy,
            print_summary=print_summary,
        )

    records = _execute_probe_batch(
        duration=duration,
        pin_core=pin_core,
        policy=policy,
        system_txt=system_txt,
    )
    write_probe_csv(output_csv, records)
    summary = format_summary_table(records)
    if print_summary:
        print(summary)
    return summary


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        raise SystemExit(_worker_main(sys.argv[2:]))
    run_probe()
