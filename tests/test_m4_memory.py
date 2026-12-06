"""Unit tests for M4 Memory Management (Contiguous Allocation & Paging/VM)."""

import unittest

from minios.memory import (
    ContiguousMemoryManager,
    PagedMemoryManager,
    demonstrate_belady_anomaly,
    page_replacement,
)


class TestContiguousMemoryManager(unittest.TestCase):
    """Tests for ContiguousMemoryManager: fit strategies, coalescing, fragmentation."""

    def test_first_fit_allocation_and_split(self) -> None:
        mgr = ContiguousMemoryManager()
        mgr.init_memory(1000)
        # Create holes of sizes: 200, 100 (at 300..400), 300 (at 700..1000)
        mgr.malloc(1, 200, "first")   # [0, 200)
        mgr.malloc(2, 100, "first")   # [200, 300)
        mgr.malloc(3, 100, "first")   # [300, 400)
        mgr.malloc(4, 300, "first")   # [400, 700)
        # Remaining [700, 1000) = 300 FREE
        mgr.free(1)  # Hole [0, 200) size 200
        mgr.free(3)  # Hole [300, 400) size 100

        # Request 90 KB: first-fit picks [0, 200) rather than tighter [300, 400)
        msg = mgr.malloc(5, 90, "first")
        self.assertIn("[0, 90)", msg)
        pid5 = next(s for s in mgr.segments if s.pid == 5)
        self.assertEqual((pid5.start, pid5.end, pid5.size), (0, 90, 90))

    def test_best_fit_picks_smallest_sufficient_hole(self) -> None:
        mgr = ContiguousMemoryManager(1000)
        mgr.malloc(1, 300, "first")   # [0, 300)
        mgr.malloc(2, 100, "first")   # [300, 400)
        mgr.malloc(3, 150, "first")   # [400, 550)
        mgr.malloc(4, 200, "first")   # [550, 750)
        # Remaining [750, 1000) = 250 FREE
        mgr.free(1)  # Hole 300 at [0, 300)
        mgr.free(3)  # Hole 150 at [400, 550)

        # Request 120 KB: best-fit should choose [400, 550) (150 KB)
        mgr.malloc(5, 120, "best")
        pid5 = next(s for s in mgr.segments if s.pid == 5)
        self.assertEqual((pid5.start, pid5.end), (400, 520))

    def test_worst_fit_picks_largest_hole(self) -> None:
        mgr = ContiguousMemoryManager(1000)
        mgr.malloc(1, 200, "first")   # [0, 200)
        mgr.malloc(2, 100, "first")   # [200, 300)
        mgr.malloc(3, 150, "first")   # [300, 450)
        mgr.malloc(4, 200, "first")   # [450, 650)
        # Remaining [650, 1000) = 350 FREE
        mgr.free(1)  # Hole 200 at [0, 200)
        mgr.free(3)  # Hole 150 at [300, 450)

        # Request 100 KB: worst-fit should choose [650, 1000) (350 KB)
        mgr.malloc(5, 100, "worst")
        pid5 = next(s for s in mgr.segments if s.pid == 5)
        self.assertEqual((pid5.start, pid5.end), (650, 750))

    def test_coalescing_left_right_and_both_sides(self) -> None:
        mgr = ContiguousMemoryManager(400)
        mgr.malloc(1, 100, "first")  # [0, 100)
        mgr.malloc(2, 100, "first")  # [100, 200)
        mgr.malloc(3, 100, "first")  # [200, 300)
        # [300, 400) is FREE

        # Freeing 1 leaves [0, 100) FREE, PID 2, PID 3, [300, 400) FREE
        mgr.free(1)
        # Freeing 3 merges with right neighbor [300, 400) -> [200, 400) FREE
        mgr.free(3)
        self.assertEqual(len(mgr.segments), 3)
        # Freeing 2 merges both left [0, 100) and right [200, 400) -> single [0, 400) FREE
        mgr.free(2)
        self.assertEqual(len(mgr.segments), 1)
        self.assertTrue(mgr.segments[0].is_free)
        self.assertEqual((mgr.segments[0].start, mgr.segments[0].end), (0, 400))

    def test_fragmentation_metrics_and_mem_map_format(self) -> None:
        mgr = ContiguousMemoryManager(1000)
        mgr.malloc(1, 200, "first")  # [0, 200)
        mgr.malloc(2, 300, "first")  # [200, 500)
        mgr.malloc(3, 100, "first")  # [500, 600)
        # [600, 1000) = 400 FREE
        mgr.free(1)  # Hole [0, 200) = 200 FREE

        frag = mgr.get_fragmentation()
        self.assertEqual(frag["total_free_kb"], 600)
        self.assertEqual(frag["external_fragmentation_kb"], 600)
        self.assertEqual(frag["largest_hole_kb"], 400)
        self.assertEqual(frag["hole_count"], 2)

        mem_map = mgr.format_mem_map()
        self.assertIn("PID 2", mem_map)
        self.assertIn("FREE", mem_map)
        self.assertIn("600 KB", mem_map)
        self.assertIn("Largest hole: 400 KB", mem_map)

        # External fragmentation rejects a 500 KB allocation despite 600 KB total free
        with self.assertRaises(ValueError):
            mgr.malloc(4, 500, "first")

    def test_error_handling_for_duplicate_pid_and_invalid_inputs(self) -> None:
        mgr = ContiguousMemoryManager()
        with self.assertRaises(ValueError):
            mgr.malloc(1, 100, "first")
        with self.assertRaises(ValueError):
            mgr.init_memory(0)
        with self.assertRaises(ValueError):
            mgr.init_memory(-128)

        mgr.init_memory(256)
        mgr.malloc(1, 64, "first")
        with self.assertRaises(ValueError):
            mgr.malloc(1, 64, "first")  # duplicate PID
        with self.assertRaises(ValueError):
            mgr.malloc(2, 64, "random")  # invalid strategy
        with self.assertRaises(ValueError):
            mgr.free(999)  # non-existent PID


class TestPagedMemoryManager(unittest.TestCase):
    """Tests for PagedMemoryManager: translation, TLB LRU/EAT, page replacement."""

    def test_exact_paging_self_check(self) -> None:
        pmm = PagedMemoryManager()
        pmm.set_pagesize(4096)
        pmm.set_pagetable(1, [5, 2, 7, 1])

        self.assertEqual(
            pmm.translate(1, 9000),
            "PAGE=2 OFFSET=808 FRAME=7 PHYSICAL=29480",
        )
        self.assertEqual(
            pmm.translate(1, 16400),
            "INVALID: page beyond page table",
        )
        self.assertEqual(
            pmm.translate(1, -1),
            "INVALID: page beyond page table",
        )

    def test_pagesize_and_pagetable_validation(self) -> None:
        pmm = PagedMemoryManager()
        with self.assertRaises(ValueError):
            pmm.translate(1, 100)  # pagesize not set
        with self.assertRaises(ValueError):
            pmm.set_pagesize(0)
        with self.assertRaises(ValueError):
            pmm.set_pagesize(-4096)
        with self.assertRaises(ValueError):
            pmm.set_pagesize(True)  # type: ignore[arg-type]

        pmm.set_pagesize(4096)
        with self.assertRaises(ValueError):
            pmm.set_pagetable(1, [0, -1])
        with self.assertRaises(ValueError):
            pmm.translate(99, 0)

    def test_tlb_lru_replacement_hit_ratio_and_eat(self) -> None:
        pmm = PagedMemoryManager(pagesize=100, tlb_capacity=4)
        pmm.set_pagetable(1, [10, 11, 12, 13, 14, 15])

        # 4 misses fill 4-entry TLB: pages 0, 1, 2, 3 (LRU=0, MRU=3)
        for p in (0, 1, 2, 3):
            res = pmm.translate(1, p * 100 + 5, use_tlb=True)
            self.assertEqual(res, f"PAGE={p} OFFSET=5 FRAME={10 + p} PHYSICAL={(10 + p) * 100 + 5}")

        # Access page 0 -> HIT; moves page 0 to MRU (LRU is now page 1)
        pmm.translate(1, 5, use_tlb=True)
        # Access page 4 -> MISS; evicts LRU (page 1)
        pmm.translate(1, 405, use_tlb=True)
        # Access page 1 -> MISS (proves page 1 was evicted, not page 0)
        pmm.translate(1, 105, use_tlb=True)
        # Access page 0 -> HIT (proves page 0 remained in TLB)
        pmm.translate(1, 5, use_tlb=True)

        stats = pmm.get_tlb_stats()
        self.assertEqual(stats["hits"], 2)
        self.assertEqual(stats["misses"], 6)
        self.assertEqual(stats["total_accesses"], 8)
        self.assertAlmostEqual(stats["hit_ratio"], 0.25)  # type: ignore[arg-type]
        expected_eat = 0.25 * (10 + 100) + 0.75 * (10 + 200)
        self.assertAlmostEqual(stats["eat_ns"], expected_eat)  # type: ignore[arg-type]
        self.assertEqual(len(stats["entries"]), 4)  # type: ignore[arg-type]

        formatted = pmm.format_tlb_stats()
        self.assertIn("hits=2", formatted)
        self.assertIn("misses=6", formatted)
        self.assertIn("EAT=185.00 ns", formatted)

    def test_page_replacement_fifo_lru_opt(self) -> None:
        # Standard Silberschatz reference string
        ref = [7, 0, 1, 2, 0, 3, 0, 4, 2, 3, 0, 3, 2, 1, 2, 0, 1, 7, 0, 1]
        fifo_res = page_replacement("fifo", 3, ref)
        lru_res = page_replacement("lru", 3, ref)
        opt_res = PagedMemoryManager.page_replacement("opt", 3, ref)

        self.assertEqual(fifo_res.faults, 15)
        self.assertEqual(lru_res.faults, 12)
        self.assertEqual(opt_res.faults, 9)
        self.assertEqual(len(fifo_res.steps), len(ref))
        self.assertIn("Page Faults: 9", opt_res.format())

        with self.assertRaises(ValueError):
            page_replacement("lfu", 3, ref)
        with self.assertRaises(ValueError):
            page_replacement("fifo", 0, ref)

    def test_belady_anomaly(self) -> None:
        belady = demonstrate_belady_anomaly()
        self.assertTrue(belady["anomaly_observed"])
        self.assertEqual(belady["small_result"].faults, 9)   # type: ignore[union-attr]
        self.assertEqual(belady["large_result"].faults, 10)  # type: ignore[union-attr]
        self.assertIn("OBSERVED", belady["summary"])  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
