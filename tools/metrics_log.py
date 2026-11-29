#!/usr/bin/env python3
"""Parser of Incident Recorder CLI logs (lab 3 super loop and lab 4 FreeRTOS).

A log is a text file saved from the host shell. It may start with a header
line ``# scenario=S3a_worst_case git=PR10 version=1.0.0`` and then contains the
commands typed at the ``IR>`` prompt followed by their output.

Every output line of the form ``[TAG] kind key=value key=value ...`` becomes a
Record. On top of the generic records, small "views" turn the output of one
command (metrics, memory, status, rtos tasks, ...) into plain dictionaries.

Only the Python standard library is used. Nothing is guessed: a value that is
not in the log is simply missing (None) in the view.

Usage:
    python tools/metrics_log.py LOG [LOG ...]          # what the log contains
    python tools/metrics_log.py LOG --json             # all views as JSON
"""

import argparse
import json
import re
import sys
from pathlib import Path

PROMPT_RE = re.compile(r"^IR>\s*(.*?)\s*$")
TAG_RE = re.compile(r"^\[([A-Z][A-Z_ ]*?)\]\s*(.*)$")
KEY_RE = re.compile(r"(?<![\w.])([A-Za-z_][A-Za-z0-9_]*)=")
# keys whose value may contain spaces (task names such as "Tmr Svc", free text)
MULTIWORD_KEYS = {"name", "task", "lock", "reason"}
META_RE = re.compile(r"^#\s*(.*)$")
INT_RE = re.compile(r"^-?\d+$")
FLOAT_RE = re.compile(r"^-?\d+\.\d+$")

# lab 4 commands that have a shorter alias
CMD_ALIASES = {"tasks": "rtos tasks"}


def to_value(text):
    """'12' -> 12, '1.5' -> 1.5, '2.3%' -> 2.3, anything else stays a string."""
    t = text.rstrip(",;")
    if t.endswith("%"):
        t = t[:-1]
    if INT_RE.match(t):
        return int(t)
    if FLOAT_RE.match(t):
        return float(t)
    return text


def parse_fields(rest):
    """'a=1 name=Tmr Svc b=2.5%' -> {'a': 1, 'name': 'Tmr Svc', 'b': 2.5}."""
    matches = list(KEY_RE.finditer(rest))
    fields = {}
    for i, m in enumerate(matches):
        key, tail = m.group(1), rest[m.end():]
        if key in MULTIWORD_KEYS:
            end = matches[i + 1].start() if i + 1 < len(matches) else len(rest)
            raw = rest[m.end():end].strip()
        else:
            raw = tail.split(None, 1)[0] if tail.strip() else ""
        fields[key] = to_value(raw)
    return fields


class Record:
    __slots__ = ("tag", "kind", "fields", "text", "line_no")

    def __init__(self, tag, kind, fields, text, line_no):
        self.tag = tag
        self.kind = kind
        self.fields = fields
        self.text = text
        self.line_no = line_no

    def __repr__(self):
        return f"Record({self.tag!r}, {self.kind!r}, {self.fields!r})"


class Block:
    """One command typed at the prompt and everything it printed."""

    def __init__(self, cmd, index):
        self.cmd = normalize_cmd(cmd)
        self.index = index
        self.records = []

    def find(self, tag, kind=None):
        return [r for r in self.records
                if r.tag == tag and (kind is None or r.kind == kind)]


def normalize_cmd(cmd):
    cmd = " ".join(cmd.lower().split())
    return CMD_ALIASES.get(cmd, cmd)


class Log:
    def __init__(self, path=None):
        self.path = path
        self.meta = {}
        self.blocks = []

    def blocks_for(self, cmd):
        cmd = normalize_cmd(cmd)
        return [b for b in self.blocks if b.cmd == cmd]

    def blocks_starting(self, prefix):
        """Blocks whose command starts with prefix (e.g. all dump pages)."""
        prefix = normalize_cmd(prefix)
        return [b for b in self.blocks if b.cmd == prefix or b.cmd.startswith(prefix + " ")]

    def last(self, cmd):
        found = self.blocks_for(cmd)
        return found[-1] if found else None

    def first(self, cmd):
        found = self.blocks_for(cmd)
        return found[0] if found else None


def parse_text(text, path=None):
    log = Log(path)
    current = Block("", 0)  # output before the first prompt, if any
    log.blocks.append(current)
    for line_no, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip("\r\n")
        meta = META_RE.match(line)
        if meta and not log.blocks[0].records and len(log.blocks) == 1:
            log.meta.update({k: str(v) for k, v in parse_fields(meta.group(1)).items()})
            continue
        prompt = PROMPT_RE.match(line)
        if prompt:
            current = Block(prompt.group(1), len(log.blocks))
            log.blocks.append(current)
            continue
        tag = TAG_RE.match(line)
        if not tag:
            continue
        name, rest = tag.group(1).strip(), tag.group(2)
        words = rest.split(None, 1)
        kind = None
        if words and "=" not in words[0]:
            kind = words[0]
        fields = parse_fields(rest)
        current.records.append(Record(name, kind, fields, rest, line_no))
    return log


def parse_file(path):
    path = Path(path)
    return parse_text(path.read_text(encoding="utf-8", errors="replace"), str(path))


# ---------------------------------------------------------------------------
# Views: one command -> one dictionary
# ---------------------------------------------------------------------------

NON_TASK_KINDS = {"measured_work_load", "loop", "events", "imu_sample",
                  "imu_sample_jitter", "dwt_anomalies", "load"}


def view_metrics(block):
    """Output of 'metrics': load, loop and per-task statistics."""
    if block is None:
        return None
    view = {"load": None, "loop": None, "tasks": {}}
    for rec in block.find("METRICS"):
        f = rec.fields
        if rec.kind == "measured_work_load":
            view["load"] = {"current": f.get("current"), "average": f.get("average"),
                            "max": f.get("max"), "windows": f.get("windows")}
        elif rec.kind == "loop":
            view["loop"] = dict(f)
        elif rec.kind and rec.kind not in NON_TASK_KINDS and "n" in f and "missed" in f:
            view["tasks"][rec.kind] = dict(f)
    return view


def view_events(block):
    """Output of 'metrics events': the queue counters."""
    if block is None:
        return None
    for rec in block.find("METRICS", "events"):
        if "dropped" in rec.fields:
            return {"queued": rec.fields.get("queued"), "dropped": rec.fields["dropped"]}
    return None


def view_imu(block):
    """Output of 'metrics imu' (lab 4 additions, also usable on lab 3 + patch)."""
    if block is None:
        return None
    view = {}
    for rec in block.find("METRICS"):
        if rec.kind == "imu_sample":
            view.update(rec.fields)
        elif rec.kind == "imu_sample_jitter":
            view.update(rec.fields)
        elif rec.kind == "dwt_anomalies" or "dwt_anomalies" in rec.fields:
            view["dwt_anomalies"] = rec.fields.get("dwt_anomalies")
    return view or None


def view_memory(block):
    """Output of 'memory'."""
    if block is None:
        return None
    view = {}
    for rec in block.find("MEMORY"):
        if rec.kind in ("FLASH", "RAM", "HEAP", "STACK"):
            view[rec.kind.lower()] = dict(rec.fields)
    return view or None


def view_status(block):
    """Output of 'status': all key=value pairs merged."""
    if block is None:
        return None
    view = {}
    for rec in block.find("STATUS"):
        view.update(rec.fields)
    return view or None


def view_rtos_tasks(block):
    """Output of 'rtos tasks' (alias 'tasks')."""
    if block is None:
        return None
    view = {"summary": {}, "tasks": {}}
    for rec in block.find("RTOS"):
        if rec.kind == "TASKS":
            view["summary"] = dict(rec.fields)
        elif rec.kind == "TASK" and "name" in rec.fields:
            view["tasks"][str(rec.fields["name"])] = dict(rec.fields)
    return view if view["tasks"] else None


def view_rtos_stacks(block):
    if block is None:
        return None
    out = {}
    for rec in block.find("RTOS", "STACK"):
        if "task" in rec.fields:
            out[str(rec.fields["task"])] = dict(rec.fields)
    return out or None


def view_rtos_heap(block):
    if block is None:
        return None
    for rec in block.find("RTOS", "HEAP"):
        return dict(rec.fields)
    return None


def view_rtos_cost(block):
    if block is None:
        return None
    view = {}
    for rec in block.find("RTOS"):
        if rec.kind in ("CLOCK", "TICK", "SWITCH"):
            view[rec.kind.lower()] = dict(rec.fields)
    return view or None


def view_rtos_locks(block):
    if block is None:
        return None
    view = {"locks": {}, "waits": []}
    for rec in block.find("RTOS"):
        if rec.kind == "LOCK" and "name" in rec.fields:
            view["locks"][str(rec.fields["name"])] = dict(rec.fields)
        elif rec.kind == "LOCK_WAIT":
            view["waits"].append(dict(rec.fields))
    return view if (view["locks"] or view["waits"]) else None


def view_trace(blocks):
    """Merge one or more 'rtos trace dump' pages into one list of switches."""
    header = {}
    entries = {}
    for block in blocks:
        for rec in block.find("RTOS"):
            if rec.kind == "TRACE" and "n" in rec.fields:
                header = dict(rec.fields)
            elif rec.kind == "SWITCH_IN" and "idx" in rec.fields:
                entries[int(rec.fields["idx"])] = dict(rec.fields)
    if not entries:
        return None
    return {"header": header, "entries": [entries[i] for i in sorted(entries)]}


def all_views(log):
    """Every view that can be built from the log, using the last snapshot."""
    return {
        "meta": log.meta,
        "metrics": view_metrics(log.last("metrics")),
        "events": view_events(log.last("metrics events")),
        "imu": view_imu(log.last("metrics imu")),
        "memory": view_memory(log.last("memory")),
        "status": view_status(log.last("status")),
        "rtos_tasks": view_rtos_tasks(log.last("rtos tasks")),
        "rtos_stacks": view_rtos_stacks(log.last("rtos stacks")),
        "rtos_heap": view_rtos_heap(log.last("rtos heap")),
        "rtos_cost": view_rtos_cost(log.last("rtos cost")),
        "rtos_locks": view_rtos_locks(log.last("rtos locks")),
        "trace": view_trace(log.blocks_starting("rtos trace dump")),
    }


def describe(log):
    """Short human readable inventory of what a log contains."""
    counts = {}
    for block in log.blocks:
        if block.cmd:
            counts[block.cmd] = counts.get(block.cmd, 0) + 1
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("logs", nargs="+", help="log files saved from the CLI")
    parser.add_argument("--json", action="store_true", help="print all views as JSON")
    args = parser.parse_args(argv)

    result = {}
    for path in args.logs:
        log = parse_file(path)
        result[path] = all_views(log) if args.json else describe(log)
        if not args.json:
            print(f"{path}: meta={log.meta}")
            for cmd, count in sorted(describe(log).items()):
                print(f"  {count:3d} x {cmd}")
    if args.json:
        json.dump(result, sys.stdout, indent=2, ensure_ascii=False)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
