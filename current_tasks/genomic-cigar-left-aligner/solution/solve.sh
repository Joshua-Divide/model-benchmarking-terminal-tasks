#!/usr/bin/env bash
# harbor-task genomic-cigar-left-aligner
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/cigalign/leftalign.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing cigalign/leftalign.py" >&2
  exit 1
fi

cd "$task_root"
cat > cigalign/leftalign.py <<'PYCODE'
from __future__ import annotations

import json
import re
import sys
from typing import Any

CIGAR_RE = re.compile(r"(\d+)([MID])")


class RecordError(Exception):
    def __init__(self, kind: str, detail: str):
        super().__init__(detail)
        self.kind = kind
        self.detail = detail


def parse_cigar(cigar: str) -> list[tuple[int, str]]:
    if not isinstance(cigar, str) or not cigar:
        raise RecordError("invalid_cigar", "empty cigar")
    pos = 0
    ops: list[tuple[int, str]] = []
    for match in CIGAR_RE.finditer(cigar):
        if match.start() != pos:
            raise RecordError("invalid_cigar", "unsupported or malformed operation")
        length = int(match.group(1))
        op = match.group(2)
        if length <= 0:
            raise RecordError("invalid_cigar", "zero length operation")
        if ops and ops[-1][1] == op:
            ops[-1] = (ops[-1][0] + length, op)
        else:
            ops.append((length, op))
        pos = match.end()
    if pos != len(cigar):
        raise RecordError("invalid_cigar", "trailing malformed cigar text")
    return ops


def derive(reference: str, record: dict[str, Any]) -> dict[str, Any]:
    rid = str(record.get("id", ""))
    if not isinstance(record.get("pos"), int) or not isinstance(record.get("read"), str):
        raise RecordError("invalid_record", "record requires integer pos and string read")
    ref_i = record["pos"]
    read_i = 0
    if ref_i < 0 or ref_i > len(reference):
        raise RecordError("out_of_bounds", "start outside reference")
    indels: list[tuple[str, int, str]] = []
    for length, op in parse_cigar(record.get("cigar", "")):
        if op == "M":
            if ref_i + length > len(reference) or read_i + length > len(record["read"]):
                raise RecordError("out_of_bounds", "match extends beyond sequence")
            if reference[ref_i:ref_i + length] != record["read"][read_i:read_i + length]:
                raise RecordError("reference_mismatch", "M operation bases do not match")
            ref_i += length
            read_i += length
        elif op == "I":
            if read_i + length > len(record["read"]):
                raise RecordError("out_of_bounds", "insertion extends beyond read")
            indels.append(("I", ref_i, record["read"][read_i:read_i + length]))
            read_i += length
        elif op == "D":
            if ref_i + length > len(reference):
                raise RecordError("out_of_bounds", "deletion extends beyond reference")
            indels.append(("D", ref_i, reference[ref_i:ref_i + length]))
            ref_i += length
    if read_i != len(record["read"]):
        raise RecordError("invalid_record", "read has unused bases")
    if not indels:
        raise RecordError("no_indel", "alignment contains no insertion or deletion")
    if len(indels) > 1:
        raise RecordError("multiple_indels", "alignment contains multiple indels")
    op, pos, seq = indels[0]
    if op == "I":
        while pos > 0 and seq and reference[pos - 1] == seq[-1]:
            seq = seq[-1] + seq[:-1]
            pos -= 1
        return {"id": rid, "pos": pos, "op": "I", "ref": "", "alt": seq, "cigar": f"{len(seq)}I"}
    while pos > 0 and seq and reference[pos - 1] == seq[-1]:
        seq = reference[pos - 1] + seq[:-1]
        pos -= 1
    return {"id": rid, "pos": pos, "op": "D", "ref": seq, "alt": "", "cigar": f"{len(seq)}D"}


def normalize(payload: dict[str, Any]) -> dict[str, Any]:
    reference = payload.get("reference", "")
    records = payload.get("records") or []
    out_records = []
    errors = []
    if not isinstance(reference, str):
        reference = ""
    for index, record in enumerate(records):
        rid = str(record.get("id", index)) if isinstance(record, dict) else str(index)
        try:
            if not isinstance(record, dict):
                raise RecordError("invalid_record", "record is not an object")
            out_records.append(derive(reference, record))
        except RecordError as exc:
            errors.append({"id": rid, "kind": exc.kind, "detail": exc.detail})
    return {"records": out_records, "errors": errors, "valid": not errors}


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
        json.dump(normalize(payload), handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
