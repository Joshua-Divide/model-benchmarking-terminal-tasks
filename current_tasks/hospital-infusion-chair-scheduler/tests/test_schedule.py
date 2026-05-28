# harbor-task hospital-infusion-chair-scheduler
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))
MODULE = "infusionsched.schedule"
CASES = [{'name': 'single_job_schedules_at_release', 'payload': {'resources': [{'id': 'arm', 'capacity': 2}], 'jobs': [{'id': 'hospital_infusion_chair_scheduler-a', 'duration': 5, 'demand': {'arm': 1}, 'depends': [], 'release': 3, 'due': 20, 'priority': 1}]}}, {'name': 'dependencies_delay_children_until_completion', 'payload': {'resources': [{'id': 'cpu', 'capacity': 1}], 'jobs': [{'id': 'a', 'duration': 4, 'demand': {'cpu': 1}, 'depends': [], 'release': 0, 'due': 10, 'priority': 1}, {'id': 'b', 'duration': 2, 'demand': {'cpu': 1}, 'depends': ['a'], 'release': 0, 'due': 10, 'priority': 9}]}}, {'name': 'priority_due_and_id_break_ties', 'payload': {'resources': [{'id': 'bay', 'capacity': 1}], 'jobs': [{'id': 'z', 'duration': 1, 'demand': {'bay': 1}, 'depends': [], 'release': 0, 'due': 5, 'priority': 1}, {'id': 'a', 'duration': 1, 'demand': {'bay': 1}, 'depends': [], 'release': 0, 'due': 3, 'priority': 1}, {'id': 'p', 'duration': 1, 'demand': {'bay': 1}, 'depends': [], 'release': 0, 'due': 9, 'priority': 2}]}}, {'name': 'parallel_jobs_share_capacity', 'payload': {'resources': [{'id': 'slot', 'capacity': 3}], 'jobs': [{'id': 'a', 'duration': 5, 'demand': {'slot': 1}, 'depends': [], 'release': 0, 'due': 10, 'priority': 1}, {'id': 'b', 'duration': 5, 'demand': {'slot': 2}, 'depends': [], 'release': 0, 'due': 10, 'priority': 1}, {'id': 'c', 'duration': 1, 'demand': {'slot': 1}, 'depends': [], 'release': 0, 'due': 10, 'priority': 1}]}}, {'name': 'demand_over_capacity_rejects_job', 'payload': {'resources': [{'id': 'tool', 'capacity': 1}], 'jobs': [{'id': 'huge', 'duration': 1, 'demand': {'tool': 2}, 'depends': [], 'release': 0, 'due': 10, 'priority': 1}]}}, {'name': 'missing_dependency_rejects_job', 'payload': {'resources': [{'id': 'tool', 'capacity': 1}], 'jobs': [{'id': 'x', 'duration': 1, 'demand': {'tool': 1}, 'depends': ['missing'], 'release': 0, 'due': 10, 'priority': 1}]}}, {'name': 'cycle_is_reported_for_remaining_jobs', 'payload': {'resources': [{'id': 'tool', 'capacity': 1}], 'jobs': [{'id': 'a', 'duration': 1, 'demand': {'tool': 1}, 'depends': ['b'], 'release': 0, 'due': 10, 'priority': 1}, {'id': 'b', 'duration': 1, 'demand': {'tool': 1}, 'depends': ['a'], 'release': 0, 'due': 10, 'priority': 1}]}}, {'name': 'time_advances_to_next_release', 'payload': {'resources': [{'id': 'r', 'capacity': 1}], 'jobs': [{'id': 'a', 'duration': 1, 'demand': {'r': 1}, 'depends': [], 'release': 10, 'due': 20, 'priority': 1}, {'id': 'b', 'duration': 1, 'demand': {'r': 1}, 'depends': [], 'release': 12, 'due': 20, 'priority': 1}]}}, {'name': 'tardy_count_uses_due_time', 'payload': {'resources': [{'id': 'r', 'capacity': 1}], 'jobs': [{'id': 'slow', 'duration': 5, 'demand': {'r': 1}, 'depends': [], 'release': 0, 'due': 3, 'priority': 1}, {'id': 'later', 'duration': 1, 'demand': {'r': 1}, 'depends': ['slow'], 'release': 0, 'due': 10, 'priority': 1}]}}]
CASE_MAP = {case["name"]: case["payload"] for case in CASES}
SUMMARY_KEYS = ['makespan', 'rejected_count', 'scheduled_count', 'tardy_count']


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


def _run_module(tmp_path: Path, payload: dict) -> dict:
    src = tmp_path / "input.json"
    dst = tmp_path / "output.json"
    src.write_text(json.dumps(payload), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        rc = module.main([str(src), str(dst)])
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert rc == 0
    assert dst.exists(), "CLI did not write the requested output file"
    return json.loads(dst.read_text(encoding="utf-8"))


def _check_case(tmp_path: Path, name: str) -> None:
    payload = CASE_MAP[name]
    expected = solve_payload(json.loads(json.dumps(payload)))
    actual = _run_module(tmp_path, payload)
    assert actual == expected


def test_cli_contract_writes_output_file_and_schema(tmp_path: Path) -> None:
    actual = _run_module(tmp_path, CASES[0]["payload"])
    assert set(actual) == {"valid", "summary", "items", "errors"}
    assert sorted(actual["summary"]) == SUMMARY_KEYS
    assert isinstance(actual["items"], list)
    assert isinstance(actual["errors"], list)
    for err in actual["errors"]:
        assert set(err) == {"code", "path", "detail"}


def test_wrong_argument_count_returns_2() -> None:
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        assert module.main([]) == 2
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass


def test_unparseable_input_returns_2_without_output(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    out = tmp_path / "out.json"
    bad.write_text("{not-json", encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    try:
        module = importlib.import_module(MODULE)
        assert module.main([str(bad), str(out)]) == 2
    finally:
        try:
            sys.path.remove(str(ROOT))
        except ValueError:
            pass
    assert not out.exists()

def test_single_job_schedules_at_release(tmp_path: Path) -> None:
    _check_case(tmp_path, 'single_job_schedules_at_release')

def test_dependencies_delay_children_until_completion(tmp_path: Path) -> None:
    _check_case(tmp_path, 'dependencies_delay_children_until_completion')

def test_priority_due_and_id_break_ties(tmp_path: Path) -> None:
    _check_case(tmp_path, 'priority_due_and_id_break_ties')

def test_parallel_jobs_share_capacity(tmp_path: Path) -> None:
    _check_case(tmp_path, 'parallel_jobs_share_capacity')

def test_demand_over_capacity_rejects_job(tmp_path: Path) -> None:
    _check_case(tmp_path, 'demand_over_capacity_rejects_job')

def test_missing_dependency_rejects_job(tmp_path: Path) -> None:
    _check_case(tmp_path, 'missing_dependency_rejects_job')

def test_cycle_is_reported_for_remaining_jobs(tmp_path: Path) -> None:
    _check_case(tmp_path, 'cycle_is_reported_for_remaining_jobs')

def test_time_advances_to_next_release(tmp_path: Path) -> None:
    _check_case(tmp_path, 'time_advances_to_next_release')

def test_tardy_count_uses_due_time(tmp_path: Path) -> None:
    _check_case(tmp_path, 'tardy_count_uses_due_time')

