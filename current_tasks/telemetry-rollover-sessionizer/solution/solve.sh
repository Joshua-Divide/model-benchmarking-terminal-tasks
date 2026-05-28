# harbor-task telemetry-rollover-sessionizer
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/telemetryroll/sessionize.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing telemetryroll/sessionize.py" >&2
  exit 1
fi

cd "$task_root"
cat > telemetryroll/sessionize.py <<'PYCODE'
from __future__ import annotations

import json
import sys

def solve_payload(payload: dict) -> dict:
    modulus = int(payload.get("modulus", 256))
    events = sorted(payload.get("events", []), key=lambda e: (int(e.get("timestamp", 0)), str(e.get("id", ""))))
    windows = payload.get("windows", [])
    errors = []
    items = []
    epoch = 0
    last_seq = None
    last_abs = None
    last_end_by_disc = {}
    discontinuity = 0
    gaps = 0
    overlaps = 0
    for pos, event in enumerate(events):
        seq = int(event.get("seq", 0))
        if event.get("reset"):
            discontinuity += 1
            epoch = 0
            last_seq = None
            last_abs = None
        elif last_seq is not None and seq < last_seq and (last_seq - seq) > modulus // 2:
            epoch += 1
        abs_seq = epoch * modulus + seq
        if last_abs is not None and abs_seq != last_abs + 1 and not event.get("reset"):
            gaps += 1
            errors.append({"code": "sequence_gap", "path": f"events[{pos}]", "detail": f"{last_abs}->{abs_seq}"})
        start = int(event.get("timestamp", 0))
        end = start + int(event.get("duration", 0))
        prev_end = last_end_by_disc.get(discontinuity)
        if prev_end is not None and start < prev_end:
            overlaps += 1
            errors.append({"code": "timestamp_overlap", "path": f"events[{pos}]", "detail": str(event.get("id", pos))})
        last_end_by_disc[discontinuity] = max(prev_end or end, end)
        member = []
        for wpos, window in enumerate(windows):
            wstart, wend = int(window[0]), int(window[1])
            if start < wend and end > wstart:
                member.append(wpos)
        items.append({"id": str(event.get("id", pos)), "absolute_seq": abs_seq, "discontinuity": discontinuity, "start": start, "end": end, "windows": member})
        last_seq = seq
        last_abs = abs_seq
    summary = {"event_count": len(items), "discontinuities": discontinuity, "gaps": gaps, "overlaps": overlaps}
    return {"valid": not errors, "summary": summary, "items": items, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m telemetryroll.sessionize INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError("top-level JSON value must be an object")
        output = solve_payload(payload)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(output, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
