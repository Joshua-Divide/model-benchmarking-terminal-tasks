# harbor-task ble-advertisement-field-normalizer
#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/blenorm/normalize.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing blenorm/normalize.py" >&2
  exit 1
fi

cd "$task_root"
cat > blenorm/normalize.py <<'PYCODE'
from __future__ import annotations

import json
import sys

def _read_varint(data, pos):
    shift = 0
    value = 0
    start = pos
    while pos < len(data):
        b = data[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        if not (b & 0x80):
            return value, pos
        shift += 7
        if shift > 63:
            break
    raise ValueError(f"truncated varint at {start}")


def _zigzag(value):
    return (value >> 1) ^ -(value & 1)


def solve_payload(payload: dict) -> dict:
    schema = {int(k): v for k, v in (payload.get("schema", {}) or {}).items()}
    data = bytes.fromhex(str(payload.get("wire_hex", "")).replace(" ", ""))
    pos = 0
    fields = {}
    unknown = []
    errors = []
    while pos < len(data):
        start = pos
        try:
            tag, pos = _read_varint(data, pos)
            field_no, wire_type = tag >> 3, tag & 7
            raw_value = None
            if wire_type == 0:
                raw_value, pos = _read_varint(data, pos)
                raw = data[start:pos].hex()
            elif wire_type == 1:
                if pos + 8 > len(data):
                    raise ValueError(f"truncated fixed64 at {start}")
                raw_value = int.from_bytes(data[pos:pos + 8], "little")
                pos += 8
                raw = data[start:pos].hex()
            elif wire_type == 2:
                size, pos = _read_varint(data, pos)
                if pos + size > len(data):
                    raise ValueError(f"truncated length at {start}")
                raw_value = data[pos:pos + size]
                pos += size
                raw = data[start:pos].hex()
            elif wire_type == 5:
                if pos + 4 > len(data):
                    raise ValueError(f"truncated fixed32 at {start}")
                raw_value = int.from_bytes(data[pos:pos + 4], "little")
                pos += 4
                raw = data[start:pos].hex()
            else:
                errors.append({"code": "unknown_wire_type", "path": f"byte[{start}]", "detail": str(wire_type)})
                break
        except ValueError as exc:
            errors.append({"code": "truncated_field", "path": f"byte[{start}]", "detail": str(exc)})
            break

        spec = schema.get(field_no)
        if spec is None:
            unknown.append({"field": field_no, "wire_type": wire_type, "raw_hex": raw})
            continue
        typ = spec.get("type", "uint")
        try:
            if typ == "uint":
                value = int(raw_value)
            elif typ == "sint":
                value = _zigzag(int(raw_value))
            elif typ == "bool":
                value = bool(raw_value)
            elif typ == "fixed32" or typ == "fixed64":
                value = int(raw_value)
            elif typ == "bytes":
                value = raw_value.hex()
            elif typ == "string":
                value = raw_value.decode("utf-8")
            elif typ == "packed_uint":
                inner = []
                p = 0
                blob = bytes(raw_value)
                while p < len(blob):
                    v, p = _read_varint(blob, p)
                    inner.append(v)
                value = inner
            else:
                errors.append({"code": "bad_schema_type", "path": f"schema.{field_no}", "detail": str(typ)})
                continue
        except Exception as exc:
            errors.append({"code": "decode_error", "path": f"field[{field_no}]", "detail": str(exc)})
            continue
        mode = spec.get("repeated", "last")
        name = str(spec.get("name", field_no))
        if mode == "append":
            fields.setdefault(field_no, {"field": field_no, "name": name, "value": []})["value"].append(value)
        elif mode == "packed":
            fields.setdefault(field_no, {"field": field_no, "name": name, "value": []})["value"].extend(value if isinstance(value, list) else [value])
        else:
            fields[field_no] = {"field": field_no, "name": name, "value": value}

    items = [fields[k] for k in sorted(fields)] + [{"field": u["field"], "name": "<unknown>", "value": u["raw_hex"]} for u in sorted(unknown, key=lambda u: u["field"])]
    summary = {"known_fields": len(fields), "unknown_fields": len(unknown), "error_count": len(errors), "bytes_consumed": pos}
    return {"valid": not errors, "summary": summary, "items": items, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m blenorm.normalize INPUT.json OUTPUT.json", file=sys.stderr)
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
