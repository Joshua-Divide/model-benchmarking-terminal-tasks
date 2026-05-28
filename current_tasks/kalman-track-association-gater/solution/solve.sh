#!/usr/bin/env bash
# harbor-task kalman-track-association-gater
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
target=""
for candidate in "${TASK_ROOT:-}" "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -n "$candidate" ] && [ -f "$candidate/kalmangate/associate.py" ]; then
    target="$candidate/kalmangate/associate.py"
    break
  fi
done

if [ -z "$target" ]; then
  echo "could not locate kalmangate/associate.py" >&2
  exit 1
fi

cat > "$target" <<'PY'
from __future__ import annotations

import json
import math
import sys
from typing import Any


def rounded(value: float) -> float:
    value = round(float(value), 6)
    return 0.0 if value == -0.0 else value


def error(code: str, message: str) -> dict[str, Any]:
    return {
        "ok": False,
        "errors": [{"code": code, "message": message}],
        "assignments": [],
        "unassigned_tracks": [],
        "unassigned_detections": [],
        "candidates": [],
    }


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def vector(value: Any, length: int) -> list[float] | None:
    if not isinstance(value, list) or len(value) != length:
        return None
    if not all(is_number(item) for item in value):
        return None
    return [float(item) for item in value]


def matrix(value: Any, rows: int, cols: int) -> list[list[float]] | None:
    if not isinstance(value, list) or len(value) != rows:
        return None
    out: list[list[float]] = []
    for row in value:
        parsed = vector(row, cols)
        if parsed is None:
            return None
        out.append(parsed)
    return out


def matmul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [[sum(a[i][k] * b[k][j] for k in range(len(b))) for j in range(len(b[0]))] for i in range(len(a))]


def transpose(a: list[list[float]]) -> list[list[float]]:
    return [list(row) for row in zip(*a)]


def predict(track: dict[str, Any], frame_time: float, q: float) -> tuple[list[float], list[list[float]]]:
    state = track["state"]
    p = track["covariance"]
    dt = frame_time - track["t"]
    predicted = [state[0] + state[2] * dt, state[1] + state[3] * dt, state[2], state[3]]
    f = [[1.0, 0.0, dt, 0.0], [0.0, 1.0, 0.0, dt], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    fp = matmul(f, p)
    cov = matmul(fp, transpose(f))
    qmat = [
        [(dt**4) / 4.0 * q, 0.0, (dt**3) / 2.0 * q, 0.0],
        [0.0, (dt**4) / 4.0 * q, 0.0, (dt**3) / 2.0 * q],
        [(dt**3) / 2.0 * q, 0.0, (dt**2) * q, 0.0],
        [0.0, (dt**3) / 2.0 * q, 0.0, (dt**2) * q],
    ]
    for i in range(4):
        for j in range(4):
            cov[i][j] += qmat[i][j]
    return predicted, cov


def parse(data: Any) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if not isinstance(data, dict):
        return None, error("bad_schema", "input must be a JSON object")
    if not is_number(data.get("time")):
        return None, error("bad_schema", "time must be a finite number")
    gating = data.get("gating")
    if not isinstance(gating, dict) or not is_number(gating.get("mahalanobis2")):
        return None, error("bad_schema", "gating.mahalanobis2 is required")
    q = gating.get("process_variance", 0.0)
    if not is_number(q) or q < 0:
        return None, error("bad_schema", "gating.process_variance must be a non-negative number")
    max_abs = gating.get("max_abs_residual", [float("inf"), float("inf")])
    if max_abs == [float("inf"), float("inf")]:
        pass
    else:
        parsed_abs = vector(max_abs, 2)
        if parsed_abs is None or parsed_abs[0] < 0 or parsed_abs[1] < 0:
            return None, error("bad_schema", "gating.max_abs_residual must contain two non-negative numbers")
        max_abs = parsed_abs

    tracks_raw = data.get("tracks")
    detections_raw = data.get("detections")
    if not isinstance(tracks_raw, list) or not isinstance(detections_raw, list):
        return None, error("bad_schema", "tracks and detections must be lists")

    tracks = []
    seen_tracks: set[str] = set()
    for item in tracks_raw:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not is_number(item.get("t")):
            return None, error("bad_schema", "each track needs id and t")
        if item["id"] in seen_tracks:
            return None, error("duplicate_track", f"duplicate track id {item['id']}")
        state = vector(item.get("state"), 4)
        cov = matrix(item.get("covariance"), 4, 4)
        if state is None or cov is None:
            return None, error("bad_covariance", f"track {item['id']} has invalid state or covariance")
        seen_tracks.add(item["id"])
        tracks.append({"id": item["id"], "t": float(item["t"]), "state": state, "covariance": cov})

    detections = []
    seen_detections: set[str] = set()
    for item in detections_raw:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            return None, error("bad_schema", "each detection needs id")
        if item["id"] in seen_detections:
            return None, error("duplicate_detection", f"duplicate detection id {item['id']}")
        z = vector(item.get("z"), 2)
        cov = matrix(item.get("covariance"), 2, 2)
        if z is None or cov is None:
            return None, error("bad_covariance", f"detection {item['id']} has invalid measurement or covariance")
        seen_detections.add(item["id"])
        detections.append({"id": item["id"], "z": z, "covariance": cov})

    return {
        "time": float(data["time"]),
        "threshold": float(gating["mahalanobis2"]),
        "process_variance": float(q),
        "max_abs": [float(max_abs[0]), float(max_abs[1])],
        "tracks": tracks,
        "detections": detections,
    }, None


def solve(data: Any) -> dict[str, Any]:
    parsed, err = parse(data)
    if err is not None:
        return err
    assert parsed is not None
    predictions: dict[str, tuple[list[float], list[list[float]]]] = {}
    for track in parsed["tracks"]:
        predictions[track["id"]] = predict(track, parsed["time"], parsed["process_variance"])

    candidates: list[dict[str, Any]] = []
    accepted_by_track: dict[str, list[dict[str, Any]]] = {track["id"]: [] for track in parsed["tracks"]}
    for track in parsed["tracks"]:
        pred, cov = predictions[track["id"]]
        for det in parsed["detections"]:
            residual = [det["z"][0] - pred[0], det["z"][1] - pred[1]]
            s00 = cov[0][0] + det["covariance"][0][0]
            s01 = cov[0][1] + det["covariance"][0][1]
            s10 = cov[1][0] + det["covariance"][1][0]
            s11 = cov[1][1] + det["covariance"][1][1]
            determinant = s00 * s11 - s01 * s10
            if determinant <= 1e-12 or not math.isfinite(determinant):
                return error("singular_innovation", f"innovation covariance is singular for {track['id']} and {det['id']}")
            inv00 = s11 / determinant
            inv01 = -s01 / determinant
            inv10 = -s10 / determinant
            inv11 = s00 / determinant
            d2 = residual[0] * (inv00 * residual[0] + inv01 * residual[1]) + residual[1] * (inv10 * residual[0] + inv11 * residual[1])
            if abs(residual[0]) > parsed["max_abs"][0] or abs(residual[1]) > parsed["max_abs"][1]:
                accepted = False
                reason = "position_delta"
            elif d2 > parsed["threshold"]:
                accepted = False
                reason = "mahalanobis"
            else:
                accepted = True
                reason = "accepted"
            row = {
                "track_id": track["id"],
                "detection_id": det["id"],
                "_cost": d2,
                "mahalanobis2": rounded(d2),
                "residual": [rounded(residual[0]), rounded(residual[1])],
                "predicted": [rounded(pred[0]), rounded(pred[1])],
                "accepted": accepted,
                "reason": reason,
            }
            candidates.append(row)
            if accepted:
                accepted_by_track[track["id"]].append(row)

    tracks = parsed["tracks"]
    best_key: tuple[Any, ...] | None = None
    best_pairs: list[dict[str, Any]] = []

    def search(index: int, used_detections: set[str], pairs: list[dict[str, Any]], cost: float) -> None:
        nonlocal best_key, best_pairs
        if index == len(tracks):
            pair_ids = tuple((p["track_id"], p["detection_id"]) for p in pairs)
            key = (-len(pairs), round(cost, 12), pair_ids)
            if best_key is None or key < best_key:
                best_key = key
                best_pairs = list(pairs)
            return
        track_id = tracks[index]["id"]
        search(index + 1, used_detections, pairs, cost)
        for row in accepted_by_track[track_id]:
            if row["detection_id"] in used_detections:
                continue
            used_detections.add(row["detection_id"])
            pairs.append(row)
            search(index + 1, used_detections, pairs, cost + row["_cost"])
            pairs.pop()
            used_detections.remove(row["detection_id"])

    search(0, set(), [], 0.0)
    assigned_tracks = {row["track_id"] for row in best_pairs}
    assigned_detections = {row["detection_id"] for row in best_pairs}
    assignments = [
        {
            "track_id": row["track_id"],
            "detection_id": row["detection_id"],
            "mahalanobis2": row["mahalanobis2"],
            "residual": row["residual"],
            "predicted": row["predicted"],
        }
        for row in sorted(best_pairs, key=lambda r: [t["id"] for t in tracks].index(r["track_id"]))
    ]
    public_candidates = [
        {key: value for key, value in row.items() if key != "_cost" and key != "predicted"}
        for row in candidates
    ]
    return {
        "ok": True,
        "errors": [],
        "assignments": assignments,
        "unassigned_tracks": [track["id"] for track in tracks if track["id"] not in assigned_tracks],
        "unassigned_detections": [det["id"] for det in parsed["detections"] if det["id"] not in assigned_detections],
        "candidates": public_candidates,
    }


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) != 3:
        print("usage: python -m kalmangate.associate INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[1], "r", encoding="utf-8") as handle:
            data = json.load(handle)
        result = solve(data)
    except Exception as exc:  # keep CLI error behavior structured for malformed JSON too
        result = error("bad_schema", str(exc))
    with open(args[2], "w", encoding="utf-8") as handle:
        json.dump(result, handle, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PY
