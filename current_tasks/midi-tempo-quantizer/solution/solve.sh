#!/usr/bin/env bash
# harbor-task midi-tempo-quantizer
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/midiq/quantize.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing midiq/quantize.py" >&2
  exit 1
fi

cd "$task_root"
cat > midiq/quantize.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from typing import Any


def qtick(tick: int, grid: int) -> int:
    return ((tick + grid // 2) // grid) * grid


def bpm(us_per_quarter: int) -> float:
    return round(60000000 / us_per_quarter, 6)


def valid_int(value: Any, minimum: int = 0) -> bool:
    return isinstance(value, int) and value >= minimum


def build_tempo_map(payload: dict[str, Any], errors: list[dict[str, str]]) -> list[dict[str, int | float]]:
    grid = int(payload.get("tempo_grid", 1) or 1)
    default_us = int(payload.get("default_us_per_quarter", 500000) or 500000)
    by_tick: dict[int, int] = {}
    order: list[int] = []
    for index, tempo in enumerate(payload.get("tempos") or []):
        tid = str(tempo.get("id", index)) if isinstance(tempo, dict) else str(index)
        if not isinstance(tempo, dict) or not valid_int(tempo.get("tick")) or not valid_int(tempo.get("us_per_quarter"), 1):
            errors.append({"id": tid, "kind": "invalid_tempo", "detail": "tempo requires non-negative tick and positive us_per_quarter"})
            continue
        tick = qtick(tempo["tick"], grid)
        by_tick[tick] = tempo["us_per_quarter"]
        order.append(tick)
    if 0 not in by_tick:
        by_tick[0] = default_us
    return [{"tick": tick, "us_per_quarter": by_tick[tick], "bpm": bpm(by_tick[tick])} for tick in sorted(by_tick)]


def seconds_at(tick: int, tempo_map: list[dict[str, int | float]], ppq: int) -> float:
    total = 0.0
    last_tick = 0
    last_us = int(tempo_map[0]["us_per_quarter"])
    for tempo in tempo_map[1:]:
        tempo_tick = int(tempo["tick"])
        if tempo_tick >= tick:
            break
        total += (tempo_tick - last_tick) * last_us / ppq / 1_000_000
        last_tick = tempo_tick
        last_us = int(tempo["us_per_quarter"])
    total += (tick - last_tick) * last_us / ppq / 1_000_000
    return round(total, 6)


def quantize(payload: dict[str, Any]) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    ppq = int(payload.get("ppq", 480) or 480)
    note_grid = int(payload.get("note_grid", 1) or 1)
    tempo_map = build_tempo_map(payload, errors)
    notes = []
    for index, note in enumerate(payload.get("notes") or []):
        nid = str(note.get("id", index)) if isinstance(note, dict) else str(index)
        if not isinstance(note, dict) or not valid_int(note.get("tick")) or not valid_int(note.get("duration"), 1) or not valid_int(note.get("pitch")):
            errors.append({"id": nid, "kind": "invalid_note", "detail": "note requires tick, positive duration, and pitch"})
            continue
        start = qtick(note["tick"], note_grid)
        end = qtick(note["tick"] + note["duration"], note_grid)
        if end < start:
            end = start
        notes.append({
            "id": nid,
            "pitch": note["pitch"],
            "tick": start,
            "duration": end - start,
            "start_seconds": seconds_at(start, tempo_map, ppq),
            "end_seconds": seconds_at(end, tempo_map, ppq),
            "drift_ticks": start - note["tick"],
            "_order": index,
        })
    notes.sort(key=lambda n: (n["tick"], n["_order"]))
    for note in notes:
        del note["_order"]
    return {"tempo_map": tempo_map, "notes": notes, "errors": errors, "valid": not errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(quantize(payload), handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
