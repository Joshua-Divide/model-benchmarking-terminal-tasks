# harbor-task audit-log-segment-checkpointer
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/auditsegment/checkpoint.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing auditsegment/checkpoint.py" >&2
  exit 1
fi

cd "$task_root"
cat > auditsegment/checkpoint.py <<'PYCODE'
from __future__ import annotations

import json
import sys

def solve_payload(payload: dict) -> dict:
    snapshot = payload.get("snapshot", {}) or {}
    base_index = int(snapshot.get("last_index", 0))
    base_term = int(snapshot.get("last_term", 0))
    log = [dict(entry) for entry in payload.get("log", [])]
    appends = payload.get("appends", [])
    errors = []
    commit_index = min(int(payload.get("commit_index", base_index)), base_index + len(log))

    log = [e for e in log if int(e.get("index", 0)) > base_index]
    log.sort(key=lambda e: int(e["index"]))
    expected = base_index + 1
    cleaned = []
    for entry in log:
        idx = int(entry.get("index", 0))
        if idx != expected:
            errors.append({"code": "log_gap", "path": f"log[{idx}]", "detail": f"expected {expected}"})
            expected = idx
        cleaned.append({"index": idx, "term": int(entry["term"]), "command": str(entry.get("command", ""))})
        expected = idx + 1
    log = cleaned

    def term_at(index):
        if index == base_index:
            return base_term
        for entry in log:
            if entry["index"] == index:
                return entry["term"]
        return None

    def last_index():
        return log[-1]["index"] if log else base_index

    for apos, append in enumerate(appends):
        prev_index = int(append.get("prev_index", -1))
        prev_term = int(append.get("prev_term", -1))
        if prev_index < base_index or term_at(prev_index) != prev_term:
            errors.append({"code": "prev_mismatch", "path": f"appends[{apos}]", "detail": f"{prev_index}/{prev_term}"})
            continue
        rejected_gap = False
        for raw in append.get("entries", []):
            entry = {"index": int(raw["index"]), "term": int(raw["term"]), "command": str(raw.get("command", ""))}
            if entry["index"] <= base_index:
                continue
            existing_pos = next((i for i, old in enumerate(log) if old["index"] == entry["index"]), None)
            if existing_pos is not None:
                if log[existing_pos]["term"] == entry["term"]:
                    continue
                del log[existing_pos:]
            if entry["index"] != last_index() + 1:
                errors.append({"code": "entry_gap", "path": f"appends[{apos}].entries[{entry['index']}]", "detail": f"last={last_index()}"})
                rejected_gap = True
                break
            log.append(entry)
        if not rejected_gap:
            commit_index = max(commit_index, min(int(append.get("leader_commit", commit_index)), last_index()))

    summary = {
        "last_index": last_index(),
        "last_term": term_at(last_index()) if last_index() >= base_index else base_term,
        "commit_index": commit_index,
        "log_length": len(log),
    }
    return {"valid": not errors, "summary": summary, "items": log, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m auditsegment.checkpoint INPUT.json OUTPUT.json", file=sys.stderr)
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
