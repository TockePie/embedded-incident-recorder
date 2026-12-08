#!/usr/bin/env python3

import argparse
import json
import re
import sys
from pathlib import Path

PATTERNS = {
    "mutex_or_semaphore_objects": r"\bxSemaphoreCreate\w*\s*\(|\bxQueueCreateMutex\w*\s*\(",
    "semaphore_take_give": r"\bxSemaphore(Take|Give|TakeRecursive|GiveRecursive)\w*\s*\(",
    "freertos_queue_calls": r"\bxQueue(Create|Send|Receive|Peek)\w*\s*\(",
    "task_notifications": r"\b(ulTaskNotifyTake|xTaskNotify\w*|vTaskNotifyGiveFromISR)\s*\(",
    "event_groups": r"\b(xEventGroup\w+)\s*\(",
    "blocking_delays": r"\b(vTaskDelay|vTaskDelayUntil|HAL_Delay)\s*\(",
    "xTaskCreate_calls": r"\bxTaskCreate\w*\s*\(",
    "qp_Q_TRAN": r"\bQ_TRAN\s*\(",
    "qp_QActive_start": r"\bQActive_start\s*\(",
    "qp_time_events_armed": r"\bQTimeEvt_armX\s*\(",
    "qp_publish": r"\bQACTIVE_PUBLISH\s*\(",
    "qp_post": r"\bQACTIVE_POST\w*\s*\(",
}
EXCLUDE_DIRS = {"Drivers", "Middlewares", "build", ".git", "tests"}


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("root")
    ap.add_argument("--include-metrics", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        sys.exit(f"not a directory: {root}")
    totals = {k: 0 for k in PATTERNS}
    per_file = {}
    for path in sorted(root.rglob("*.[ch]")):
        parts = set(path.parts)
        if parts & EXCLUDE_DIRS:
            continue
        if not args.include_metrics and "metrics" in parts:
            continue
        text = strip_comments(path.read_text(errors="replace"))
        for key, rx in PATTERNS.items():
            n = len(re.findall(rx, text))
            if n:
                totals[key] += n
                per_file.setdefault(str(path), {})[key] = n

    if args.json:
        print(json.dumps({"totals": totals, "files": per_file}, indent=2))
        return
    width = max(len(k) for k in totals)
    for key, value in totals.items():
        print(f"{key:<{width}}  {value}")
    print("\nBy file:")
    for name, counts in per_file.items():
        print(f"  {name}: " + ", ".join(f"{k}={v}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
