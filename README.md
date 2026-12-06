# MiniOS — Operating Systems Lab Simulator & Linux Kernel Probe

**MiniOS** is a modular Python 3 command-line operating system simulator and Linux kernel validation suite covering Process Management (M0), CPU Scheduling (M1), Real Multithreaded Synchronization (M2), Deadlock Avoidance & Detection (M3), Memory & Virtual Memory Management (M4), Linux `/proc` & CFS Kernel Probing (M5), and Multi-Workload Benchmarking & Statistical Analysis (M6).

- **Core Dependencies**: Python **3.10+** standard library only (`minios/` requires zero external packages; verified on Python 3.12.3).
- **Optional Plotting Dependencies**: `pandas` and `matplotlib` (used only by [`analysis.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/analysis.py) when generating PNG charts).

---

## Team Members & Work Distribution (3 Members)

| Role | Member Name / Roll No | Assigned Modules & Files | Share | Verification Ownership |
| :--- | :--- | :--- | :---: | :--- |
| **Team Lead** | `Muhammad Ali Hassan (242852)` *(GitHub: `Ali-Hassan-18`, `ah282672@gmail.com`)* | Architecture & Core Kernel ([`errors.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/errors.py), [`kernel.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/kernel.py), [`shell.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/shell.py), [`__main__.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/__main__.py)), **M0** ([`pcb.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/pcb.py)), **M1** ([`scheduler.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/scheduler.py)), Documentation & Reports | ~35% | `test_m0_pcb.py`, `test_m0_shell.py`, `test_m1_scheduler.py`, `test_integration.py` |
| **Member 2** | `Ayesha Saleh (242893)` | **M2** Real-Thread Synchronization Lab ([`sync_lab.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/sync_lab.py)) & **M3** Deadlock Avoidance/Detection ([`banker.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/banker.py), [`workloads/bankers.txt`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/workloads/bankers.txt)) | ~32% | `test_m2_sync.py`, `test_m3_banker.py` |
| **Member 3** | `Ibrahim Asad Khan (242879)` | **M4** Memory & Virtual Memory ([`memory.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/memory.py)), **M5** Linux `/proc` Probe ([`probe.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/probe.py)), **M6** Benchmarking & Analysis ([`bench.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/bench.py), [`analysis.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/analysis.py)) | ~33% | `test_m4_memory.py`, `test_m5_probe.py`, `test_m6_bench.py` |

---

## Project Structure

```text
MiniOS/
├── minios/
│   ├── __init__.py       # Core package exports (CommandResult, MiniOSError, PCB, ProcessState, ProcessTable)
│   ├── __main__.py       # CLI entry point: REPL, --script, --seed, probe, bench
│   ├── errors.py         # MiniOSError and CommandResult (C6 error formatting)
│   ├── kernel.py         # MiniOSKernel subsystem registry and 24-command dispatcher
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
├── tests/                # 9 unittest modules (87 automated tests)
├── .gitignore            # Ignores __pycache__/, *.pyc, virtualenvs
├── README.md             # Usage guide, team distribution, command reference, test guide, limitations
├── changes.md            # Architectural & implementation changes vs. plan and manual
├── explanation_of_features.md  # Deep-dive OS theory, line-by-line code guide, and modification playbook
├── PROGRESS_REPORT.pdf   # Formal academic progress report (verified against international standards)
└── REPORT.pdf            # Final 6-page technical project report (Air University format)
```

---

## Quick Start & How to Run

### 1. Interactive Shell Mode
```bash
python3 -m minios
```

### 2. Scripted Execution & Seeded Mode
Run a batch script of MiniOS commands (blank lines and `#` comments are ignored) and exit cleanly:
```bash
python3 -m minios --script commands.txt --seed 42
```

### 3. M5 Linux Kernel Probe
Run the live Linux `/proc` & CFS experiment (writes `results/probe.csv` and `results/system.txt`):
```bash
python3 -m minios probe
python3 -m minios probe --no-pin --duration 2.0 --policy SCHED_BATCH
python3 -m minios probe --compare-cores
```

### 4. M6 Benchmarking & Statistical Analysis
```bash
python3 -m minios bench --seeds 10 --processes 50 --seed 0
python3 analysis.py --dry-run   # Pure stdlib stats, 95% CIs, Little's Law, recommendations
python3 analysis.py             # Generates PNG charts in results/plots/ (requires pandas & matplotlib)
```

---

## How to Test Every Component

### Automated Test Suite (All Components)
Run all **87 automated tests** across all 9 test modules (zero external packages required):
```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```

### Component-by-Component Unit & Interactive Verification

1. **M0 — Shell, Process Table & Error Handling**
   - Automated:
     ```bash
     python3 -m unittest tests/test_m0_pcb.py tests/test_m0_shell.py -v
     ```
   - Interactive REPL check (`python3 -m minios`):
     ```text
     load workloads/sample.csv
     ps
     spawn Worker 2 4 1
     fork 5
     ps --tree
     kill 6
     log
     bad_command
     spawn "unclosed
     reset
     ```
     *Expected*: `ps` shows `PID NAME STATE ARRIVAL BURST REMAINING PRIORITY FIRST_RUN FINISH PPID`; `ps --tree` renders ASCII branches; invalid commands print `ERR <code>: <message>` without crashing.

2. **M1 — Discrete CPU Scheduler (`fcfs`, `sjf`, `srtf`, `rr`, `priority`, `mlfq`, `--animate`)**
   - Automated:
     ```bash
     python3 -m unittest tests/test_m1_scheduler.py -v
     ```
   - Interactive REPL check:
     ```text
     load workloads/sample.csv
     sched fcfs
     sched sjf
     sched srtf
     sched rr 4
     sched priority --preempt --aging
     sched mlfq
     sched rr 4 --animate
     ```
     *Expected*: `fcfs` prints `AVG_WT=5.75 AVG_TAT=11.25 AVG_RT=5.75 CPU_UTIL=100.00% THROUGHPUT=0.18 SWITCHES=3`; `sjf` prints `5.25/10.75/5.25/3`; `srtf` prints `5.00/10.50/4.25/4`; `rr 4` prints `9.25/14.75/4.00/6`.

3. **M2 — Real-Thread Synchronization Lab**
   - Automated:
     ```bash
     python3 -m unittest tests/test_m2_sync.py -v
     ```
   - Interactive REPL check:
     ```text
     sync bounded-buffer 2 1.0
     sync race
     sync philosophers 5 1.0
     sync philosophers 5 1.0 --deadlock
     sync readers-writers 5 1.0
     ```
     *Expected*: `bounded-buffer` reports `Max Buffer Occupancy: 5/5 | Violations: 0`; `race` shows lost updates without lock vs. `2,000,000` with lock (`0` lost); `philosophers` shows every philosopher eats (`YES`); `--deadlock` detects and prints `Wait-For Cycle: P0 -> P1 -> ... -> P0`.

4. **M3 — Deadlock Avoidance & Detection (Banker's Algorithm)**
   - Automated:
     ```bash
     python3 -m unittest tests/test_m3_banker.py -v
     ```
   - Interactive REPL check:
     ```text
     bankers workloads/bankers.txt
     request 1 1 0 2
     request 4 9 0 0
     request 0 3 3 0
     request 0 0 2 0
     detect
     ```
     *Expected*: `SAFE: <P1,P3,P4,P0,P2>`; requests print `GRANTED`, `DENIED (exceeds need)`, `DENIED (insufficient available)`, and `DENIED (unsafe state)`.

5. **M4 — Memory & Virtual Memory Management**
   - Automated:
     ```bash
     python3 -m unittest tests/test_m4_memory.py -v
     ```
   - Interactive REPL check:
     ```text
     mem init 1000
     malloc 1 200 first
     malloc 2 300 first
     free 1
     malloc 3 150 best
     mem
     pagesize 4096
     pagetable 1 5 2 7 1
     translate 1 9000 --tlb
     translate 1 16400 --tlb
     translate 1 9000 --tlb
     tlb
     pagerep lru 3 7 0 1 2 0 3 0 4 2 3 0 3 2
     pagerep belady
     ```
     *Expected*: `translate 1 9000` outputs `PAGE=2 OFFSET=808 FRAME=7 PHYSICAL=29480`; `translate 1 16400` outputs `INVALID: page beyond page table`; `pagerep belady` shows `9` faults (3 frames) vs. `10` faults (4 frames).

6. **M5 — Ubuntu Linux Kernel Probe**
   - Automated:
     ```bash
     python3 -m unittest tests/test_m5_probe.py -v
     ```
   - CLI check:
     ```bash
     python3 -m minios probe
     cat results/probe.csv
     head -n 25 results/system.txt
     ```
     *Expected*: 6 rows (`cpu`/`io` x `nice` 0/5/10 pinned to core `0`), higher `nonvoluntary_ctxt_switches` on CPU workers vs. higher `voluntary_ctxt_switches` on I/O workers.

7. **M6 — Benchmarking & Statistical Analysis + Full End-to-End Integration**
   - Automated:
     ```bash
     python3 -m unittest tests/test_m6_bench.py tests/test_integration.py -v
     ```
   - CLI check:
     ```bash
     python3 -m minios bench
     python3 analysis.py --dry-run
     ```
     *Expected*: 300 rows in `results/bench.csv`, per-workload policy recommendations with 95% CIs, Little's Law `HOLDS`, and Starvation/Aging summary (`80 -> 40` ticks).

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

1. **PNG Plotting Dependencies (`analysis.py`)**: Generating the three PNG charts in `results/plots/` (`avg_wt_by_algo.png`, `rr_quantum_sweep.png`, `metrics_tradeoff.png`) requires `pandas` and `matplotlib`, which are not installed in the default system Python environment here. Use `python3 analysis.py --dry-run` for full stdlib statistical output, or install `pandas` and `matplotlib` in a virtual environment to render PNGs.
2. **Real-Time Scheduling Privileges (`M5 probe --policy SCHED_RR|SCHED_FIFO`)**: Applying real-time Linux scheduling policies via `os.sched_setscheduler()` requires elevated privileges (`CAP_SYS_NICE` or `root`). Without those privileges, `probe` catches `OSError` (`EPERM`), falls back cleanly to `SCHED_OTHER`, and records a `Note:` in the output.
3. **Linux `/proc` Requirement (M5)**: `minios/probe.py` reads `/proc/<pid>/status` and `/proc/<pid>/stat` and uses `os.sched_setaffinity`, `taskset`, `uname`, `ps`, and `pstree -p`; M5 is therefore Linux-specific (whereas M0–M4 and M6 are cross-platform pure Python).
4. **No Memory Compaction Command (M4)**: `ContiguousMemoryManager` implements adjacent-hole coalescing on `free()` and external fragmentation reporting, but does not expose a `compact` command to relocate allocated segments.
5. **CLI `--script` vs. Subcommands**: `--script` cannot be combined in the same invocation as the `probe` or `bench` direct CLI subcommands (rejected with `ERR SYNTAX`). To run `probe` or `bench` from a script, place `probe` or `bench` commands directly inside the script file passed to `--script`.
