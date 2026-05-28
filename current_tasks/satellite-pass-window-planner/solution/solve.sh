#!/usr/bin/env bash
# harbor-task satellite-pass-window-planner
set -euo pipefail
script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/satpass/plan.py" ]; then task_root="$(cd "$candidate" && pwd)"; break; fi
done
if [ -z "$task_root" ]; then echo "could not locate task root containing satpass/plan.py" >&2; exit 1; fi
cd "$task_root"
cat > satpass/plan.py <<'PYCODE'
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from typing import Any


def parse_time(text: str) -> datetime:
    if not isinstance(text, str) or not text.endswith("Z"):
        raise ValueError("timestamps must end in Z")
    return datetime.fromisoformat(text[:-1] + "+00:00").astimezone(timezone.utc)


def fmt_time(dt: datetime) -> str:
    if dt.microsecond:
        dt = dt.replace(microsecond=round(dt.microsecond / 1000000) * 1000000)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def interp(t1: datetime, e1: float, t2: datetime, e2: float, threshold: float) -> datetime:
    if e1 == e2:
        return t1
    ratio = (threshold - e1) / (e2 - e1)
    return t1 + (t2 - t1) * ratio


def build_windows(samples: list[dict[str, Any]], threshold: float) -> list[dict[str, Any]]:
    samples = sorted(samples, key=lambda s: s["dt"])
    windows: list[dict[str, Any]] = []
    visible = samples[0]["elevation"] >= threshold
    start = samples[0]["dt"] if visible else None
    segment_samples: list[dict[str, Any]] = [samples[0]] if visible else []
    for prev, cur in zip(samples, samples[1:]):
        pvis = prev["elevation"] >= threshold
        cvis = cur["elevation"] >= threshold
        if pvis and cvis:
            segment_samples.append(cur)
            continue
        if not pvis and cvis:
            start = interp(prev["dt"], prev["elevation"], cur["dt"], cur["elevation"], threshold)
            segment_samples = [cur]
            visible = True
        elif pvis and not cvis:
            end = interp(prev["dt"], prev["elevation"], cur["dt"], cur["elevation"], threshold)
            windows.append({"start": start, "end": end, "samples": list(segment_samples)})
            start = None
            segment_samples = []
            visible = False
    if visible and start is not None:
        windows.append({"start": start, "end": samples[-1]["dt"], "samples": list(segment_samples)})
    return windows


def merge_windows(windows: list[dict[str, Any]], gap_sec: float) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for win in windows:
        if merged and (win["start"] - merged[-1]["end"]).total_seconds() <= gap_sec:
            merged[-1]["end"] = win["end"]
            merged[-1]["samples"].extend(win["samples"])
        else:
            merged.append({"start": win["start"], "end": win["end"], "samples": list(win["samples"])})
    return merged


def plan(payload: dict[str, Any]) -> dict[str, Any]:
    sites = {s["id"]: float(s.get("min_elevation", 0)) for s in payload.get("sites", [])}
    sats = {s["id"]: int(s.get("priority", 0)) for s in payload.get("satellites", [])}
    min_duration = float(payload.get("min_duration_sec", 0))
    merge_gap = float(payload.get("merge_gap_sec", 0))
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for raw in payload.get("samples", []):
        site = raw["site"]; sat = raw["satellite"]
        row = {
            "site": site,
            "satellite": sat,
            "dt": parse_time(raw["t"]),
            "elevation": float(raw["elevation"]),
            "azimuth": float(raw.get("azimuth", 0)),
        }
        groups.setdefault((site, sat), []).append(row)
        sites.setdefault(site, 0.0)
        sats.setdefault(sat, 0)
    passes: list[dict[str, Any]] = []
    for (site, sat), rows in groups.items():
        if len(rows) < 1:
            continue
        windows = merge_windows(build_windows(rows, sites[site]), merge_gap)
        for win in windows:
            duration = int(round((win["end"] - win["start"]).total_seconds()))
            if duration < min_duration:
                continue
            peak = min(win["samples"], key=lambda s: (-s["elevation"], s["dt"]))
            start = fmt_time(win["start"])
            pid = f"{site}|{sat}|{start}"
            passes.append({
                "id": pid,
                "site": site,
                "satellite": sat,
                "start": start,
                "end": fmt_time(win["end"]),
                "duration_sec": duration,
                "peak_elevation": peak["elevation"],
                "peak_time": fmt_time(peak["dt"]),
                "azimuth_at_peak": peak["azimuth"],
                "priority": sats[sat],
                "_start_dt": win["start"],
                "_end_dt": win["end"],
            })
    passes.sort(key=lambda p: (p["_start_dt"], p["site"], -p["priority"], p["satellite"]))
    conflicts: list[dict[str, Any]] = []
    for i, first in enumerate(passes):
        for second in passes[i + 1:]:
            if first["site"] != second["site"]:
                continue
            overlap = min(first["_end_dt"], second["_end_dt"]) - max(first["_start_dt"], second["_start_dt"])
            sec = int(round(overlap.total_seconds()))
            if sec > 0:
                a, b = sorted([first["id"], second["id"]])
                conflicts.append({"site": first["site"], "first": a, "second": b, "overlap_sec": sec})
    conflicts.sort(key=lambda c: (c["site"], c["first"], c["second"]))
    clean = []
    for p in passes:
        q = dict(p); q.pop("_start_dt"); q.pop("_end_dt")
        clean.append(q)
    return {
        "passes": clean,
        "conflicts": conflicts,
        "summary": {"pass_count": len(clean), "conflict_count": len(conflicts), "site_count": len(sites), "satellite_count": len(sats)},
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError("payload must be object")
        report = plan(payload)
    except Exception:
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
