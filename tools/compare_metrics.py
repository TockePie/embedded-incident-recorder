#!/usr/bin/env python3
"""Compare lab 3 (super loop) and lab 4 (FreeRTOS) CLI logs.

Produces Markdown tables for docs/comparison.md: sections 2 (main metrics),
3 (lab 4 minus lab 3), 4 (missed periods per task) and 8 (memory and OS
metrics). A value that is not in a log is printed as "-" (nothing is invented).

Logs are matched by scenario prefix in the file name: S1_*.log, S2_*.log,
S3a_*.log, S3b_*.log.

Usage:
    python tools/compare_metrics.py --lab3-dir docs/metrics/v1.0.0 \\
                                    --lab4-dir docs/metrics/v2.0.0 [--out FILE]
    python tools/compare_metrics.py --pair S3a=old.log,new.log
Options:
    --rtos-mode delta|last   how 'rtos tasks' / 'rtos cost' are read when a log
                             has several snapshots (default: delta = last - first,
                             i.e. only the scenario; one snapshot = since boot)
    --memory-scenario S3a    scenario used for the memory / OS tables (section 8)
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics_log as ml  # noqa: E402

SCENARIOS = ["S1", "S2", "S3a", "S3b"]
TASKS = ["button", "state_manager", "led", "cli", "config", "journal", "health_monitor"]
PERIODS = {"button": "5 мс", "state_manager": "5 мс", "led": "10 мс", "cli": "5 мс",
           "config": "5 мс", "journal": "5 мс", "health_monitor": "100 мс"}
DASH = "—"
MINUS = "−"


# ---------------------------------------------------------------------------
# formatting
# ---------------------------------------------------------------------------

def fmt_int(v):
    return f"{int(v):,}".replace(",", " ").replace("-", MINUS)


def fmt_float(v, digits=1):
    return f"{v:.{digits}f}".replace(".", ",").replace("-", MINUS)


def fmt(v, digits=None):
    if v is None:
        return DASH
    if isinstance(v, str):
        return v
    if isinstance(v, float) and (digits is not None or v != int(v)):
        return fmt_float(v, 1 if digits is None else digits)
    return fmt_int(v)


def fmt_delta(a, b, relative=True, unit=""):
    """b - a, with the relative change in brackets (or percentage points)."""
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return DASH
    d = b - a
    sign = "+" if d > 0 else ""
    body = fmt_float(d, 1) if isinstance(d, float) and d != int(d) else fmt_int(d)
    text = f"{sign}{body}{unit}"
    if relative and a != 0:
        rel = d / a * 100.0
        text += f" ({'+' if rel > 0 else ''}{fmt_float(rel, 1)} %)"
    return text


# ---------------------------------------------------------------------------
# loading one run
# ---------------------------------------------------------------------------

def _tasks_delta(first, last):
    out = {}
    for name, rec in last["tasks"].items():
        base = first["tasks"].get(name, {})
        out[name] = {
            "prio": rec.get("prio"),
            "run_cycles": rec.get("run_cycles", 0) - base.get("run_cycles", 0),
        }
    total = sum(r["run_cycles"] for r in out.values())
    return out, total


def load_run(path, rtos_mode="delta"):
    log = ml.parse_file(path)
    run = ml.all_views(log)
    run["path"] = str(path)
    run["notes"] = []

    # --- rtos tasks: share of CPU time per task ------------------------------
    blocks = log.blocks_for("rtos tasks")
    run["cpu"] = None
    if blocks:
        last = ml.view_rtos_tasks(blocks[-1])
        first = ml.view_rtos_tasks(blocks[0]) if len(blocks) > 1 else None
        if rtos_mode == "delta" and first is not None and last is not None:
            tasks, total = _tasks_delta(first, last)
            basis = "scenario (last minus first snapshot)"
        elif last is not None:
            tasks = {n: {"prio": r.get("prio"), "run_cycles": r.get("run_cycles", 0)}
                     for n, r in last["tasks"].items()}
            total = sum(r["run_cycles"] for r in tasks.values())
            basis = "since boot (one snapshot)"
        else:
            tasks, total, basis = {}, 0, ""
        for rec in tasks.values():
            rec["share"] = (rec["run_cycles"] * 100.0 / total) if total else None
        run["cpu"] = {"tasks": tasks, "total": total, "basis": basis}
        if basis.startswith("since"):
            run["notes"].append("rtos tasks: one snapshot, values are since boot "
                                "(take a snapshot before and after the scenario)")

    # --- rtos cost: tick and switch overhead ----------------------------------
    blocks = log.blocks_for("rtos cost")
    run["cost"] = None
    if blocks:
        last = ml.view_rtos_cost(blocks[-1])
        first = ml.view_rtos_cost(blocks[0]) if len(blocks) > 1 else None
        if last:
            use_delta = rtos_mode == "delta" and first is not None
            def d(section, key):
                a = (first or {}).get(section, {}).get(key, 0) if use_delta else 0
                b = last.get(section, {}).get(key)
                return None if b is None else b - a
            run["cost"] = {
                "core_hz": last.get("clock", {}).get("core_hz"),
                "tick_hz": last.get("clock", {}).get("tick_hz"),
                "tick_n": d("tick", "n"), "tick_total": d("tick", "total_cycles"),
                "tick_min": last.get("tick", {}).get("min_cycles"),
                "tick_avg": last.get("tick", {}).get("avg_cycles"),
                "tick_max": last.get("tick", {}).get("max_cycles"),
                "switch_n": d("switch", "n"), "switch_total": d("switch", "gap_total_cycles"),
                "switch_avg": last.get("switch", {}).get("gap_avg_cycles"),
                "switch_max": last.get("switch", {}).get("gap_max_cycles"),
                "overhead_ppm": last.get("tick", {}).get("overhead_ppm"),
                "basis": "scenario" if use_delta else "since boot",
            }
    return run


def kernel_overhead_percent(run):
    """(tick + scheduler part of the switches) / total task CPU time, in %."""
    cost, cpu = run.get("cost"), run.get("cpu")
    if not cost or not cpu or not cpu["total"]:
        return None
    if cost.get("tick_total") is None or cost.get("switch_total") is None:
        return None
    return (cost["tick_total"] + cost["switch_total"]) * 100.0 / cpu["total"]


def idle_share(run):
    cpu = run.get("cpu")
    if not cpu:
        return None
    idle = cpu["tasks"].get("IDLE")
    return None if idle is None else idle.get("share")


# ---------------------------------------------------------------------------
# metric accessors (return None when the log does not have the value)
# ---------------------------------------------------------------------------

def _loop(run, key):
    loop = (run.get("metrics") or {}).get("loop")
    if not loop or not loop.get("count"):
        return None  # lab 4: there is no main loop, 'loop' stays empty
    return loop.get(key)


def _task(run, name, key):
    return ((run.get("metrics") or {}).get("tasks", {}).get(name) or {}).get(key)


def _load(run, key):
    return ((run.get("metrics") or {}).get("load") or {}).get(key)


def _events_dropped(run):
    return (run.get("events") or {}).get("dropped")


MAIN_ROWS = [
    ("Середній час циклу / проходу, мкс", lambda r: _loop(r, "avg_us")),
    ("Максимальний час циклу / проходу, мкс", lambda r: _loop(r, "max_us")),
    ("Середнє виміряне навантаження, %", lambda r: _load(r, "average")),
    ("Максимальне виміряне навантаження, %", lambda r: _load(r, "max")),
    ("Вікна вимірювання навантаження (`windows`)", lambda r: _load(r, "windows")),
    ("`foreground_camera` max, мкс", lambda r: _task(r, "foreground_camera", "max_us")),
    ("Джитер `button` max, мкс", lambda r: _task(r, "button", "jitter_max")),
] + [(f"Пропуски `{t}`", (lambda name: lambda r: _task(r, name, "missed"))(t)) for t in TASKS] + [
    ("`events dropped` (діагностична черга)", _events_dropped),
]


# ---------------------------------------------------------------------------
# tables
# ---------------------------------------------------------------------------

def md_table(header, rows):
    lines = ["| " + " | ".join(header) + " |",
             "| " + " | ".join(["---"] + ["---:"] * (len(header) - 1)) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def table_main(runs3, runs4, scenarios):
    header = ["Метрика"]
    for s in scenarios:
        header += [f"{s} ЛР3", f"{s} ЛР4"]
    rows = []
    for label, getter in MAIN_ROWS:
        row = [label]
        for s in scenarios:
            for runs in (runs3, runs4):
                run = runs.get(s)
                value = getter(run) if run else None
                row.append(fmt(value, 1 if "%" in label else None))
        rows.append(row)
    # rows that exist only in lab 4 (or are zero by definition in lab 3)
    row = ["Частка IDLE, %"]
    for s in scenarios:
        row += [DASH, fmt(idle_share(runs4[s]), 1) if s in runs4 else DASH]
    rows.append(row)
    row = ["Накладні витрати ядра (тік + перемикання), %"]
    for s in scenarios:
        over = kernel_overhead_percent(runs4[s]) if s in runs4 else None
        row += ["0", fmt(over, 2) if over is not None else DASH]
    rows.append(row)
    row = ["Затримка реакції на кнопку (PC13 → зміна стану)"]
    for _ in scenarios:
        row += [DASH, DASH]
    rows.append(row)
    return md_table(header, rows)


DIFF_ROWS = [
    ("Середній час циклу / проходу, мкс", MAIN_ROWS[0][1], True, ""),
    ("Максимальний час циклу / проходу, мкс", MAIN_ROWS[1][1], True, ""),
    ("Середнє виміряне навантаження, в.п.", MAIN_ROWS[2][1], False, " в.п."),
    ("Максимальне виміряне навантаження, в.п.", MAIN_ROWS[3][1], False, " в.п."),
    ("Джитер `button` max, мкс", MAIN_ROWS[6][1], True, ""),
    ("Пропуски `button`", lambda r: _task(r, "button", "missed"), True, ""),
    ("Пропуски `journal`", lambda r: _task(r, "journal", "missed"), True, ""),
    ("`events dropped`", _events_dropped, True, ""),
]


def table_diff(runs3, runs4, scenarios):
    rows = []
    for label, getter, relative, unit in DIFF_ROWS:
        row = [label]
        for s in scenarios:
            a = getter(runs3[s]) if s in runs3 else None
            b = getter(runs4[s]) if s in runs4 else None
            row.append(fmt_delta(a, b, relative, unit))
        rows.append(row)
    return md_table(["Метрика"] + scenarios, rows)


def table_missed(runs3, runs4, scenarios):
    header = ["Задача", "Період"]
    for s in scenarios:
        header += [f"{s} missed ЛР3", f"{s} ЛР4"]
    rows = []
    for t in TASKS:
        row = [t, PERIODS[t]]
        for s in scenarios:
            row.append(fmt(_task(runs3[s], t, "missed")) if s in runs3 else DASH)
            row.append(fmt(_task(runs4[s], t, "missed")) if s in runs4 else DASH)
        rows.append(row)
    return md_table(header, rows)


def _cycles_us(cycles, hz):
    if cycles is None or not hz:
        return None
    return cycles * 1e6 / hz


def table_memory(run3, run4):
    def mem(run, group, key):
        return ((run or {}).get("memory") or {}).get(group, {}).get(key)

    def pct(value, cap):
        return f" ({fmt_float(value * 100.0 / cap, 1)} %)" if value is not None and cap else ""

    def pair(group, key, cap_key=None):
        a, b = mem(run3, group, key), mem(run4, group, key)
        cap = mem(run4, group, cap_key) if cap_key else None
        return a, b, cap

    rows = []
    a, b, cap = pair("flash", "used", "capacity")
    rows.append(["Flash, Б", fmt(a) + pct(a, mem(run3, "flash", "capacity")), fmt(b) + pct(b, cap),
                 fmt_delta(a, b), fmt(cap)])
    a, b, cap = pair("ram", "static", "capacity")
    rows.append(["RAM статична (data+bss), Б", fmt(a) + pct(a, mem(run3, "ram", "capacity")),
                 fmt(b) + pct(b, cap), fmt_delta(a, b), fmt(cap)])
    a, b, _ = pair("heap", "peak")
    rows.append(["Heap C (`_sbrk`) peak, Б", fmt(a), fmt(b), fmt_delta(a, b), DASH])

    h4 = (run4 or {}).get("rtos_heap") or {}
    rows.append(["Heap ОС: зарезервовано, Б", DASH, fmt(h4.get("total")), DASH, DASH])
    rows.append(["Heap ОС: використано (total − min_ever_free), Б", DASH, fmt(h4.get("used_peak")), DASH, DASH])

    def msp(run):
        st = ((run or {}).get("memory") or {}).get("stack") or {}
        if not st:
            return DASH
        used = st.get("peak_used")
        return f"{fmt(st.get('reserved'))} / {fmt(used)} (paint = {st.get('paint', '?')})"
    rows.append(["Стек MSP: зарезервовано / використано, Б", msp(run3), msp(run4), DASH, DASH])

    stacks = (run4 or {}).get("rtos_stacks") or {}
    reserved = used = 0
    known = True
    for rec in stacks.values():
        size = rec.get("size_words")
        usedb = rec.get("used_max_bytes")
        if not isinstance(size, int) or not isinstance(usedb, int):
            known = False
            continue
        reserved += size * 4
        used += usedb
    rows.append(["Стеки задач: сума зарезервовано / використано, Б", DASH,
                 (f"{fmt(reserved)} / {fmt(used)}" + ("" if known else " (частково: розмір невідомий для частини задач)"))
                 if stacks else DASH, DASH, DASH])

    def first_sample(run):
        return ((run or {}).get("imu") or {}).get("first_sample_ms")
    rows.append(["Час від увімкнення до першого зразка IMU, мс", fmt(first_sample(run3)),
                 fmt(first_sample(run4)), fmt_delta(first_sample(run3), first_sample(run4)), DASH])
    return md_table(["Метрика", "ЛР3", "ЛР4", "Різниця", "Обмеження"], rows)


def table_cpu(run4):
    cpu = (run4 or {}).get("cpu")
    if not cpu:
        return "_Немає знімка `rtos tasks` у логу ЛР4._"
    rows = []
    for name, rec in sorted(cpu["tasks"].items(),
                            key=lambda kv: (-(kv[1].get("prio") or 0), kv[0])):
        rows.append([name, fmt(rec.get("prio")), fmt(rec["run_cycles"]), fmt(rec.get("share"), 1)])
    return md_table(["Задача", "Пріоритет", "Час, цикли DWT", "%"], rows) + \
        f"\n\n_Основа: {cpu['basis']}; сума часу задач = {fmt(cpu['total'])} циклів._"


def table_stacks(run4):
    stacks = (run4 or {}).get("rtos_stacks")
    if not stacks:
        return "_Немає знімка `rtos stacks` у логу ЛР4._"
    rows = [[name, fmt(rec.get("size_words")), fmt(rec.get("free_min_words"))]
            for name, rec in stacks.items()]
    return md_table(["Задача", "Стек, слів", "Free min, слів"], rows)


def text_cost(run4):
    cost = (run4 or {}).get("cost")
    if not cost:
        return "_Немає знімка `rtos cost` у логу ЛР4._"
    hz = cost.get("core_hz")
    def us(c):
        v = _cycles_us(c, hz)
        return DASH if v is None else f"{fmt_float(v, 2)} мкс ({fmt(c)} циклів)"
    over = kernel_overhead_percent(run4)
    lines = [
        f"- Тік (`xPortSysTickHandler`): мін {us(cost['tick_min'])}, сер {us(cost['tick_avg'])}, "
        f"макс {us(cost['tick_max'])}; викликів {fmt(cost['tick_n'])}.",
        f"- Перемикання (частина `vTaskSwitchContext`): сер {us(cost['switch_avg'])}, "
        f"макс {us(cost['switch_max'])}; перемикань {fmt(cost['switch_n'])}.",
        f"- Накладні витрати ядра (тік + перемикання) від часу задач: "
        f"{DASH if over is None else fmt_float(over, 2) + ' %'}.",
        f"- Основа: {cost['basis']}. Не включено: вхід/вихід з винятку і збереження регістрів у PendSV.",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# file discovery and main
# ---------------------------------------------------------------------------

def find_logs(directory):
    found = {}
    if not directory:
        return found
    for path in sorted(Path(directory).glob("*.log")):
        stem = path.stem
        # longest prefix first: S3a / S3b before S3
        for scenario in sorted(SCENARIOS, key=len, reverse=True):
            if stem.lower().startswith(scenario.lower()) and scenario not in found:
                found[scenario] = path
                break
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lab3-dir")
    parser.add_argument("--lab4-dir")
    parser.add_argument("--pair", action="append", default=[],
                        help="SCENARIO=lab3.log,lab4.log (can be repeated)")
    parser.add_argument("--rtos-mode", choices=["delta", "last"], default="delta")
    parser.add_argument("--memory-scenario", default="S3a")
    parser.add_argument("--out", help="write Markdown here instead of stdout")
    args = parser.parse_args(argv)

    files3, files4 = find_logs(args.lab3_dir), find_logs(args.lab4_dir)
    for item in args.pair:
        name, _, paths = item.partition("=")
        p3, _, p4 = paths.partition(",")
        if p3:
            files3[name] = Path(p3)
        if p4:
            files4[name] = Path(p4)
    scenarios = [s for s in SCENARIOS if s in files3 or s in files4]
    if not scenarios:
        parser.error("no logs found: use --lab3-dir/--lab4-dir or --pair")

    runs3 = {s: load_run(p, args.rtos_mode) for s, p in files3.items()}
    runs4 = {s: load_run(p, args.rtos_mode) for s, p in files4.items()}
    mem_s = args.memory_scenario if (args.memory_scenario in runs3 or args.memory_scenario in runs4) \
        else scenarios[0]

    out = []
    out.append("# Таблиці порівняння ЛР3 і ЛР4 (згенеровано `tools/compare_metrics.py`)\n")
    out.append("Файли ЛР3: " + (", ".join(f"{s}={p}" for s, p in files3.items()) or DASH))
    out.append("\nФайли ЛР4: " + (", ".join(f"{s}={p}" for s, p in files4.items()) or DASH) + "\n")
    out.append("## 2. Основні метрики\n\n" + table_main(runs3, runs4, scenarios) + "\n")
    out.append("## 3. ЛР4 − ЛР3 (у дужках відносна різниця)\n\n" + table_diff(runs3, runs4, scenarios) + "\n")
    out.append("## 4. Пропущені періоди задач\n\n" + table_missed(runs3, runs4, scenarios) + "\n")
    out.append(f"## 8. Пам'ять і метрики ОС (сценарій {mem_s})\n\n"
               + table_memory(runs3.get(mem_s), runs4.get(mem_s)) + "\n")
    out.append("### Run-time stats (`rtos tasks`)\n\n" + table_cpu(runs4.get(mem_s)) + "\n")
    out.append("### Запас стека (`rtos stacks`)\n\n" + table_stacks(runs4.get(mem_s)) + "\n")
    out.append("### Вартість ОС (`rtos cost`)\n\n" + text_cost(runs4.get(mem_s)) + "\n")

    notes = []
    for label, runs in (("ЛР3", runs3), ("ЛР4", runs4)):
        for s, run in runs.items():
            for note in run["notes"]:
                notes.append(f"- {label} {s}: {note}")
    notes += [
        "- Час циклу / проходу: у ЛР4 немає головного циклу, `loop` не накопичується, тому «—».",
        "- `missed` у ЛР4 рахується за тією самою формулою, що й у ЛР3, але `vTaskDelayUntil` "
        "виконує пропущені запуски навздогін; для `cli` період не фіксований (є сповіщення від UART).",
        "- Виміряне навантаження: сума часу інструментованих ділянок; у ЛР4 це «настінний» час "
        "(включає витіснення). Справжній розподіл CPU дають run-time stats.",
        "- Затримка PC13 → зміна стану вимірюється логічним аналізатором, у логах її немає.",
    ]
    out.append("## Примітки\n\n" + "\n".join(notes) + "\n")
    text = "\n".join(out)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"written {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
