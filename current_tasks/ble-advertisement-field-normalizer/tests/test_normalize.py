# harbor-task ble-advertisement-field-normalizer
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))
MODULE = "blenorm.normalize"
CASES = [{'name': 'uint_and_string_fields_decode', 'payload': {'schema': {'1': {'name': 'count', 'type': 'uint', 'repeated': 'last'}, '2': {'name': 'label', 'type': 'string', 'repeated': 'last'}, '3': {'name': 'delta', 'type': 'sint', 'repeated': 'append'}, '4': {'name': 'flags', 'type': 'packed_uint', 'repeated': 'packed'}, '5': {'name': 'checksum', 'type': 'fixed32', 'repeated': 'last'}, '6': {'name': 'wide', 'type': 'fixed64', 'repeated': 'last'}, '7': {'name': 'blob', 'type': 'bytes', 'repeated': 'last'}}, 'wire_hex': '081a1222626c655f6164766572746973656d656e745f6669656c645f6e6f726d616c697a6572'}}, {'name': 'zigzag_signed_values_append', 'payload': {'schema': {'1': {'name': 'count', 'type': 'uint', 'repeated': 'last'}, '2': {'name': 'label', 'type': 'string', 'repeated': 'last'}, '3': {'name': 'delta', 'type': 'sint', 'repeated': 'append'}, '4': {'name': 'flags', 'type': 'packed_uint', 'repeated': 'packed'}, '5': {'name': 'checksum', 'type': 'fixed32', 'repeated': 'last'}, '6': {'name': 'wide', 'type': 'fixed64', 'repeated': 'last'}, '7': {'name': 'blob', 'type': 'bytes', 'repeated': 'last'}}, 'wire_hex': '18011806'}}, {'name': 'packed_uint_extends_list', 'payload': {'schema': {'1': {'name': 'count', 'type': 'uint', 'repeated': 'last'}, '2': {'name': 'label', 'type': 'string', 'repeated': 'last'}, '3': {'name': 'delta', 'type': 'sint', 'repeated': 'append'}, '4': {'name': 'flags', 'type': 'packed_uint', 'repeated': 'packed'}, '5': {'name': 'checksum', 'type': 'fixed32', 'repeated': 'last'}, '6': {'name': 'wide', 'type': 'fixed64', 'repeated': 'last'}, '7': {'name': 'blob', 'type': 'bytes', 'repeated': 'last'}}, 'wire_hex': '2204017f8001'}}, {'name': 'fixed32_and_fixed64_decode_little_endian', 'payload': {'schema': {'1': {'name': 'count', 'type': 'uint', 'repeated': 'last'}, '2': {'name': 'label', 'type': 'string', 'repeated': 'last'}, '3': {'name': 'delta', 'type': 'sint', 'repeated': 'append'}, '4': {'name': 'flags', 'type': 'packed_uint', 'repeated': 'packed'}, '5': {'name': 'checksum', 'type': 'fixed32', 'repeated': 'last'}, '6': {'name': 'wide', 'type': 'fixed64', 'repeated': 'last'}, '7': {'name': 'blob', 'type': 'bytes', 'repeated': 'last'}}, 'wire_hex': '2dddccbbaa310807060504030201'}}, {'name': 'bytes_are_preserved_as_hex', 'payload': {'schema': {'1': {'name': 'count', 'type': 'uint', 'repeated': 'last'}, '2': {'name': 'label', 'type': 'string', 'repeated': 'last'}, '3': {'name': 'delta', 'type': 'sint', 'repeated': 'append'}, '4': {'name': 'flags', 'type': 'packed_uint', 'repeated': 'packed'}, '5': {'name': 'checksum', 'type': 'fixed32', 'repeated': 'last'}, '6': {'name': 'wide', 'type': 'fixed64', 'repeated': 'last'}, '7': {'name': 'blob', 'type': 'bytes', 'repeated': 'last'}}, 'wire_hex': '3a031000ff'}}, {'name': 'unknown_field_is_preserved', 'payload': {'schema': {'1': {'name': 'count', 'type': 'uint', 'repeated': 'last'}, '2': {'name': 'label', 'type': 'string', 'repeated': 'last'}, '3': {'name': 'delta', 'type': 'sint', 'repeated': 'append'}, '4': {'name': 'flags', 'type': 'packed_uint', 'repeated': 'packed'}, '5': {'name': 'checksum', 'type': 'fixed32', 'repeated': 'last'}, '6': {'name': 'wide', 'type': 'fixed64', 'repeated': 'last'}, '7': {'name': 'blob', 'type': 'bytes', 'repeated': 'last'}}, 'wire_hex': '48c102'}}, {'name': 'last_mode_keeps_last_value', 'payload': {'schema': {'1': {'name': 'count', 'type': 'uint', 'repeated': 'last'}, '2': {'name': 'label', 'type': 'string', 'repeated': 'last'}, '3': {'name': 'delta', 'type': 'sint', 'repeated': 'append'}, '4': {'name': 'flags', 'type': 'packed_uint', 'repeated': 'packed'}, '5': {'name': 'checksum', 'type': 'fixed32', 'repeated': 'last'}, '6': {'name': 'wide', 'type': 'fixed64', 'repeated': 'last'}, '7': {'name': 'blob', 'type': 'bytes', 'repeated': 'last'}}, 'wire_hex': '08010802'}}, {'name': 'truncated_length_is_an_error', 'payload': {'schema': {'1': {'name': 'count', 'type': 'uint', 'repeated': 'last'}, '2': {'name': 'label', 'type': 'string', 'repeated': 'last'}, '3': {'name': 'delta', 'type': 'sint', 'repeated': 'append'}, '4': {'name': 'flags', 'type': 'packed_uint', 'repeated': 'packed'}, '5': {'name': 'checksum', 'type': 'fixed32', 'repeated': 'last'}, '6': {'name': 'wide', 'type': 'fixed64', 'repeated': 'last'}, '7': {'name': 'blob', 'type': 'bytes', 'repeated': 'last'}}, 'wire_hex': '12056162'}}, {'name': 'unsupported_wire_type_is_an_error', 'payload': {'schema': {'1': {'name': 'count', 'type': 'uint', 'repeated': 'last'}, '2': {'name': 'label', 'type': 'string', 'repeated': 'last'}, '3': {'name': 'delta', 'type': 'sint', 'repeated': 'append'}, '4': {'name': 'flags', 'type': 'packed_uint', 'repeated': 'packed'}, '5': {'name': 'checksum', 'type': 'fixed32', 'repeated': 'last'}, '6': {'name': 'wide', 'type': 'fixed64', 'repeated': 'last'}, '7': {'name': 'blob', 'type': 'bytes', 'repeated': 'last'}}, 'wire_hex': '0b'}}]
CASE_MAP = {case["name"]: case["payload"] for case in CASES}
SUMMARY_KEYS = ['bytes_consumed', 'error_count', 'known_fields', 'unknown_fields']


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

def test_uint_and_string_fields_decode(tmp_path: Path) -> None:
    _check_case(tmp_path, 'uint_and_string_fields_decode')

def test_zigzag_signed_values_append(tmp_path: Path) -> None:
    _check_case(tmp_path, 'zigzag_signed_values_append')

def test_packed_uint_extends_list(tmp_path: Path) -> None:
    _check_case(tmp_path, 'packed_uint_extends_list')

def test_fixed32_and_fixed64_decode_little_endian(tmp_path: Path) -> None:
    _check_case(tmp_path, 'fixed32_and_fixed64_decode_little_endian')

def test_bytes_are_preserved_as_hex(tmp_path: Path) -> None:
    _check_case(tmp_path, 'bytes_are_preserved_as_hex')

def test_unknown_field_is_preserved(tmp_path: Path) -> None:
    _check_case(tmp_path, 'unknown_field_is_preserved')

def test_last_mode_keeps_last_value(tmp_path: Path) -> None:
    _check_case(tmp_path, 'last_mode_keeps_last_value')

def test_truncated_length_is_an_error(tmp_path: Path) -> None:
    _check_case(tmp_path, 'truncated_length_is_an_error')

def test_unsupported_wire_type_is_an_error(tmp_path: Path) -> None:
    _check_case(tmp_path, 'unsupported_wire_type_is_an_error')

