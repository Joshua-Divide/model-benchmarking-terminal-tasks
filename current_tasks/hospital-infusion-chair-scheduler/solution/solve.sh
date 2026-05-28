# harbor-task hospital-infusion-chair-scheduler
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/infusionsched/schedule.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing infusionsched/schedule.py" >&2
  exit 1
fi

cd "$task_root"
cat > infusionsched/schedule.py <<'PYCODE'
from __future__ import annotations

import json
import sys

def solve_payload(payload: dict) -> dict:
    resources = {str(r["id"]): int(r["capacity"]) for r in payload.get("resources", [])}
    jobs = {str(j["id"]): dict(j) for j in payload.get("jobs", [])}
    errors = []
    for jid, job in jobs.items():
        for res, amount in (job.get("demand", {}) or {}).items():
            if int(amount) > resources.get(str(res), 0):
                errors.append({"code": "demand_exceeds_capacity", "path": f"jobs.{jid}", "detail": str(res)})
        for dep in job.get("depends", []):
            if str(dep) not in jobs:
                errors.append({"code": "missing_dependency", "path": f"jobs.{jid}", "detail": str(dep)})

    scheduled = {}
    running = []
    time = 0
    rejected = {e["path"].split(".")[-1] for e in errors if e["code"] in {"demand_exceeds_capacity", "missing_dependency"}}

    def fits(job, used):
        for res, amount in (job.get("demand", {}) or {}).items():
            if used.get(str(res), 0) + int(amount) > resources.get(str(res), 0):
                return False
        return True

    while len(scheduled) + len(rejected) < len(jobs):
        running = [r for r in running if r["end"] > time]
        completed = set(scheduled)
        used = {}
        for r in running:
            for res, amount in (jobs[r["id"]].get("demand", {}) or {}).items():
                used[str(res)] = used.get(str(res), 0) + int(amount)
        available = []
        for jid, job in jobs.items():
            if jid in scheduled or jid in rejected or any(r["id"] == jid for r in running):
                continue
            if int(job.get("release", 0)) > time:
                continue
            if all(str(dep) in completed for dep in job.get("depends", [])):
                available.append(jid)
        available.sort(key=lambda jid: (-int(jobs[jid].get("priority", 0)), int(jobs[jid].get("due", 10**9)), jid))
        started = False
        for jid in available:
            job = jobs[jid]
            if fits(job, used):
                start = time
                end = start + int(job.get("duration", 0))
                scheduled[jid] = {"id": jid, "start": start, "end": end}
                running.append({"id": jid, "end": end})
                for res, amount in (job.get("demand", {}) or {}).items():
                    used[str(res)] = used.get(str(res), 0) + int(amount)
                started = True
        if len(scheduled) + len(rejected) >= len(jobs):
            break
        future_times = [r["end"] for r in running if r["end"] > time]
        future_times += [int(j.get("release", 0)) for jid, j in jobs.items() if jid not in scheduled and jid not in rejected and int(j.get("release", 0)) > time]
        if future_times:
            time = min(future_times)
        elif not started:
            remaining = sorted(set(jobs) - set(scheduled) - rejected)
            for jid in remaining:
                errors.append({"code": "dependency_cycle", "path": f"jobs.{jid}", "detail": ",".join(remaining)})
                rejected.add(jid)
            break

    items = [scheduled[jid] for jid in sorted(scheduled, key=lambda j: (scheduled[j]["start"], scheduled[j]["id"]))]
    makespan = max([item["end"] for item in items], default=0)
    tardy = sum(1 for item in items if item["end"] > int(jobs[item["id"]].get("due", 10**9)))
    summary = {"scheduled_count": len(items), "rejected_count": len(rejected), "makespan": makespan, "tardy_count": tardy}
    return {"valid": not errors, "summary": summary, "items": items, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m infusionsched.schedule INPUT.json OUTPUT.json", file=sys.stderr)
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
