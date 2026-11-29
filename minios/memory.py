"""M4 Memory Management: Contiguous Allocation and Paging / Virtual Memory."""

from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Sequence


def _validate_positive_int(value: int, name: str) -> int:
    """Validate that value is a strictly positive integer (excluding bool)."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer, got {value!r}")
    return value


def _validate_non_negative_int(value: int, name: str) -> int:
    """Validate that value is a non-negative integer (excluding bool)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {value!r}")
    return value


@dataclass
class MemorySegment:
    """Represents a contiguous memory block (allocated to a PID or FREE)."""

    start: int
    size: int
    pid: int | None = None

    @property
    def end(self) -> int:
        """Return exclusive end address of this segment in KB."""
        return self.start + self.size

    @property
    def is_free(self) -> bool:
        """Return True if this segment is an unallocated hole."""
        return self.pid is None


class ContiguousMemoryManager:
    """Manages contiguous memory allocation with First-Fit, Best-Fit, and Worst-Fit."""

    def __init__(self, size_kb: int | None = None) -> None:
        self.total_size_kb: int = 0
        self.segments: list[MemorySegment] = []
        if size_kb is not None:
            self.init_memory(size_kb)

    def init_memory(self, size_kb: int) -> str:
        """Initialize contiguous memory with a single free hole of size_kb."""
        _validate_positive_int(size_kb, "Memory size (KB)")
        self.total_size_kb = size_kb
        self.segments = [MemorySegment(start=0, size=size_kb, pid=None)]
        return f"Initialized {size_kb} KB contiguous memory"

    def _require_initialized(self) -> None:
        if self.total_size_kb <= 0 or not self.segments:
            raise ValueError("Memory is not initialized; call init_memory(size_kb) first.")

    def _select_hole_index(self, size_kb: int, strategy: str) -> int | None:
        # Lecture 12-13 (Ch. 8): Dynamic Storage Allocation (First-Fit, Best-Fit, Worst-Fit)
        candidates = [
            (idx, seg)
            for idx, seg in enumerate(self.segments)
            if seg.is_free and seg.size >= size_kb
        ]
        if not candidates:
            return None
        if strategy == "first":
            return candidates[0][0]
        if strategy == "best":
            return min(candidates, key=lambda item: (item[1].size, item[1].start))[0]
        if strategy == "worst":
            return max(candidates, key=lambda item: (item[1].size, -item[1].start))[0]
        raise ValueError(f"Unknown allocation strategy {strategy!r}; expected first, best, or worst.")

    def malloc(self, pid: int, size_kb: int, strategy: str = "first") -> str:
        """Allocate size_kb contiguous memory for pid using first, best, or worst fit."""
        # Lecture 12-13 (Ch. 8): Contiguous Memory Allocation & Hole Splitting
        self._require_initialized()
        _validate_non_negative_int(pid, "PID")
        _validate_positive_int(size_kb, "Allocation size (KB)")
        if not isinstance(strategy, str):
            raise ValueError(f"Strategy must be a string, got {strategy!r}")
        norm_strategy = strategy.strip().lower()
        if norm_strategy not in ("first", "best", "worst"):
            raise ValueError(
                f"Invalid strategy {strategy!r}; expected 'first', 'best', or 'worst'."
            )

        if any(seg.pid == pid for seg in self.segments):
            raise ValueError(f"Duplicate PID {pid}: process already holds allocated memory.")

        hole_idx = self._select_hole_index(size_kb, norm_strategy)
        if hole_idx is None:
            raise ValueError(
                f"Insufficient contiguous space for PID {pid} ({size_kb} KB requested)."
            )

        hole = self.segments[hole_idx]
        alloc_start = hole.start
        if hole.size == size_kb:
            hole.pid = pid
        else:
            allocated = MemorySegment(start=alloc_start, size=size_kb, pid=pid)
            remainder = MemorySegment(
                start=alloc_start + size_kb,
                size=hole.size - size_kb,
                pid=None,
            )
            self.segments[hole_idx : hole_idx + 1] = [allocated, remainder]

        return (
            f"Allocated {size_kb} KB to PID {pid} at "
            f"[{alloc_start}, {alloc_start + size_kb}) ({norm_strategy}-fit)"
        )

    def free(self, pid: int) -> str:
        """Release memory allocated to pid and coalesce adjacent free holes."""
        # Lecture 12-13 (Ch. 8): Deallocation & Adjacent Hole Coalescing
        self._require_initialized()
        _validate_non_negative_int(pid, "PID")

        freed_kb = 0
        for seg in self.segments:
            if seg.pid == pid:
                freed_kb += seg.size
                seg.pid = None

        if freed_kb == 0:
            raise ValueError(f"PID {pid} has no allocated memory block.")

        self._coalesce_holes()
        return f"Freed {freed_kb} KB from PID {pid}"

    def _coalesce_holes(self) -> None:
        # Lecture 12-13 (Ch. 8): Coalescing Contiguous Free Holes
        merged: list[MemorySegment] = []
        for seg in self.segments:
            if merged and merged[-1].is_free and seg.is_free:
                merged[-1] = MemorySegment(
                    start=merged[-1].start,
                    size=merged[-1].size + seg.size,
                    pid=None,
                )
            else:
                merged.append(seg)
        self.segments = merged

    def get_fragmentation(self) -> dict[str, int]:
        """Return external fragmentation metrics in KB (sum of holes and largest hole)."""
        self._require_initialized()
        holes = [seg.size for seg in self.segments if seg.is_free]
        total_free = sum(holes)
        largest_hole = max(holes) if holes else 0
        return {
            "total_free_kb": total_free,
            "external_fragmentation_kb": total_free,
            "largest_hole_kb": largest_hole,
            "hole_count": len(holes),
        }

    def format_mem_map(self) -> str:
        """Format the memory map and external fragmentation statistics as a string."""
        # Lecture 12-13 (Ch. 8): Memory Map & External Fragmentation Reporting
        self._require_initialized()
        lines = [
            f"Memory Map (Total: {self.total_size_kb} KB)",
            f"{'START':<8} {'END':<8} {'SIZE(KB)':<10} {'STATUS'}",
        ]
        for seg in self.segments:
            status = "FREE" if seg.is_free else f"PID {seg.pid}"
            lines.append(f"{seg.start:<8} {seg.end:<8} {seg.size:<10} {status}")

        frag = self.get_fragmentation()
        lines.append(
            "External Fragmentation: "
            f"{frag['external_fragmentation_kb']} KB "
            f"(Sum of holes: {frag['total_free_kb']} KB, "
            f"Largest hole: {frag['largest_hole_kb']} KB, "
            f"Holes: {frag['hole_count']})"
        )
        return "\n".join(lines)


@dataclass
class PageReplacementResult:
    """Stores page replacement simulation metrics and per-step trace."""

    algo: str
    frames: int
    ref_string: list[int]
    faults: int
    hits: int
    steps: list[dict[str, object]]

    @property
    def fault_rate(self) -> float:
        """Return ratio of page faults to total references."""
        return self.faults / len(self.ref_string) if self.ref_string else 0.0

    def format(self) -> str:
        """Format step-by-step page replacement trace and summary."""
        # Lecture 15-16 (Ch. 9): Page Replacement Trace Formatting
        lines = [
            f"Page Replacement ({self.algo.upper()}, frames={self.frames})",
            f"{'STEP':<6} {'PAGE':<6} {'RESULT':<8} {'EVICTED':<9} {'FRAMES'}",
        ]
        for step in self.steps:
            result = "HIT" if step["hit"] else "FAULT"
            evicted = "-" if step["evicted"] is None else str(step["evicted"])
            frames_str = "[" + ", ".join(str(p) for p in step["frames"]) + "]"  # type: ignore[union-attr]
            lines.append(
                f"{step['step']:<6} {step['page']:<6} {result:<8} {evicted:<9} {frames_str}"
            )
        lines.append(
            f"Total References: {len(self.ref_string)}, "
            f"Page Faults: {self.faults}, Hits: {self.hits}, "
            f"Fault Rate: {self.fault_rate:.2%}"
        )
        return "\n".join(lines)

    def __str__(self) -> str:
        return self.format()


def _run_fifo_replacement(frames: int, ref_string: Sequence[int]) -> PageReplacementResult:
    """Simulate FIFO page replacement."""
    # Lecture 15-16 (Ch. 9): FIFO Page Replacement Algorithm
    slots: list[int] = []
    queue: deque[int] = deque()
    steps: list[dict[str, object]] = []
    faults = 0
    hits = 0

    for idx, page in enumerate(ref_string, start=1):
        evicted: int | None = None
        if page in slots:
            hits += 1
            hit = True
        else:
            faults += 1
            hit = False
            if len(slots) < frames:
                slots.append(page)
            else:
                evicted = queue.popleft()
                victim_pos = slots.index(evicted)
                slots[victim_pos] = page
            queue.append(page)
        steps.append(
            {
                "step": idx,
                "page": page,
                "hit": hit,
                "fault": not hit,
                "frames": list(slots),
                "evicted": evicted,
            }
        )

    return PageReplacementResult(
        algo="fifo",
        frames=frames,
        ref_string=list(ref_string),
        faults=faults,
        hits=hits,
        steps=steps,
    )


def _run_lru_replacement(frames: int, ref_string: Sequence[int]) -> PageReplacementResult:
    """Simulate Least Recently Used (LRU) page replacement."""
    # Lecture 15-16 (Ch. 9): LRU Page Replacement Algorithm
    slots: list[int] = []
    last_used: dict[int, int] = {}
    steps: list[dict[str, object]] = []
    faults = 0
    hits = 0

    for idx, page in enumerate(ref_string, start=1):
        evicted: int | None = None
        if page in slots:
            hits += 1
            hit = True
        else:
            faults += 1
            hit = False
            if len(slots) < frames:
                slots.append(page)
            else:
                evicted = min(slots, key=lambda p: last_used[p])
                victim_pos = slots.index(evicted)
                slots[victim_pos] = page
                del last_used[evicted]
        last_used[page] = idx
        steps.append(
            {
                "step": idx,
                "page": page,
                "hit": hit,
                "fault": not hit,
                "frames": list(slots),
                "evicted": evicted,
            }
        )

    return PageReplacementResult(
        algo="lru",
        frames=frames,
        ref_string=list(ref_string),
        faults=faults,
        hits=hits,
        steps=steps,
    )


def _run_opt_replacement(frames: int, ref_string: Sequence[int]) -> PageReplacementResult:
    """Simulate Belady's Optimal (OPT) page replacement."""
    # Lecture 15-16 (Ch. 9): Optimal (OPT / MIN) Page Replacement Algorithm
    slots: list[int] = []
    steps: list[dict[str, object]] = []
    faults = 0
    hits = 0

    for idx, page in enumerate(ref_string):
        evicted: int | None = None
        if page in slots:
            hits += 1
            hit = True
        else:
            faults += 1
            hit = False
            if len(slots) < frames:
                slots.append(page)
            else:
                future = ref_string[idx + 1 :]
                evicted = max(
                    slots,
                    key=lambda p: future.index(p) if p in future else len(ref_string) + 1,
                )
                victim_pos = slots.index(evicted)
                slots[victim_pos] = page
        steps.append(
            {
                "step": idx + 1,
                "page": page,
                "hit": hit,
                "fault": not hit,
                "frames": list(slots),
                "evicted": evicted,
            }
        )

    return PageReplacementResult(
        algo="opt",
        frames=frames,
        ref_string=list(ref_string),
        faults=faults,
        hits=hits,
        steps=steps,
    )


def page_replacement(algo: str, frames: int, ref_string: Sequence[int]) -> PageReplacementResult:
    """Run FIFO, LRU, or OPT page replacement on a reference string."""
    # Lecture 15-16 (Ch. 9): Virtual Memory Page Replacement Dispatcher
    if not isinstance(algo, str):
        raise ValueError(f"Algorithm must be a string, got {algo!r}")
    norm_algo = algo.strip().lower()
    _validate_positive_int(frames, "Frame count")
    if isinstance(ref_string, (str, bytes)) or not isinstance(ref_string, Sequence):
        raise ValueError("Reference string must be a sequence of page integers.")
    validated_ref = [_validate_non_negative_int(p, "Reference page") for p in ref_string]

    runners = {
        "fifo": _run_fifo_replacement,
        "lru": _run_lru_replacement,
        "opt": _run_opt_replacement,
    }
    if norm_algo not in runners:
        raise ValueError(f"Invalid algorithm {algo!r}; expected 'fifo', 'lru', or 'opt'.")
    return runners[norm_algo](frames, validated_ref)


def demonstrate_belady_anomaly(
    ref_string: Sequence[int] | None = None,
    small_frames: int = 3,
    large_frames: int = 4,
) -> dict[str, object]:
    """Demonstrate Belady's anomaly where FIFO incurs more faults with more frames."""
    # Lecture 15-16 (Ch. 9): Belady's Anomaly under FIFO Page Replacement
    if ref_string is None:
        ref_string = [1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5]
    _validate_positive_int(small_frames, "small_frames")
    _validate_positive_int(large_frames, "large_frames")
    if small_frames >= large_frames:
        raise ValueError("small_frames must be strictly less than large_frames.")

    small_res = page_replacement("fifo", small_frames, ref_string)
    large_res = page_replacement("fifo", large_frames, ref_string)
    anomaly = large_res.faults > small_res.faults
    summary = (
        f"Belady's Anomaly ({'OBSERVED' if anomaly else 'NOT OBSERVED'}): "
        f"FIFO with {small_frames} frames = {small_res.faults} faults vs "
        f"{large_frames} frames = {large_res.faults} faults "
        f"on {list(ref_string)}"
    )
    return {
        "ref_string": list(ref_string),
        "small_frames": small_frames,
        "large_frames": large_frames,
        "small_result": small_res,
        "large_result": large_res,
        "anomaly_observed": anomaly,
        "summary": summary,
    }


class PagedMemoryManager:
    """Manages paging address translation, 4-entry LRU TLB, and page replacement."""

    DEFAULT_TLB_TIME_NS = 10.0
    DEFAULT_MEM_TIME_NS = 100.0

    def __init__(self, pagesize: int | None = None, tlb_capacity: int = 4) -> None:
        _validate_positive_int(tlb_capacity, "TLB capacity")
        self.pagesize: int | None = None
        self.pagetables: dict[int, list[int]] = {}
        self.tlb_capacity: int = tlb_capacity
        self._tlb: OrderedDict[tuple[int, int], int] = OrderedDict()
        self.tlb_hits: int = 0
        self.tlb_misses: int = 0
        if pagesize is not None:
            self.set_pagesize(pagesize)

    def set_pagesize(self, bytes_size: int) -> str:
        """Configure page size in bytes (must be a positive integer)."""
        _validate_positive_int(bytes_size, "Page size (bytes)")
        self.pagesize = bytes_size
        self._tlb.clear()
        return f"Page size set to {bytes_size} bytes"

    def set_pagetable(self, pid: int, frames: Sequence[int]) -> str:
        """Set or replace the page table (list of frame numbers) for pid."""
        _validate_non_negative_int(pid, "PID")
        if isinstance(frames, (str, bytes)) or not isinstance(frames, Sequence):
            raise ValueError("Page table frames must be a sequence of frame numbers.")
        validated = [_validate_non_negative_int(f, "Frame number") for f in frames]
        self.pagetables[pid] = validated
        for key in [k for k in self._tlb if k[0] == pid]:
            del self._tlb[key]
        return f"Page table for PID {pid} set ({len(validated)} pages)"

    def reset_tlb(self) -> None:
        """Clear TLB entries and reset hit/miss counters."""
        self._tlb.clear()
        self.tlb_hits = 0
        self.tlb_misses = 0

    def _lookup_frame_with_tlb(self, pid: int, page: int, table: list[int]) -> int:
        # Lecture 14 (Ch. 8): Translation Lookaside Buffer (TLB) with LRU Replacement
        key = (pid, page)
        if key in self._tlb:
            self.tlb_hits += 1
            self._tlb.move_to_end(key)
            return self._tlb[key]

        self.tlb_misses += 1
        frame = table[page]
        if len(self._tlb) >= self.tlb_capacity:
            self._tlb.popitem(last=False)
        self._tlb[key] = frame
        return frame

    def translate(self, pid: int, logical_addr: int, use_tlb: bool = False) -> str:
        """Translate logical address to physical address for pid."""
        # Lecture 14 (Ch. 8): Paging Address Translation (Page Number, Offset, Frame)
        if self.pagesize is None:
            raise ValueError("Page size is not set; call set_pagesize(bytes_size) first.")
        _validate_non_negative_int(pid, "PID")
        if pid not in self.pagetables:
            raise ValueError(f"No page table registered for PID {pid}.")
        if isinstance(logical_addr, bool) or not isinstance(logical_addr, int):
            raise ValueError(f"Logical address must be an integer, got {logical_addr!r}")

        page = logical_addr // self.pagesize
        offset = logical_addr % self.pagesize
        table = self.pagetables[pid]

        if page < 0 or page >= len(table):
            return "INVALID: page beyond page table"

        if use_tlb:
            frame = self._lookup_frame_with_tlb(pid, page, table)
        else:
            frame = table[page]

        physical = frame * self.pagesize + offset
        return f"PAGE={page} OFFSET={offset} FRAME={frame} PHYSICAL={physical}"

    def get_tlb_stats(
        self,
        tlb_time_ns: float = DEFAULT_TLB_TIME_NS,
        mem_time_ns: float = DEFAULT_MEM_TIME_NS,
    ) -> dict[str, object]:
        """Compute TLB hit ratio and Effective Access Time (EAT).

        EAT Formula (Silberschatz Ch. 9 - Paging Hardware with TLB):
            EAT = hit_ratio * (tlb_time + mem_time)
                + (1 - hit_ratio) * (tlb_time + 2 * mem_time)
        With default tlb_time=10 ns and mem_time=100 ns:
            EAT = hit_ratio * (10 + 100) + (1 - hit_ratio) * (10 + 200)
        """
        # Lecture 14 (Ch. 8): TLB Hit Ratio & Effective Access Time (EAT)
        if tlb_time_ns < 0 or mem_time_ns <= 0:
            raise ValueError("Timing parameters must satisfy tlb_time_ns >= 0 and mem_time_ns > 0.")
        total = self.tlb_hits + self.tlb_misses
        hit_ratio = self.tlb_hits / total if total > 0 else 0.0
        eat_ns = (
            hit_ratio * (tlb_time_ns + mem_time_ns)
            + (1.0 - hit_ratio) * (tlb_time_ns + 2.0 * mem_time_ns)
        )
        return {
            "hits": self.tlb_hits,
            "misses": self.tlb_misses,
            "total_accesses": total,
            "hit_ratio": hit_ratio,
            "eat_ns": eat_ns,
            "tlb_time_ns": tlb_time_ns,
            "mem_time_ns": mem_time_ns,
            "entries": [(pid, page, frame) for (pid, page), frame in self._tlb.items()],
        }

    def format_tlb_stats(
        self,
        tlb_time_ns: float = DEFAULT_TLB_TIME_NS,
        mem_time_ns: float = DEFAULT_MEM_TIME_NS,
    ) -> str:
        """Format TLB hits, misses, hit ratio, EAT, and cached entries."""
        # Lecture 14 (Ch. 8): TLB Performance Metrics & Effective Access Time Reporting
        stats = self.get_tlb_stats(tlb_time_ns=tlb_time_ns, mem_time_ns=mem_time_ns)
        entries = stats["entries"]
        entries_str = ", ".join(
            f"(PID {pid}, P{page}->F{frame})" for pid, page, frame in entries  # type: ignore[misc]
        ) or "empty"
        return (
            f"TLB Stats (capacity={self.tlb_capacity}, LRU): "
            f"hits={stats['hits']}, misses={stats['misses']}, "
            f"hit_ratio={stats['hit_ratio']:.4f} ({stats['hit_ratio']:.2%}), "
            f"EAT={stats['eat_ns']:.2f} ns "
            f"[EAT = h*({tlb_time_ns:g}+{mem_time_ns:g}) + "
            f"(1-h)*({tlb_time_ns:g}+{2 * mem_time_ns:g})]\n"
            f"TLB Entries (LRU->MRU): {entries_str}"
        )

    @staticmethod
    def page_replacement(
        algo: str, frames: int, ref_string: Sequence[int]
    ) -> PageReplacementResult:
        """Run FIFO, LRU, or OPT page replacement on a reference string."""
        return page_replacement(algo=algo, frames=frames, ref_string=ref_string)

    @staticmethod
    def demonstrate_belady_anomaly(
        ref_string: Sequence[int] | None = None,
        small_frames: int = 3,
        large_frames: int = 4,
    ) -> dict[str, object]:
        """Demonstrate Belady's anomaly with FIFO page replacement."""
        return demonstrate_belady_anomaly(
            ref_string=ref_string,
            small_frames=small_frames,
            large_frames=large_frames,
        )
