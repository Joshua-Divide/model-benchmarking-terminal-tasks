#!/usr/bin/env bash
# harbor-task seismology-phase-picker
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
target=""
for candidate in "${TASK_ROOT:-}" "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -n "$candidate" ] && [ -f "$candidate/phasepicker/pick.py" ]; then
    target="$candidate/phasepicker/pick.py"
    break
  fi
done

if [ -z "$target" ]; then
  echo "could not locate phasepicker/pick.py" >&2
  exit 1
fi

cat > "$target" <<'PY'
from __future__ import annotations

import json
import math
import sys
from typing import Any

HUGE_RATIO = 1000000000000.0


def round6(value: float) -> float:
    value = round(float(value), 6)
    return 0.0 if value == -0.0 else value


def fail(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "errors": [{"code": code, "message": message}], "picks": [], "station_metrics": []}


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def parse_samples(value: Any) -> list[float] | None:
    if not isinstance(value, list) or not value or not all(is_number(item) for item in value):
        return None
    return [float(item) for item in value]


def ratio_series(characteristic: list[float], sta_samples: int, lta_samples: int) -> list[float]:
    ratios = [0.0] * len(characteristic)
    prefix = [0.0]
    for value in characteristic:
        prefix.append(prefix[-1] + abs(value))
    for i in range(len(characteristic)):
        sta_start = i - sta_samples + 1
        lta_start = i - lta_samples + 1
        lta_end = i - sta_samples + 1
        if sta_start < 0 or lta_start < 0 or lta_end <= lta_start:
            continue
        sta_avg = (prefix[i + 1] - prefix[sta_start]) / sta_samples
        lta_count = lta_end - lta_start
        lta_avg = (prefix[lta_end] - prefix[lta_start]) / lta_count
        if lta_avg <= 1e-12:
            ratios[i] = HUGE_RATIO if sta_avg > 1e-12 else 0.0
        else:
            ratios[i] = sta_avg / lta_avg
    return ratios


def first_trigger(ratios: list[float], start: int, threshold: float) -> int | None:
    for i in range(max(0, start), len(ratios)):
        if ratios[i] >= threshold:
            return i
    return None


def solve(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return fail("bad_schema", "input must be a JSON object")
    sampling_hz = data.get("sampling_hz")
    if not is_number(sampling_hz) or sampling_hz <= 0:
        return fail("bad_sampling_rate", "sampling_hz must be positive")
    config = data.get("config")
    if not isinstance(config, dict):
        return fail("bad_config", "config must be an object")
    required = ["sta_seconds", "lta_seconds", "trigger_on", "trigger_off", "s_min_after_p_seconds"]
    if any(not is_number(config.get(key)) for key in required):
        return fail("bad_config", "config values must be finite numbers")
    sta_samples = max(1, int(round(config["sta_seconds"] * sampling_hz)))
    lta_samples = int(round(config["lta_seconds"] * sampling_hz))
    s_delay = max(0, int(round(config["s_min_after_p_seconds"] * sampling_hz)))
    if config["sta_seconds"] <= 0 or config["lta_seconds"] <= 0 or config["trigger_on"] <= 0 or config["trigger_off"] < 0 or config["s_min_after_p_seconds"] < 0:
        return fail("bad_config", "config values out of range")
    if lta_samples <= sta_samples:
        return fail("bad_config", "lta window must exceed sta window")

    stations = data.get("stations")
    if not isinstance(stations, list):
        return fail("bad_schema", "stations must be a list")
    seen: set[str] = set()
    picks: list[dict[str, Any]] = []
    metrics: list[dict[str, Any]] = []
    for station in stations:
        if not isinstance(station, dict) or not isinstance(station.get("id"), str):
            return fail("bad_schema", "station id is required")
        sid = station["id"]
        if sid in seen:
            return fail("duplicate_station", f"duplicate station {sid}")
        seen.add(sid)
        start_time = station.get("start_time", 0.0)
        if not is_number(start_time):
            return fail("bad_schema", f"bad start_time for {sid}")
        channels = station.get("channels")
        if not isinstance(channels, dict):
            return fail("bad_channels", f"channels missing for {sid}")
        z = parse_samples(channels.get("Z"))
        n = parse_samples(channels.get("N"))
        e = parse_samples(channels.get("E"))
        if z is None or n is None or e is None or len(z) != len(n) or len(z) != len(e):
            return fail("bad_channels", f"Z, N, and E must be equal-length numeric arrays for {sid}")

        vertical = [abs(value) for value in z]
        horizontal = [math.hypot(n[i], e[i]) for i in range(len(z))]
        vertical_ratios = ratio_series(vertical, sta_samples, lta_samples)
        horizontal_ratios = ratio_series(horizontal, sta_samples, lta_samples)
        p_sample = first_trigger(vertical_ratios, lta_samples - 1, float(config["trigger_on"]))
        s_sample = None
        if p_sample is not None:
            s_sample = first_trigger(horizontal_ratios, p_sample + s_delay, float(config["trigger_on"]))

        station_picks: list[dict[str, Any]] = []
        if p_sample is not None:
            if z[p_sample] > 0:
                polarity = "up"
            elif z[p_sample] < 0:
                polarity = "down"
            else:
                polarity = "undetermined"
            station_picks.append(
                {
                    "station": sid,
                    "phase": "P",
                    "sample": p_sample,
                    "time": round6(float(start_time) + p_sample / float(sampling_hz)),
                    "snr": round6(vertical_ratios[p_sample]),
                    "polarity": polarity,
                }
            )
        if s_sample is not None:
            station_picks.append(
                {
                    "station": sid,
                    "phase": "S",
                    "sample": s_sample,
                    "time": round6(float(start_time) + s_sample / float(sampling_hz)),
                    "snr": round6(horizontal_ratios[s_sample]),
                    "polarity": "undetermined",
                }
            )
        picks.extend(station_picks)
        metrics.append(
            {
                "station": sid,
                "p_found": p_sample is not None,
                "s_found": s_sample is not None,
                "max_vertical_ratio": round6(max(vertical_ratios) if vertical_ratios else 0.0),
                "max_horizontal_ratio": round6(max(horizontal_ratios) if horizontal_ratios else 0.0),
            }
        )
    return {"ok": True, "errors": [], "picks": picks, "station_metrics": metrics}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) != 3:
        print("usage: python -m phasepicker.pick INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[1], "r", encoding="utf-8") as handle:
            data = json.load(handle)
        result = solve(data)
    except Exception as exc:
        result = fail("bad_schema", str(exc))
    with open(args[2], "w", encoding="utf-8") as handle:
        json.dump(result, handle, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PY
