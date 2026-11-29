#!/usr/bin/env python3
"""Tests of the metrics tools on synthetic logs shaped like the real CLI output.

Run from the repository root:   python -m unittest discover -s tools/tests -v
The expected numbers were calculated by hand, not taken from the scripts.
"""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import compare_metrics as cm  # noqa: E402
import count_loc as cl  # noqa: E402
import map_breakdown as mb  # noqa: E402
import metrics_log as ml  # noqa: E402
import trace_timeline as tt  # noqa: E402

TASK = ("[METRICS] {name:<20} n=5000 min_us=3 avg_us=5 max_us=50 jitter_n=4999 "
        "jitter_min=-4000 jitter_avg=100 jitter_max={jmax} missed={missed}")

LAB3_LOG = "\n".join([
    "# scenario=S3a_worst_case git=PR10 version=1.0.0",
    "Incident Recorder CLI ready. Type 'help'.",
    "IR> metrics",
    "[METRICS] measured_work_load current=50.0% average=50.2% max=69.5% windows=226",
    "[METRICS] loop count=1000 min_us=10 avg_us=52 max_us=101056",
    TASK.format(name="button", jmax=96342, missed=248),
    TASK.format(name="state_manager", jmax=96300, missed=248),
    TASK.format(name="led", jmax=90000, missed=89),
    TASK.format(name="cli", jmax=96000, missed=248),
    TASK.format(name="config", jmax=96000, missed=248),
    TASK.format(name="journal", jmax=96000, missed=248),
    TASK.format(name="health_monitor", jmax=5, missed=0),
    "[METRICS] foreground_camera    n=40 min_us=8 avg_us=2000 max_us=95088 jitter_n=0 "
    "jitter_min=0 jitter_avg=0 jitter_max=0 missed=0",
    "[METRICS] load sums measured work regions; it is not full hardware CPU utilization.",
    "IR> metrics events",
    "[METRICS] events queued=64 dropped=417",
    "IR> memory",
    "[MEMORY] FLASH used=131852 capacity=524288 free=392436 bytes",
    "[MEMORY] RAM data=124 bss=73324 static=73448 capacity=131072 free_after_static=57624 bytes",
    "[MEMORY] HEAP current=0 peak=0 capacity_to_stack_limit=56600 min_reserve=512 sbrk_calls=0 failed=0 bytes",
    "[MEMORY] STACK peak_used=1024 reserved=1024 free_watermark=0 bytes paint=VALID",
    "IR> status",
    "[STATUS] state=DISARMED startup=PASS uptime_ms=157133",
    "[STATUS] rx_overflow=0 tx_drop=0 tx_queue_overflow=0 tx_start_error=0 rx_restart_error=0",
    "IR> journal 1",
    "[EVENT] id=162 type=SHOCK mode=CARGO tick_ms=128235 value=2200 threshold=1000 photo=NO reason=cooldown (<3 s for same incident type)",
    "",
])

TASKS_FIRST = [
    "IR> rtos tasks",
    "[RTOS] TASKS count=4 core_hz=100000000 total_cycles=5000000000 sum_task_cycles=1002000",
    "[RTOS] TASK name=ImuTask num=1 prio=5 state=B run_cycles=100000 run_us=1000 share=10.0%",
    "[RTOS] TASK name=CliTask num=2 prio=2 state=B run_cycles=100000 run_us=1000 share=10.0%",
    "[RTOS] TASK name=IDLE num=3 prio=0 state=R run_cycles=800000 run_us=8000 share=79.8%",
    "[RTOS] TASK name=Tmr Svc num=4 prio=2 state=B run_cycles=1000 run_us=10 share=0.1%",
]
TASKS_LAST = [
    "IR> rtos tasks",
    "[RTOS] TASKS count=4 core_hz=100000000 total_cycles=9000000000 sum_task_cycles=3003000",
    "[RTOS] TASK name=ImuTask num=1 prio=5 state=B run_cycles=600000 run_us=6000 share=20.0%",
    "[RTOS] TASK name=CliTask num=2 prio=2 state=B run_cycles=300000 run_us=3000 share=10.0%",
    "[RTOS] TASK name=IDLE num=3 prio=0 state=R run_cycles=2100000 run_us=21000 share=70.0%",
    "[RTOS] TASK name=Tmr Svc num=4 prio=2 state=B run_cycles=3000 run_us=30 share=0.1%",
]
COST_FIRST = [
    "IR> rtos cost",
    "[RTOS] CLOCK core_hz=100000000 tick_hz=1000",
    "[RTOS] TICK n=1000 min_cycles=30 avg_cycles=50 max_cycles=300 total_cycles=50000 overhead_ppm=500",
    "[RTOS] SWITCH n=2000 gap_min_cycles=40 gap_avg_cycles=50 gap_max_cycles=200 gap_total_cycles=100000",
]
COST_LAST = [
    "IR> rtos cost",
    "[RTOS] CLOCK core_hz=100000000 tick_hz=1000",
    "[RTOS] TICK n=3000 min_cycles=30 avg_cycles=57 max_cycles=410 total_cycles=170000 overhead_ppm=570",
    "[RTOS] SWITCH n=6000 gap_min_cycles=40 gap_avg_cycles=57 gap_max_cycles=250 gap_total_cycles=340000",
]
LAB4_REST = [
    "IR> metrics",
    "[METRICS] measured_work_load current=30.0% average=33.0% max=45.5% windows=230",
    "[METRICS] loop count=0 min_us=0 avg_us=0 max_us=0",
    TASK.format(name="button", jmax=120, missed=0),
    TASK.format(name="state_manager", jmax=130, missed=0),
    TASK.format(name="led", jmax=300, missed=0),
    TASK.format(name="cli", jmax=2000, missed=0),
    TASK.format(name="config", jmax=100, missed=0),
    TASK.format(name="journal", jmax=100, missed=0),
    TASK.format(name="health_monitor", jmax=50, missed=0),
    "[METRICS] foreground_camera    n=40 min_us=8 avg_us=2500 max_us=104000 jitter_n=0 "
    "jitter_min=0 jitter_avg=0 jitter_max=0 missed=0",
    "IR> metrics events",
    "[METRICS] events queued=0 dropped=3",
    "IR> metrics imu",
    "[METRICS] imu_sample n=1000 period_ms=5 min_us=4980 avg_us=5000 max_us=5200 missed=0 first_sample_ms=1234",
    "[METRICS] imu_sample_jitter jitter_min=-20 jitter_avg=0 jitter_max=200",
    "[METRICS] dwt_anomalies=0",
    "IR> memory",
    "[MEMORY] FLASH used=116468 capacity=524288 free=407820 bytes",
    "[MEMORY] RAM data=124 bss=108848 static=108972 capacity=131072 free_after_static=22100 bytes",
    "[MEMORY] HEAP current=0 peak=0 capacity_to_stack_limit=20564 min_reserve=512 sbrk_calls=0 failed=0 bytes",
    "[MEMORY] STACK peak_used=700 reserved=1024 free_watermark=324 bytes paint=VALID",
    "IR> rtos heap",
    "[RTOS] HEAP total=32768 free=17000 min_ever_free=16000 used_peak=16768",
    "IR> rtos stacks",
    "[RTOS] STACK task=ImuTask size_words=512 free_min_words=330 used_max_words=182 used_max_bytes=728",
    "[RTOS] STACK task=CliTask size_words=1024 free_min_words=700 used_max_words=324 used_max_bytes=1296",
    "[RTOS] STACK task=IDLE size_words=128 free_min_words=90 used_max_words=38 used_max_bytes=152",
    "[RTOS] STACK task=Tmr Svc size_words=256 free_min_words=240 used_max_words=16 used_max_bytes=64",
    "IR> rtos locks",
    "[RTOS] LOCK name=flash holds=10 hold_max_us=100000 hold_avg_us=2000",
    "[RTOS] LOCK_WAIT lock=flash task=ImuTask n=5 max_wait_us=42000 avg_wait_us=9000",
    "",
]
LAB4_LOG = "\n".join(["# scenario=S3a_worst_case git=abc1234 version=2.0.0"]
                     + TASKS_FIRST + COST_FIRST + LAB4_REST + TASKS_LAST + COST_LAST)

# core_hz = 100 MHz -> 100 cycles = 1 us. CYCCNT wraps between idx 0 and idx 1.
TRACE_LOG = "\n".join([
    "IR> rtos tasks",
    "[RTOS] TASKS count=3 core_hz=100000000 total_cycles=1 sum_task_cycles=1",
    "[RTOS] TASK name=ImuTask num=2 prio=5 state=B run_cycles=1 run_us=0 share=0.0%",
    "[RTOS] TASK name=CliTask num=1 prio=2 state=B run_cycles=1 run_us=0 share=0.0%",
    "[RTOS] TASK name=IDLE num=3 prio=0 state=R run_cycles=1 run_us=0 share=0.0%",
    "IR> rtos trace dump",
    "[RTOS] TRACE n=6 dropped=0 core_hz=100000000",
    "[RTOS] SWITCH_IN idx=0 cycles=4294966296 task=1 name=CliTask",
    "[RTOS] SWITCH_IN idx=1 cycles=49000 task=2 name=ImuTask",
    "[RTOS] SWITCH_IN idx=2 cycles=59000 task=1 name=CliTask",
    "[RTOS] 3 entries remain; run 'rtos trace dump 3' to continue.",
    "IR> rtos trace dump 3",
    "[RTOS] TRACE n=6 dropped=0 core_hz=100000000",
    "[RTOS] SWITCH_IN idx=3 cycles=99000 task=3 name=IDLE",
    "[RTOS] SWITCH_IN idx=4 cycles=299000 task=2 name=ImuTask",
    "[RTOS] SWITCH_IN idx=5 cycles=319000 task=3 name=IDLE",
    "",
])

MAP_LAB4 = """\
Archive member included to satisfy reference by file (symbol)

Memory Configuration

Name             Origin             Length             Attributes
RAM              0x20000000         0x00020000         xrw
FLASH            0x08000000         0x00080000         xr

Linker script and memory map

.isr_vector     0x08000000      0x198
                0x08000000                . = ALIGN (0x4)
 *(.isr_vector)
 .isr_vector    0x08000000      0x198 build/startup_stm32f411xe.o
                0x08000000                g_pfnVectors

.text           0x08000198      0x716
 *(.text)
 .text          0x08000198       0x40 /usr/lib/gcc/arm-none-eabi/13.2.1/thumb/v7e-m+fp/hard/crtbegin.o
 .text.xTaskCreate
                0x080001d8       0xb4 build/Middlewares/FreeRTOS/FreeRTOS-Kernel/tasks.o
                0x080001d8                xTaskCreate
 .text.main     0x08000300      0x120 build/Core/Src/main.o
 .text.Metrics_Poll
                0x08000420      0x200 build/App/Src/metrics/metrics.o
 .text.printf   0x08000620      0x300 /usr/lib/gcc/arm-none-eabi/13.2.1/../../../../arm-none-eabi/lib/thumb/v7e-m+fp/hard/libc_nano.a(lib_a-printf.o)
 *fill*         0x08000920        0x2

.rodata         0x08000922      0x100
 .rodata.str1.4
                0x08000922       0x80 build/App/Src/services/cli_service.o
 .rodata        0x080009a2       0x80 build/Drivers/STM32F4xx_HAL_Driver/Src/stm32f4xx_hal.o

.data           0x20000000       0x7c load address 0x08000a22
 .data          0x20000000       0x70 build/Core/Src/system_stm32f4xx.o
 .data.s_flag   0x20000070       0x0c build/App/Src/metrics/metrics.o

.bss            0x20000080     0x8020
 .bss.ucHeap    0x20000080     0x8000 build/Middlewares/FreeRTOS/FreeRTOS-Kernel/portable/MemMang/heap_4.o
 COMMON         0x20008080       0x20 build/App/Src/app/rtos_tasks.o

._user_heap_stack
                0x200080a0      0x600
                0x200080a0                . = ALIGN (0x8)
                0x200080a0      0x200 . = (. + _Min_Heap_Size)
                0x200082a0      0x400 . = (. + _Min_Stack_Size)
"""

MAP_LAB3 = MAP_LAB4.replace("0x8000 build/Middlewares/FreeRTOS/FreeRTOS-Kernel/portable/MemMang/heap_4.o",
                            "0x100 build/App/Src/metrics/metrics.o")

C_SAMPLE = """/* header
   comment */
#include <stdio.h>

int main(void) { // trailing
    printf("/* not a comment */\\n");
    /* c */ return 0; /* d */
}
// only comment
"""


def run_cli(module, argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        module.main(argv)
    return buf.getvalue()


class ParserTests(unittest.TestCase):
    def test_values_names_and_units(self):
        self.assertEqual(ml.parse_fields("name=Tmr Svc num=4 share=0.4%"),
                         {"name": "Tmr Svc", "num": 4, "share": 0.4})
        self.assertEqual(ml.parse_fields("used=131852 free=392436 bytes"),
                         {"used": 131852, "free": 392436})
        self.assertEqual(ml.parse_fields("task=2 name=Tmr Svc"), {"task": 2, "name": "Tmr Svc"})
        self.assertEqual(ml.parse_fields("jitter_min=-4000")["jitter_min"], -4000)

    def test_lab3_views(self):
        log = ml.parse_text(LAB3_LOG)
        self.assertEqual(log.meta["scenario"], "S3a_worst_case")
        m = ml.view_metrics(log.last("metrics"))
        self.assertEqual(m["load"]["average"], 50.2)
        self.assertEqual(m["load"]["windows"], 226)
        self.assertEqual(m["loop"]["max_us"], 101056)
        self.assertEqual(m["tasks"]["button"]["jitter_max"], 96342)
        self.assertEqual(m["tasks"]["led"]["missed"], 89)
        self.assertEqual(len(m["tasks"]), 8)  # 7 periodic + foreground_camera
        self.assertEqual(ml.view_events(log.last("metrics events"))["dropped"], 417)
        mem = ml.view_memory(log.last("memory"))
        self.assertEqual(mem["flash"]["used"], 131852)
        self.assertEqual(mem["stack"]["paint"], "VALID")
        self.assertEqual(ml.view_status(log.last("status"))["rx_overflow"], 0)

    def test_lab4_views_and_alias(self):
        log = ml.parse_text(LAB4_LOG)
        self.assertEqual(len(log.blocks_for("rtos tasks")), 2)
        self.assertEqual(log.last("tasks").cmd, "rtos tasks")  # alias
        stacks = ml.view_rtos_stacks(log.last("rtos stacks"))
        self.assertEqual(stacks["Tmr Svc"]["used_max_bytes"], 64)
        waits = ml.view_rtos_locks(log.last("rtos locks"))["waits"]
        self.assertEqual((waits[0]["task"], waits[0]["max_wait_us"]), ("ImuTask", 42000))
        self.assertEqual(ml.view_imu(log.last("metrics imu"))["first_sample_ms"], 1234)


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "lab3.log").write_text(LAB3_LOG, encoding="utf-8")
        (d / "lab4.log").write_text(LAB4_LOG, encoding="utf-8")
        self.d = d

    def tearDown(self):
        self.tmp.cleanup()

    def test_delta_mode_numbers(self):
        run = cm.load_run(self.d / "lab4.log", "delta")
        # delta: Imu 500000, Cli 200000, IDLE 1300000, Tmr Svc 2000 -> sum 2002000
        self.assertEqual(run["cpu"]["total"], 2002000)
        self.assertAlmostEqual(cm.idle_share(run), 1300000 * 100 / 2002000, places=6)
        # (170000-50000) + (340000-100000) = 360000 cycles of kernel time
        self.assertAlmostEqual(cm.kernel_overhead_percent(run), 360000 * 100 / 2002000, places=6)

    def test_single_snapshot_is_flagged_since_boot(self):
        d = self.d
        (d / "one.log").write_text("\n".join(["# scenario=S1_idle"] + TASKS_LAST), encoding="utf-8")
        run = cm.load_run(d / "one.log", "delta")
        self.assertTrue(any("since boot" in n for n in run["notes"]))
        self.assertAlmostEqual(cm.idle_share(run), 2100000 * 100 / 3003000, places=6)

    def test_report_contains_expected_cells(self):
        out = self.d / "out.md"
        cm.main(["--pair", f"S3a={self.d / 'lab3.log'},{self.d / 'lab4.log'}", "--out", str(out)])
        text = out.read_text(encoding="utf-8")
        self.assertIn("| Джитер `button` max, мкс | 96 342 | 120 |", text)
        self.assertIn("| Середній час циклу / проходу, мкс | 52 | — |", text)  # no loop in lab 4
        self.assertIn("| Пропуски `button` | −248 (−100,0 %) |", text)
        self.assertIn("| Частка IDLE, % | — | 64,9 |", text)
        self.assertIn("| Накладні витрати ядра (тік + перемикання), % | 0 | 17,98 |", text)
        self.assertIn("| `events dropped` (діагностична черга) | 417 | 3 |", text)
        # memory table: 116468 - 131852 = -15384 = -11.7 %
        self.assertIn("131 852 (25,1 %)", text)
        self.assertIn("−15 384 (−11,7 %)", text)
        self.assertIn("| Heap ОС: зарезервовано, Б | — | 32 768 |", text)
        # (512+1024+128+256)*4 = 7680 reserved, 728+1296+152+64 = 2240 used
        self.assertIn("7 680 / 2 240", text)
        self.assertIn("| Час від увімкнення до першого зразка IMU, мс | — | 1 234 |", text)
        self.assertIn("Tmr Svc", text)

    def test_missing_data_is_a_dash_not_a_number(self):
        (self.d / "empty.log").write_text("IR> status\n[STATUS] state=DISARMED\n", encoding="utf-8")
        out = self.d / "e.md"
        cm.main(["--pair", f"S1={self.d / 'empty.log'},{self.d / 'empty.log'}", "--out", str(out)])
        text = out.read_text(encoding="utf-8")
        self.assertIn("| Максимальне виміряне навантаження, % | — | — |", text)

    def test_directory_discovery(self):
        (self.d / "l3").mkdir()
        (self.d / "l3" / "S3a_worst_case.log").write_text(LAB3_LOG, encoding="utf-8")
        (self.d / "l3" / "S3b_photo_transfer.log").write_text(LAB3_LOG, encoding="utf-8")
        found = cm.find_logs(self.d / "l3")
        self.assertEqual(sorted(found), ["S3a", "S3b"])


class MapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lab4 = Path(self.tmp.name) / "lab4.map"
        self.lab3 = Path(self.tmp.name) / "lab3.map"
        self.lab4.write_text(MAP_LAB4, encoding="utf-8")
        self.lab3.write_text(MAP_LAB3, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_totals_match_size_convention(self):
        s = mb.summarize(mb.parse_map(self.lab4))
        t = s["totals"]
        # text = isr_vector 0x198 + .text (0x40+0xb4+0x120+0x200+0x300+2) + .rodata 0x100
        self.assertEqual(t["flash"], 0x198 + 0x40 + 0xb4 + 0x120 + 0x200 + 0x300 + 2 + 0x100)
        self.assertEqual(t["data"], 0x70 + 0x0c)
        self.assertEqual(t["bss"], 0x8000 + 0x20)
        self.assertEqual(t["reserve"], 0x600)
        self.assertEqual(s["heap_array"], 0x8000)
        self.assertIn("bss=34 336", mb.size_line(s))

    def test_categories(self):
        s = mb.summarize(mb.parse_map(self.lab4))
        self.assertEqual(mb.flash_of(s["cats"]["FreeRTOS kernel"]), 0xb4)
        self.assertEqual(mb.ram_of(s["cats"]["FreeRTOS kernel"]), 0x8000)
        self.assertEqual(mb.flash_of(s["cats"]["C library / libgcc"]), 0x40 + 0x300)
        self.assertEqual(mb.flash_of(s["cats"]["App: metrics"]), 0x200 + 0x0c)
        self.assertEqual(mb.ram_of(s["cats"]["linker heap/stack reserve"]), 0)  # reserve is neither data nor bss
        self.assertIn("padding", s["cats"])

    def test_baseline_delta(self):
        out = run_cli(mb, [str(self.lab4), "--baseline", str(self.lab3)])
        # the OS heap (+32768) minus the 0x100 that lab 3 had in metrics.o
        self.assertIn("+32 512", out)
        self.assertIn("Heap ОС (ucHeap, у .bss): 32 768", out)

    def test_empty_map_is_an_error(self):
        bad = Path(self.tmp.name) / "bad.map"
        bad.write_text("nothing here\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            mb.main([str(bad)])


class TraceTests(unittest.TestCase):
    def test_segments_with_counter_wrap(self):
        log = ml.parse_text(TRACE_LOG)
        trace = ml.view_trace(log.blocks_starting("rtos trace dump"))
        self.assertEqual(len(trace["entries"]), 6)  # both pages merged
        seg = tt.build_segments(trace["entries"], 100_000_000)
        durations = [round(d, 3) for _, d, _, _ in seg]
        self.assertEqual(durations, [500.0, 100.0, 400.0, 2000.0, 200.0])  # idx0 -> idx1 crosses 2^32
        self.assertEqual([n for _, _, n, _ in seg], ["CliTask", "ImuTask", "CliTask", "IDLE", "ImuTask"])
        self.assertAlmostEqual(seg[-1][0], 3000.0)

    def test_preemption_candidate_found(self):
        log = ml.parse_text(TRACE_LOG)
        trace = ml.view_trace(log.blocks_starting("rtos trace dump"))
        seg = tt.build_segments(trace["entries"], 100_000_000)
        cands = tt.preemption_candidates(seg, tt.priorities_from_log(log))
        self.assertEqual([(a, b) for _, a, b in cands], [("CliTask", "ImuTask")])

    def test_cli_output_csv_png(self):
        tmp = tempfile.TemporaryDirectory()
        d = Path(tmp.name)
        (d / "trace.log").write_text(TRACE_LOG, encoding="utf-8")
        out = run_cli(tt, [str(d / "trace.log"), "--csv", str(d / "t.csv"), "--png", str(d / "t.png"), "--width", "40"])
        self.assertIn("Switches in the dump: 6", out)
        self.assertIn("CliTask витіснена задачею ImuTask", out)
        self.assertNotIn("WARNING: missing", out)
        rows = (d / "t.csv").read_text().splitlines()
        self.assertEqual(rows[0], "start_us,duration_us,task")
        self.assertEqual(len(rows), 6)
        tmp.cleanup()

    def test_missing_page_is_reported(self):
        broken = TRACE_LOG.replace("[RTOS] SWITCH_IN idx=4 cycles=299000 task=2 name=ImuTask\n", "")
        tmp = tempfile.TemporaryDirectory()
        p = Path(tmp.name) / "b.log"
        p.write_text(broken, encoding="utf-8")
        out = run_cli(tt, [str(p)])
        self.assertIn("WARNING: missing dump entries [4]", out)
        tmp.cleanup()

    def test_no_trace_is_an_error(self):
        tmp = tempfile.TemporaryDirectory()
        p = Path(tmp.name) / "n.log"
        p.write_text("IR> status\n[STATUS] state=ARMED\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            tt.main([str(p)])
        tmp.cleanup()


class LocTests(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(cl.count_text(C_SAMPLE), (5, 3, 1))

    def test_excludes_vendor_dirs(self):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        (root / "App").mkdir()
        (root / "Drivers").mkdir()
        (root / "App" / "a.c").write_text("int a;\n")
        (root / "Drivers" / "v.c").write_text("int v;\nint w;\n")
        out = run_cli(cl, [str(root), "--json"])
        self.assertIn('"code": 1', out)
        out = run_cli(cl, [str(root), "--json", "--no-default-exclude"])
        self.assertIn('"code": 3', out)
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main(verbosity=2)
