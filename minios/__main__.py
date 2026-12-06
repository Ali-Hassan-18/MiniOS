"""Package CLI entry point for `python3 -m minios` (C4)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from minios.kernel import MiniOSKernel
from minios.menu import MiniOSMenu
from minios.shell import MiniOSShell


def _build_parser() -> argparse.ArgumentParser:
    """Build argument parser supporting interactive menu, --shell, --script, --seed, probe, and bench."""
    # Lecture 2 (Ch. 2): CLI Argument & Subcommand Routing
    parser = argparse.ArgumentParser(
        prog="python3 -m minios",
        description="MiniOS Interactive Kernel Simulator & Unified Control Panel",
    )
    parser.add_argument(
        "--shell",
        action="store_true",
        help="Start directly in the classic typed 'minios>' command shell",
    )
    parser.add_argument(
        "--script",
        type=str,
        default=None,
        help="Execute commands from a script file and exit",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional random seed for deterministic benchmark runs",
    )

    subparsers = parser.add_subparsers(dest="subcommand")

    probe_parser = subparsers.add_parser(
        "probe",
        help="Run M5 Linux /proc & CFS validation probe directly",
    )
    probe_parser.add_argument(
        "--no-pin",
        action="store_true",
        help="Do not pin child processes to core 0",
    )
    probe_parser.add_argument(
        "--duration",
        type=float,
        default=1.5,
        help="Probe workload duration in seconds (default: 1.5)",
    )
    probe_parser.add_argument(
        "--policy",
        type=str,
        default="SCHED_OTHER",
        help="Linux scheduling policy (default: SCHED_OTHER)",
    )
    probe_parser.add_argument(
        "--compare-cores",
        action="store_true",
        help="Run 1-core vs all-cores comparison",
    )

    bench_parser = subparsers.add_parser(
        "bench",
        help="Run M6 CPU scheduling benchmark suite directly",
    )
    bench_parser.add_argument(
        "--seeds",
        type=int,
        default=10,
        help="Number of seeds per workload (default: 10)",
    )
    bench_parser.add_argument(
        "--processes",
        type=int,
        default=50,
        help="Number of synthetic processes per workload (default: 50)",
    )
    bench_parser.add_argument(
        "--seed",
        type=int,
        default=None,
        dest="bench_seed",
        help="Optional base random seed for benchmark runs",
    )
    return parser


def _run_probe_subcommand(kernel: MiniOSKernel, args: argparse.Namespace) -> int:
    """Execute the `probe` subcommand via MiniOSKernel and print output."""
    tokens = ["probe"]
    if args.no_pin:
        tokens.append("--no-pin")
    if args.compare_cores:
        tokens.append("--compare-cores")
    tokens.extend(["--duration", str(args.duration), "--policy", args.policy])
    result = kernel.execute(tokens)
    print(result.format())
    return 0 if result.success else 1


def _run_bench_subcommand(kernel: MiniOSKernel, args: argparse.Namespace) -> int:
    """Execute the `bench` subcommand via MiniOSKernel and print output."""
    tokens = ["bench", "--seeds", str(args.seeds), "--processes", str(args.processes)]
    result = kernel.execute(tokens)
    print(result.format())
    return 0 if result.success else 1


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for `python3 -m minios`."""
    # Lecture 2 (Ch. 2): MiniOS Boot Entry Point (REPL, Script, Probe, Bench)
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    effective_seed = getattr(args, "bench_seed", None)
    if effective_seed is None:
        effective_seed = args.seed
    kernel = MiniOSKernel(seed=effective_seed)

    if args.subcommand == "probe":
        if args.script is not None:
            print("ERR SYNTAX: --script cannot be combined with 'probe' subcommand")
            return 2
        return _run_probe_subcommand(kernel, args)

    if args.subcommand == "bench":
        if args.script is not None:
            print("ERR SYNTAX: --script cannot be combined with 'bench' subcommand")
            return 2
        return _run_bench_subcommand(kernel, args)

    shell = MiniOSShell(kernel=kernel)
    if args.script is not None:
        script_exists = Path(args.script).is_file()
        shell.run_script(args.script)
        return 0 if script_exists else 1

    if args.shell:
        return shell.run_interactive()

    return MiniOSMenu(kernel=kernel).run()


if __name__ == "__main__":
    raise SystemExit(main())
