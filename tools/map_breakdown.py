#!/usr/bin/env python3
"""Break the Flash and RAM use of a GNU ld map file down by component.

Reads the ``.map`` file produced by the firmware build (``-Wl,-Map=...``) and
adds up the size of every input section per object file and per category
(FreeRTOS kernel, HAL, application modules, C library, ...). It answers the
question "what exactly did the RTOS cost": run it on the lab 3 map and on the
lab 4 map and compare (``--baseline``).

Flash  = .text + .rodata + vector table + .ARM.* + load image of .data
RAM    = .data + .bss (+ the linker's heap/stack reserve, shown separately)
The ``size``-compatible line (text / data / bss) lets you check the result
against ``arm-none-eabi-size`` (its bss includes the heap/stack reserve).

Usage:
    python tools/map_breakdown.py firmware/build/IncidentRecorder.map
    python tools/map_breakdown.py lab4.map --baseline lab3.map
    python tools/map_breakdown.py lab4.map --kernel        # kernel objects only
    python tools/map_breakdown.py lab4.map --top 20 --csv objects.csv
"""

import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

HEX = r"0x[0-9a-fA-F]+"
OUT_SECTION_RE = re.compile(rf"^(\.[A-Za-z0-9_.]+|COMMON)(?:\s+{HEX}\s+{HEX})?")
INPUT_LONG_RE = re.compile(r"^ (\.\S+)\s*$")
INPUT_FULL_RE = re.compile(rf"^ (\.\S+|COMMON)\s+({HEX})\s+({HEX})\s+(\S.*)$")
INPUT_CONT_RE = re.compile(rf"^\s+({HEX})\s+({HEX})\s+(\S.*)$")
SIZE_ONLY_RE = re.compile(rf"^\s+({HEX})\s+({HEX})\s*$")
FILL_RE = re.compile(rf"^ \*fill\*\s+{HEX}\s+({HEX})")

KERNEL_MARK = "FreeRTOS-Kernel"

CATEGORY_RULES = [
    (lambda p: p == "/linker reserve", "linker heap/stack reserve"),
    (lambda p: KERNEL_MARK in p, "FreeRTOS kernel"),
    (lambda p: "STM32F4xx_HAL_Driver" in p, "HAL"),
    (lambda p: "Drivers/CMSIS" in p or "system_stm32" in p, "CMSIS / system"),
    (lambda p: "startup" in p.lower(), "startup"),
    (lambda p: "/App/Src/metrics/" in p, "App: metrics"),
    (lambda p: "/App/Src/services/" in p, "App: services"),
    (lambda p: "/App/Src/drivers/" in p, "App: drivers"),
    (lambda p: "/App/Src/app/" in p, "App: app / rtos"),
    (lambda p: "/App/Src/bsp/" in p or "/App/Src/utils/" in p, "App: bsp / utils"),
    (lambda p: "/Middlewares/qpc/" in p, "QP/C framework"),
    (lambda p: "/App/Src/ao/" in p, "App: active objects"),
    (lambda p: "/Core/" in p, "Core (CubeMX)"),
    (lambda p: ".a(" in p or "libgcc" in p or "libc" in p or "libm" in p
     or "libnosys" in p or p.startswith("/usr/"), "C library / libgcc"),
]


def category_of(path):
    p = "/" + path.replace("\\", "/").lstrip("/")
    for test, name in CATEGORY_RULES:
        if test(p):
            return name
    return "other"


def object_of(path):
    path = path.replace("\\", "/")
    m = re.search(r"([^/()]+\.a)\(([^)]+)\)", path)
    if m:
        return f"{m.group(1)}({m.group(2)})"
    return path.rsplit("/", 1)[-1]


def section_class(output_name):
    n = output_name
    if n.startswith((".text", ".rodata", ".isr_vector", ".ARM", ".init", ".fini",
                     ".preinit", ".eh_frame", ".ctors", ".dtors")):
        return "flash"
    if n.startswith(".data"):
        return "data"          # initial values live in Flash, variables in RAM
    if n.startswith(".bss") or n == "COMMON":
        return "bss"
    if n.startswith("._user_heap_stack"):
        return "reserve"
    return "other"


def parse_map(path):
    """Return a list of (output_section, input_section, size, object_path)."""
    entries = []
    in_map = False
    out_name = None
    pending = None
    reserve_counted = False
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if not in_map:
            if line.startswith("Linker script and memory map"):
                in_map = True
            continue
        if line and not line[0].isspace():
            m = OUT_SECTION_RE.match(line)
            if m:
                out_name = m.group(1)
                reserve_counted = False
                one_line = re.match(rf"^\S+\s+{HEX}\s+({HEX})", line)
                if out_name.startswith("._user_heap_stack") and one_line:
                    size = int(one_line.group(1), 16)
                    if size:
                        entries.append((out_name, out_name, size, "linker reserve"))
                        reserve_counted = True
            pending = None
            continue
        if out_name is None:
            continue
        if out_name.startswith("._user_heap_stack") and not reserve_counted:
            m = SIZE_ONLY_RE.match(line)
            if m:
                size = int(m.group(2), 16)
                if size:
                    entries.append((out_name, out_name, size, "linker reserve"))
                reserve_counted = True
                continue
        m = INPUT_FULL_RE.match(line)
        if m:
            size = int(m.group(3), 16)
            if size:
                entries.append((out_name, m.group(1), size, m.group(4).strip()))
            pending = None
            continue
        m = INPUT_LONG_RE.match(line)
        if m:
            pending = m.group(1)
            continue
        m = INPUT_CONT_RE.match(line)
        if m and pending:
            size = int(m.group(2), 16)
            if size:
                entries.append((out_name, pending, size, m.group(3).strip()))
            pending = None
            continue
        m = FILL_RE.match(line)
        if m:
            size = int(m.group(1), 16)
            if size:
                entries.append((out_name, "*fill*", size, "*fill*"))
    return entries


def summarize(entries):
    """Totals per category and per object."""
    cats = defaultdict(lambda: defaultdict(int))
    objs = defaultdict(lambda: defaultdict(int))
    obj_cat = {}
    totals = defaultdict(int)
    heap_array = 0
    for out_name, in_name, size, path in entries:
        cls = section_class(out_name)
        if cls == "other":
            continue
        cat = category_of(path) if path != "*fill*" else "padding"
        obj = object_of(path)
        cats[cat][cls] += size
        objs[(cat, obj)][cls] += size
        obj_cat[obj] = cat
        totals[cls] += size
        if "ucHeap" in in_name:
            heap_array += size
    return {"cats": cats, "objs": objs, "totals": totals, "heap_array": heap_array}


def flash_of(d):
    return d.get("flash", 0) + d.get("data", 0)


def ram_of(d):
    return d.get("data", 0) + d.get("bss", 0)


def fmt(n):
    return f"{n:,}".replace(",", " ")


def md_table(header, rows):
    lines = ["| " + " | ".join(header) + " |",
             "| " + " | ".join(["---"] + ["---:"] * (len(header) - 1)) + " |"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def size_line(s):
    t = s["totals"]
    return (f"size-compatible: text={fmt(t.get('flash', 0))} data={fmt(t.get('data', 0))} "
            f"bss={fmt(t.get('bss', 0) + t.get('reserve', 0))} "
            f"(bss includes heap/stack reserve {fmt(t.get('reserve', 0))})")


def categories_table(s, base=None):
    cats = sorted(set(s["cats"]) | set(base["cats"] if base else []))
    header = ["Категорія", "Flash, Б", "RAM, Б"]
    if base:
        header += ["Flash Δ", "RAM Δ"]
    rows = []
    tot_f = tot_r = 0
    for cat in cats:
        f, r = flash_of(s["cats"].get(cat, {})), ram_of(s["cats"].get(cat, {}))
        tot_f += f
        tot_r += r
        row = [cat, fmt(f), fmt(r)]
        if base:
            bf, br = flash_of(base["cats"].get(cat, {})), ram_of(base["cats"].get(cat, {}))
            row += [f"{f - bf:+,}".replace(",", " "), f"{r - br:+,}".replace(",", " ")]
        rows.append(row)
    total = ["**Разом**", f"**{fmt(tot_f)}**", f"**{fmt(tot_r)}**"]
    if base:
        bf = sum(flash_of(v) for v in base["cats"].values())
        br = sum(ram_of(v) for v in base["cats"].values())
        total += [f"**{tot_f - bf:+,}**".replace(",", " "), f"**{tot_r - br:+,}**".replace(",", " ")]
    rows.append(total)
    return md_table(header, rows)


def objects_table(s, top, only_kernel=False):
    items = []
    for (cat, obj), d in s["objs"].items():
        if only_kernel and cat != "FreeRTOS kernel":
            continue
        items.append((cat, obj, flash_of(d), ram_of(d)))
    items.sort(key=lambda it: (-(it[2] + it[3]), it[1]))
    rows = [[obj, cat, fmt(f), fmt(r)] for cat, obj, f, r in (items if only_kernel else items[:top])]
    return md_table(["Об'єкт", "Категорія", "Flash, Б", "RAM, Б"], rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("map", help="linker map file")
    parser.add_argument("--baseline", help="map of the other build (e.g. lab 3) for the delta")
    parser.add_argument("--top", type=int, default=15, help="largest objects to list")
    parser.add_argument("--kernel", action="store_true", help="list only FreeRTOS kernel objects")
    parser.add_argument("--csv", help="write all objects to a CSV file")
    args = parser.parse_args(argv)

    entries = parse_map(args.map)
    if not entries:
        raise SystemExit("No sections found: is this a GNU ld map with a memory map section?")
    s = summarize(entries)
    base = summarize(parse_map(args.baseline)) if args.baseline else None

    print(f"# {args.map}" + (f"  (baseline: {args.baseline})" if base else ""))
    print("\n## За категоріями\n")
    print(categories_table(s, base))
    print("\n" + size_line(s))
    if base:
        print("baseline " + size_line(base))
    if s["heap_array"]:
        print(f"\nHeap ОС (ucHeap, у .bss): {fmt(s['heap_array'])} Б")
    print("\n## Об'єкти" + (" ядра FreeRTOS" if args.kernel else f" (найбільші {args.top})") + "\n")
    print(objects_table(s, args.top, args.kernel))

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["category", "object", "flash_bytes", "ram_bytes"])
            for (cat, obj), d in sorted(s["objs"].items()):
                w.writerow([cat, obj, flash_of(d), ram_of(d)])
        print(f"\nwritten {args.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
