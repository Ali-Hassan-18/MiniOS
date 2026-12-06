# MiniOS — Operating Systems Lab Simulator & Linux Kernel Probe

**MiniOS** is a modular Python 3 command-line operating system simulator and Linux kernel validation suite covering Process Management (M0), CPU Scheduling (M1), Real Multithreaded Synchronization (M2), Deadlock Avoidance & Detection (M3), Memory & Virtual Memory Management (M4), Linux `/proc` & CFS Kernel Probing (M5), and Multi-Workload Benchmarking & Statistical Analysis (M6).

- **Core Dependencies**: Python **3.10+** standard library only (`minios/` requires zero external packages; verified on Python 3.12.3).
- **Optional Plotting Dependencies**: `pandas` and `matplotlib` (used only by [`analysis.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/analysis.py) when generating PNG charts).

---

## Team Members & Work Distribution (3 Members)

| Role | Member Name / Roll No | Assigned Modules & Files | Share | Verification Ownership |
| :--- | :--- | :--- | :---: | :--- |
| **Team Lead** | `Muhammad Ali Hassan (242852)` *(GitHub: `Ali-Hassan-18`, `ah282672@gmail.com`)* | Core Kernel & Unified Control Panel ([`errors.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/errors.py), [`kernel.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/kernel.py), [`menu.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/menu.py), [`__main__.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/__main__.py)), **M2** Real-Thread Synchronization Lab ([`sync_lab.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/sync_lab.py)), **M5** Live Linux `/proc` & CFS Kernel Probe ([`probe.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/probe.py)), System Integration, Docs & Reports | ~35% | `test_m2_sync.py`, `test_m5_probe.py`, `test_integration.py` |
| **Member 2** | `Ayesha Saleh (242893)` | **M0** Process Table & REPL Shell ([`pcb.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/pcb.py), [`shell.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/shell.py), [`workloads/sample.csv`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/workloads/sample.csv)) & **M4** Contiguous Memory, Paging & TLB ([`memory.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/memory.py)) | ~32% | `test_m0_pcb.py`, `test_m0_shell.py`, `test_m4_memory.py` |
| **Member 3** | `Ibrahim Asad Khan (242879)` | **M1** Discrete-Time CPU Scheduler ([`scheduler.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/scheduler.py)), **M3** Banker's Safety & Deadlock Detection ([`banker.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/banker.py), [`workloads/bankers.txt`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/workloads/bankers.txt)), **M6** Benchmarking & Plots ([`bench.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/bench.py), [`analysis.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/analysis.py)) | ~33% | `test_m1_scheduler.py`, `test_m3_banker.py`, `test_m6_bench.py` |

---

## Project Structure

```text
MiniOS/
├── minios/
│   ├── __init__.py       # Core package exports (CommandResult, MiniOSError, PCB, ProcessState, ProcessTable)
│   ├── __main__.py       # CLI entry point: Unified Menu (default), --shell, --script, --seed, probe, bench
│   ├── errors.py         # MiniOSError and CommandResult (C6 error formatting)
│   ├── kernel.py         # MiniOSKernel subsystem registry and 24-command dispatcher
│   ├── menu.py           # Unified interactive menu-driven terminal loop across M0–M6
│   ├── shell.py          # Crash-proof MiniOSShell REPL and script runner
│   ├── pcb.py            # ProcessState, PCB, ProcessTable, CSV loader, fork tree, log
│   ├── scheduler.py      # Discrete-tick CPU scheduler (FCFS, SJF, SRTF, RR, Priority, MLFQ, --animate)
│   ├── sync_lab.py       # Real OS thread sync demos (Bounded-Buffer, Race, Philosophers, Readers-Writers)
│   ├── banker.py         # Banker's safety/request algorithm and Wait-For Graph deadlock detection
│   ├── memory.py         # Contiguous allocation (first/best/worst), paging, 4-entry LRU TLB, FIFO/LRU/OPT/Belady
│   ├── probe.py          # Linux /proc/<pid> & CFS kernel validation probe (taskset, nice, system snapshot)
│   └── bench.py          # Synthetic workloads, multi-seed sweeps, Jain's fairness, Little's Law, starvation demo
├── analysis.py           # Statistical summary (95% CI, policy recommendations) and matplotlib plot generator
├── workloads/
│   ├── sample.csv        # Standard M0/M1 verification workload (P1..P4)
│   └── bankers.txt       # Standard M3 Banker's algorithm matrix file
├── results/
│   ├── bench.csv         # Generated M6 benchmark dataset (300 rows)
│   ├── probe.csv         # Generated M5 Linux kernel probe telemetry (6 rows)
│   ├── system.txt        # Captured uname -r, ps, and pstree -p snapshot
│   └── plots/            # Generated M6 matplotlib PNG plots (avg_wt_by_algo, rr_quantum_sweep, metrics_tradeoff)
├── tests/                # 87 automated unittest cases across 9 test files (M0–M6 + integration)
│   ├── test_m0_pcb.py
│   ├── test_m0_shell.py
│   ├── test_m1_scheduler.py
│   ├── test_m2_sync.py
│   ├── test_m3_banker.py
│   ├── test_m4_memory.py
│   ├── test_m5_probe.py
│   ├── test_m6_bench.py
│   └── test_integration.py
├── .gitignore            # Ignores __pycache__/, *.pyc, virtualenvs
├── README.md             # Usage guide, team distribution, command reference, test guide, limitations
├── changes.md            # Architectural & implementation changes vs. plan and manual
├── explanation_of_features.md  # Deep-dive OS theory, line-by-line code guide, and modification playbook
├── PROGRESS_REPORT.pdf   # Formal academic progress report (verified against international standards)
└── REPORT.pdf            # Final 6-page technical project report (Air University format)
```

---

## Quick Start & How to Run

### 1. Unified Interactive Menu (Default)
Run one command to open the interactive control panel with numbered menus for every module (M0–M6) plus the classic shell:
```bash
python3 -m minios
```

### 2. Classic Typed Shell (`minios> ` REPL)
```bash
python3 -m minios --shell
```

### 3. Scripted Execution & Seeded Mode
Run a batch script of MiniOS commands (blank lines and `#` comments are ignored) and exit cleanly:
```bash
python3 -m minios --script commands.txt --seed 42
```

### 4. M5 Linux Kernel Probe
Run the live Linux `/proc` & CFS experiment (writes `results/probe.csv` and `results/system.txt`):
```bash
python3 -m minios probe
python3 -m minios probe --no-pin --duration 2.0 --policy SCHED_BATCH
python3 -m minios probe --compare-cores
```

### 5. M6 Benchmarking & Statistical Analysis
```bash
python3 -m minios bench --seeds 10 --processes 50 --seed 0
python3 analysis.py --dry-run   # Pure stdlib stats, 95% CIs, Little's Law, recommendations
python3 analysis.py             # Generates PNG charts in results/plots/
```

### 6. Automated Test Suite (87 Tests)
```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

---

## How to Test Every Component Interactively

Launch the unified terminal:
```bash
python3 -m minios
```
Select each numbered module from the main menu to test all features in a loop (press `Enter` to accept built-in defaults, or `[8]` anytime for typed `minios> ` commands):

1. **[1] M0 — Process Management**: Load `workloads/sample.csv`, print the PCB table (`ps` with `FIRST_RUN`/`FINISH`/`PPID`), spawn/fork/kill processes, view `ps --tree`, inspect the state-transition log, or reset kernel state.
2. **[2] M1 — CPU Scheduler**: Run `FCFS` (`5.75 / 11.25 / 5.75 / 3`), `SJF` (`5.25 / 10.75 / 5.25 / 3`), `SRTF` (`5.00 / 10.50 / 4.25 / 4`), `Round Robin (q=4)` (`9.25 / 14.75 / 4.00 / 6`), `Priority` (with `--preempt` / `--aging`), and `MLFQ` with optional live `--animate` playback.
3. **[3] M2 — Synchronization Lab**: Run `Bounded-Buffer` (size 5), `Race Condition` (lost updates unlocked vs. `2,000,000` locked), `Dining Philosophers` (deadlock-free vs. `--deadlock` watchdog cycle detector), and `Readers-Writers` (writer priority).
4. **[4] M3 — Banker's Algorithm & Deadlock Detection**: Load `workloads/bankers.txt` (`SAFE: <P1,P3,P4,P0,P2>`), test resource requests (`GRANTED` vs. `DENIED`), and run Wait-For Graph deadlock detection (`detect`).
5. **[5] M4 — Memory & Virtual Memory**: Initialize contiguous memory, test `First`/`Best`/`Worst Fit` allocations, free blocks with hole coalescing, set page size (`4096`) and page tables (`5 2 7 1`), translate `9000` (`PAGE=2 OFFSET=808 FRAME=7 PHYSICAL=29480`) and `16400` (`INVALID`), inspect 4-entry LRU TLB/EAT, and run `FIFO`/`LRU`/`OPT`/Belady's anomaly.
6. **[6] M5 — Linux Kernel Probe**: Run the 6-worker `/proc` & CFS experiment (1-core `taskset -c 0` or `--compare-cores`) and inspect `results/probe.csv` & `results/system.txt`.
7. **[7] M6 — Benchmarking & Analysis**: Run the 300-run benchmark sweep (`results/bench.csv`), print the 95% CI statistical summary, and render PNG plots to `results/plots/`.

---

## Complete Command Reference

| Module | Command & Syntax | Description |
| :--- | :--- | :--- |
| **M0** | `help [command]` | Show all commands or usage for a specific command. |
| **M0** | `load <file>` | Load and validate a workload CSV (`pid,name,arrival,burst,priority`). |
| **M0** | `ps [--tree]` | Display PCB table (`PID NAME STATE ARRIVAL BURST REMAINING PRIORITY FIRST_RUN FINISH PPID`) or ASCII fork tree. |
| **M0** | `spawn <name> <arrival> <burst> <priority>` | Create a new process and admit it to `READY`. |
| **M0** | `fork <pid>` | Fork an existing non-terminated PCB into a child PCB. |
| **M0** | `kill <pid>` | Transition an active process to `TERMINATED`. |
| **M0** | `log` | Print chronological state transition history. |
| **M0** | `reset` | Reset process table, Banker state, contiguous memory, paging, and TLB. |
| **M0** | `exit` | Exit the interactive or scripted shell. |
| **M1** | `sched <algo> [quantum] [--preempt] [--aging] [--animate]` | Run discrete-tick scheduler (`fcfs`, `sjf`, `srtf`, `rr`, `priority`, `mlfq`) and display Gantt chart + metrics. |
| **M2** | `sync <problem> [threads] [seconds] [--deadlock]` | Run real multithreaded sync lab (`bounded-buffer`, `race`, `philosophers`, `readers-writers`). |
| **M3** | `bankers <file>` | Load `available`, `allocation`, `max` matrices; print `Need` and `SAFE: <...>` or `UNSAFE`. |
| **M3** | `request <pid> <r1 r2 ...>` | Evaluate a 0-based process resource request (`GRANTED` or `DENIED (...)` with rollback). |
| **M3** | `detect` | Run deadlock detection on the loaded matrices and render Wait-For Graph & cycles. |
| **M4** | `mem [init <KB>]` | Initialize contiguous memory pool or print memory map & external fragmentation. |
| **M4** | `malloc <pid> <KB> <first\|best\|worst>` | Allocate contiguous memory block for `pid`. |
| **M4** | `free <pid>` | Free memory held by `pid` and coalesce adjacent free holes. |
| **M4** | `pagesize <bytes>` | Configure paging frame/page size in bytes (clears TLB). |
| **M4** | `pagetable <pid> <f0 f1 ...>` | Register frame mappings for `pid`. |
| **M4** | `translate <pid> <logical> [--tlb]` | Translate logical address (`PAGE=... OFFSET=... FRAME=... PHYSICAL=...` or `INVALID`), optionally using 4-entry LRU TLB. |
| **M4** | `tlb [reset]` | Display TLB hits/misses, hit ratio, EAT (ns), and entries, or reset TLB counters/cache. |
| **M4** | `pagerep <fifo\|lru\|opt\|belady> [frames] [ref...]` | Simulate page replacement trace or demonstrate Belady's anomaly under FIFO. |
| **M5** | `probe [--no-pin] [--duration S] [--policy P] [--compare-cores]` | Run live Linux `/proc` & CFS experiment and generate `results/probe.csv` & `results/system.txt`. |
| **M6** | `bench [--seeds N] [--processes M]` | Run M6 synthetic benchmark sweep and write `results/bench.csv`. |

---

## Known Limitations

1. **PNG Plotting Dependencies (`analysis.py`)**: Generating the three PNG charts in `results/plots/` (`avg_wt_by_algo.png`, `rr_quantum_sweep.png`, `metrics_tradeoff.png`) requires `pandas` and `matplotlib` (installed via `python3-pandas` and `python3-matplotlib` on Ubuntu/Mint). On machines without them, `python3 analysis.py --dry-run` still prints the full stdlib statistical summary.
2. **Real-Time Scheduling Privileges (`M5 probe --policy SCHED_RR|SCHED_FIFO`)**: Applying real-time Linux scheduling policies via `os.sched_setscheduler()` requires elevated privileges (`CAP_SYS_NICE` or `root`). Without those privileges, `probe` catches `OSError` (`EPERM`), falls back cleanly to `SCHED_OTHER`, and records a `Note:` in the output.
3. **Linux `/proc` Requirement (M5)**: `minios/probe.py` reads `/proc/<pid>/status` and `/proc/<pid>/stat` and uses `os.sched_setaffinity`, `taskset`, `uname`, `ps`, and `pstree -p`; M5 is therefore Linux-specific (whereas M0–M4 and M6 are cross-platform pure Python).
4. **No Memory Compaction Command (M4)**: `ContiguousMemoryManager` implements adjacent-hole coalescing on `free()` and external fragmentation reporting, but does not expose a `compact` command to relocate allocated segments.
5. **CLI `--script` vs. Subcommands**: `--script` cannot be combined in the same invocation as the `probe` or `bench` direct CLI subcommands (rejected with `ERR SYNTAX`). To run `probe` or `bench` from a script, place `probe` or `bench` commands directly inside the script file passed to `--script`.
