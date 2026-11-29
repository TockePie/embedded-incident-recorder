#!/usr/bin/env python3
"""Count lines of C code the same way in both firmware versions.

Counts code / comment / blank lines of .c and .h files (a simple C-comment
state machine, no external tools). Run it in the lab 3 checkout (git tag lab3)
and in the lab 4 checkout with the same arguments, then compare. Vendor code
(HAL, CMSIS, the RTOS kernel) is excluded by default: the aim is the
application layer.

Usage:
    python tools/count_loc.py firmware/App
    python tools/count_loc.py firmware/App --exclude metrics     # without the measurement module
    python tools/count_loc.py firmware/App --by-dir --json
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

DEFAULT_EXCLUDE = ["Drivers", "Middlewares", "build", ".git"]
EXTENSIONS = {".c", ".h"}


def count_text(text):
    code = comment = blank = 0
    in_block = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            blank += 1
            continue
        has_code = False
        i = 0
        while i < len(line):
            if in_block:
                end = line.find("*/", i)
                if end < 0:
                    i = len(line)
                else:
                    in_block = False
                    i = end + 2
            elif line.startswith("//", i):
                break
            elif line.startswith("/*", i):
                in_block = True
                i += 2
            elif line[i] in " \t":
                i += 1
            else:
                has_code = True
                # skip a string literal so that "/*" inside it is not a comment
                if line[i] == '"':
                    i += 1
                    while i < len(line) and line[i] != '"':
                        i += 2 if line[i] == "\\" else 1
                i += 1
        if has_code:
            code += 1
        else:
            comment += 1
    return code, comment, blank


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("roots", nargs="+", help="directories to scan")
    parser.add_argument("--exclude", action="append", default=[],
                        help="path component to skip (can be repeated)")
    parser.add_argument("--no-default-exclude", action="store_true")
    parser.add_argument("--by-dir", action="store_true", help="list per sub-directory")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    exclude = set(args.exclude) | (set() if args.no_default_exclude else set(DEFAULT_EXCLUDE))
    totals = defaultdict(int)
    per_dir = defaultdict(lambda: defaultdict(int))
    files = 0
    for root in args.roots:
        root_path = Path(root)
        for path in sorted(root_path.rglob("*")):
            if path.suffix not in EXTENSIONS or not path.is_file():
                continue
            if exclude & set(path.relative_to(root_path).parts):
                continue
            code, comment, blank = count_text(path.read_text(encoding="utf-8", errors="replace"))
            files += 1
            for key, val in (("code", code), ("comment", comment), ("blank", blank)):
                totals[key] += val
                per_dir[str(path.parent.relative_to(root_path)) or "."][key] += val
            per_dir[str(path.parent.relative_to(root_path)) or "."]["files"] += 1

    result = {"files": files, "code": totals["code"], "comment": totals["comment"],
              "blank": totals["blank"], "total": sum(totals.values()),
              "excluded": sorted(exclude)}
    if args.by_dir:
        result["by_dir"] = {k: dict(v) for k, v in sorted(per_dir.items())}
    if args.json:
        json.dump(result, sys.stdout, indent=2, ensure_ascii=False)
        print()
        return 0
    print(f"files={files} code={totals['code']} comment={totals['comment']} "
          f"blank={totals['blank']} total={result['total']}  (excluded: {', '.join(sorted(exclude))})")
    if args.by_dir:
        print("\n| Каталог | Файлів | Код | Коментарі | Порожні |")
        print("| --- | ---: | ---: | ---: | ---: |")
        for name, d in sorted(per_dir.items()):
            print(f"| {name} | {d['files']} | {d['code']} | {d['comment']} | {d['blank']} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
