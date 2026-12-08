#!/usr/bin/env python3
"""Перевірка відповідності діаграм docs/statecharts/src коду firmware/App/Src/ao.

Для кожного AO (<ім'я>_ao_statechart.mmd|dot <-> <ім'я>_ao.c) перевіряється:
  1. множина станів діаграми збігається з обробниками станів у коді
     (static QState <Тип>AO_<стан>(...), окрім *_initial);
  2. кожен сигнал *_SIG, що використовується в коді AO, є на діаграмі;
  3. кожен сигнал діаграми оголошено в ao_signals.h.
Усі інші діаграми (взаємодії, послідовності) перевіряються на те, що їхні
сигнали оголошено в ao_signals.h.
Код повернення: 0 — розбіжностей немає, 1 — є розбіжності.
Запуск з кореня репозиторію: python3 scripts/check_statecharts.py
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "statecharts" / "src"
AO_SRC = ROOT / "firmware" / "App" / "Src" / "ao"
SIG_H = ROOT / "firmware" / "App" / "Inc" / "ao" / "ao_signals.h"

SIG_RE = re.compile(r"\b([A-Z][A-Z0-9_]*_SIG)\b")
SERVICE = {"Q_ENTRY_SIG", "Q_EXIT_SIG", "Q_INIT_SIG", "Q_USER_SIG", "MAX_PUB_SIG"}


def signals(text):
    return {s for s in SIG_RE.findall(text) if s not in SERVICE}


def diagram_states(path, text):
    """Стани діаграми: Mermaid — state "x" as x / state x {; DOT — вузли state_<ім'я>."""
    if path.suffix == ".mmd":
        found = set(re.findall(r'state\s+"(\w+)"\s+as\s+\w+', text))
        found |= set(re.findall(r"state\s+(\w+)\s*\{", text))
        return found
    return set(re.findall(r"^\s*state_(\w+)\s*\[", text, re.M))


def main():
    declared = signals(SIG_H.read_text(encoding="utf-8"))
    errors = 0
    checked = set()

    for diagram in sorted(list(SRC.glob("*_ao_statechart.mmd")) + list(SRC.glob("*_ao_statechart.dot"))):
        name = diagram.name.replace("_ao_statechart" + diagram.suffix, "")
        checked.add(diagram.name)
        code = AO_SRC / f"{name}_ao.c"
        if not code.exists():
            print(f"[FAIL] {diagram.name}: немає {code.name}")
            errors += 1
            continue
        d_text = diagram.read_text(encoding="utf-8")
        c_text = code.read_text(encoding="utf-8")

        d_states = diagram_states(diagram, d_text)
        c_states = {m.group(1) for m in re.finditer(
            r"static\s+QState\s+\w+AO_(\w+)\s*\(", c_text) if m.group(1) != "initial"}
        d_sigs, c_sigs = signals(d_text), signals(c_text)

        ok = True
        if d_states != c_states:
            ok = False
            print(f"[FAIL] {name}: стани діаграми {sorted(d_states)} != код {sorted(c_states)}")
        if c_sigs - d_sigs:
            ok = False
            print(f"[FAIL] {name}: сигнали є в коді, але немає на діаграмі: {sorted(c_sigs - d_sigs)}")
        if d_sigs - declared:
            ok = False
            print(f"[FAIL] {name}: сигнали не оголошені в ao_signals.h: {sorted(d_sigs - declared)}")
        if ok:
            print(f"[ OK ] {name}: станів {len(c_states)}, сигналів у коді {len(c_sigs)}")
        errors += 0 if ok else 1

    for diagram in sorted(list(SRC.glob("*.mmd")) + list(SRC.glob("*.dot"))):
        if diagram.name in checked:
            continue
        bad = signals(diagram.read_text(encoding="utf-8")) - declared
        if bad:
            print(f"[FAIL] {diagram.name}: сигнали не оголошені в ao_signals.h: {sorted(bad)}")
            errors += 1
        else:
            print(f"[ OK ] {diagram.name}: усі сигнали оголошені в ao_signals.h")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
