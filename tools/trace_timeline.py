#!/usr/bin/env python3
"""Turn the output of ``rtos trace dump`` into a task timeline."""

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics_log as ml  # noqa: E402

MASK32 = 0xFFFFFFFF


def build_segments(entries, core_hz):
    """[(start_us, duration_us, name)]; the last switch has no known end."""
    segments = []
    t_us = 0.0
    for cur, nxt in zip(entries, entries[1:]):
        dt_cycles = (int(nxt["cycles"]) - int(cur["cycles"])) & MASK32  # 32-bit wrap safe
        dur = dt_cycles * 1e6 / core_hz
        segments.append((t_us, dur, str(cur.get("name", "?")), int(cur.get("task", -1))))
        t_us += dur
    return segments


def priorities_from_log(log):
    view = ml.view_rtos_tasks(log.last("rtos tasks"))
    if not view:
        return {}
    return {name: rec.get("prio") for name, rec in view["tasks"].items()}


def summary(segments):
    stats = defaultdict(lambda: {"runs": 0, "total": 0.0, "max": 0.0})
    for _, dur, name, _ in segments:
        s = stats[name]
        s["runs"] += 1
        s["total"] += dur
        s["max"] = max(s["max"], dur)
    return stats


def legend(names):
    symbols, used = {}, set()
    for name in sorted(names):
        if name == "IDLE":
            symbols[name] = "."
            continue
        for ch in list(name.upper()) + list("123456789"):
            if ch.isalnum() and ch not in used:
                symbols[name] = ch
                used.add(ch)
                break
    return symbols


def gantt(segments, width):
    total = sum(d for _, d, _, _ in segments)
    if total <= 0:
        return ""
    symbols = legend({n for _, _, n, _ in segments})
    cells = []
    for col in range(width):
        t0, t1 = total * col / width, total * (col + 1) / width
        best, best_overlap = None, 0.0
        for start, dur, name, _ in segments:
            overlap = min(t1, start + dur) - max(t0, start)
            if overlap > best_overlap:
                best, best_overlap = name, overlap
        cells.append(symbols.get(best, " "))
    line = "".join(cells)
    key = "  ".join(f"{sym}={name}" for name, sym in sorted(symbols.items()))
    return f"{line}\n0 мкс{' ' * (width - 18)}{total:,.0f} мкс\n{key}".replace(",", " ")


def preemption_candidates(segments, prios):
    found = []
    for i in range(len(segments) - 2):
        a, b, c = segments[i][2], segments[i + 1][2], segments[i + 2][2]
        pa, pb = prios.get(a), prios.get(b)
        if a == c and a != b and pa is not None and pb is not None and pb > pa:
            found.append((segments[i + 1][0], a, b))
    return found


def write_png(segments, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib is not installed: PNG skipped (pip install matplotlib)")
        return
    names = sorted({n for _, _, n, _ in segments})
    fig, ax = plt.subplots(figsize=(11, 0.6 * len(names) + 1.2))
    for row, name in enumerate(names):
        bars = [(s, d) for s, d, n, _ in segments if n == name]
        ax.broken_barh(bars, (row - 0.4, 0.8))
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names)
    ax.set_xlabel("time, us")
    ax.set_title("Task timeline (rtos trace dump)")
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    print(f"written {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log", help="CLI log with 'rtos trace dump' pages, or - for stdin")
    parser.add_argument("--width", type=int, default=100)
    parser.add_argument("--rows", type=int, default=40, help="segments to list")
    parser.add_argument("--csv")
    parser.add_argument("--png")
    args = parser.parse_args(argv)

    text = sys.stdin.read() if args.log == "-" else Path(args.log).read_text(encoding="utf-8", errors="replace")
    log = ml.parse_text(text)
    # a raw dump without prompts is one anonymous block
    blocks = log.blocks_starting("rtos trace dump") or log.blocks
    trace = ml.view_trace(blocks)
    if not trace:
        raise SystemExit("No '[RTOS] SWITCH_IN' lines found. Run 'rtos trace start', wait, 'rtos trace dump'.")
    header, entries = trace["header"], trace["entries"]
    core_hz = header.get("core_hz")
    if not core_hz:
        raise SystemExit("core_hz is missing in the '[RTOS] TRACE' line: cannot convert cycles to time.")

    idx = [int(e["idx"]) for e in entries]
    missing = sorted(set(range(idx[0], idx[-1] + 1)) - set(idx))
    segments = build_segments(entries, core_hz)
    prios = priorities_from_log(log)

    print(f"Switches in the dump: {len(entries)} (header n={header.get('n')}, "
          f"dropped={header.get('dropped')}), core_hz={core_hz}")
    if missing:
        print(f"WARNING: missing dump entries {missing[:10]}{'...' if len(missing) > 10 else ''} "
              "(dump all pages: 'rtos trace dump 32', 'rtos trace dump 64', ...)")
    if header.get("n") is not None and header["n"] != len(entries):
        print(f"WARNING: header says n={header['n']}, the log has {len(entries)} entries")
    window = sum(d for _, d, _, _ in segments)
    print(f"Window: {window:,.0f} us (the last switch has no known end)\n".replace(",", " "))

    print("## Підсумок по задачах\n")
    print("| Задача | Запусків | Сумарно, мкс | Частка вікна, % | Найдовший запуск, мкс |")
    print("| --- | ---: | ---: | ---: | ---: |")
    for name, s in sorted(summary(segments).items(), key=lambda kv: -kv[1]["total"]):
        share = s["total"] * 100.0 / window if window else 0.0
        print(f"| {name} | {s['runs']} | {s['total']:,.1f} | {share:.1f} | {s['max']:,.1f} |".replace(",", " "))

    print(f"\n## Перші {min(args.rows, len(segments))} сегментів\n")
    print("| t, мкс | Задача | Тривалість, мкс |")
    print("| ---: | --- | ---: |")
    for start, dur, name, _ in segments[:args.rows]:
        print(f"| {start:,.1f} | {name} | {dur:,.1f} |".replace(",", " "))

    print("\n## Діаграма (кожен символ — частина вікна; `.` = IDLE)\n")
    print("```\n" + gantt(segments, args.width) + "\n```")

    cands = preemption_candidates(segments, prios)
    print("\n## Імовірні витіснення (A → B → A, пріоритет B вищий за A)\n")
    if not prios:
        print("Немає знімка `rtos tasks` у логу: пріоритети невідомі, перевірка пропущена.")
    elif not cands:
        print("Таких послідовностей у цьому вікні немає.")
    else:
        for t, a, b in cands[:20]:
            print(f"- t={t:,.1f} мкс: {a} витіснена задачею {b}".replace(",", " "))
        if len(cands) > 20:
            print(f"- ... ще {len(cands) - 20}")
        print("\nУвага: якщо A сама заблокувалась у цей момент, послідовність виглядає так само; "
              "підтвердження дає логічний аналізатор.")

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["start_us", "duration_us", "task"])
            for start, dur, name, _ in segments:
                w.writerow([f"{start:.3f}", f"{dur:.3f}", name])
        print(f"\nwritten {args.csv}")
    if args.png:
        write_png(segments, args.png)
    return 0


if __name__ == "__main__":
    sys.exit(main())
