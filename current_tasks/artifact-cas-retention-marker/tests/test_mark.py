# harbor-task artifact-cas-retention-marker
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("TASK_ROOT", Path(__file__).resolve().parents[1]))
MODULE = "casretain.mark"
CASES = [{'name': 'single_valid_proof_verifies', 'payload': {'leaves': [{'index': 1, 'data': 'artifact_cas_retention_marker-one'}], 'proofs': [{'target': 1, 'siblings': [{'side': 'right', 'hash': '759cc6de170a115bc385c68f9b8a50be69f00e5eed979d68cd3614112f0ec55d'}, {'side': 'left', 'hash': 'b912f26097e7d55309c6c43280d7b5cbcf580dd83956131e892ec64ae1b9c220'}], 'root': '27dd4495bf8a61ea1e297e7b62c89d9803ac58e89a8713d6bdc6086b673f095d'}], 'range': [1, 1]}}, {'name': 'proofs_are_sorted_by_target', 'payload': {'leaves': [{'index': 3, 'data': 'artifact_cas_retention_marker-three'}, {'index': 1, 'data': 'artifact_cas_retention_marker-one'}], 'proofs': [{'target': 3, 'siblings': [{'side': 'left', 'hash': 'f7123be851c1fe3e01524f8a29b2a6efb09136fff0d0deffb1ad5a2b34e23826'}], 'root': '3467dbeae621536f2a8fc7b7d1d47afc17466caf39e9de46c0f4b9567f93cf0a'}, {'target': 1, 'siblings': [{'side': 'right', 'hash': '759cc6de170a115bc385c68f9b8a50be69f00e5eed979d68cd3614112f0ec55d'}, {'side': 'left', 'hash': 'b912f26097e7d55309c6c43280d7b5cbcf580dd83956131e892ec64ae1b9c220'}], 'root': '27dd4495bf8a61ea1e297e7b62c89d9803ac58e89a8713d6bdc6086b673f095d'}], 'range': [1, 3]}}, {'name': 'missing_leaf_fails_proof', 'payload': {'leaves': [{'index': 1, 'data': 'artifact_cas_retention_marker-one'}], 'proofs': [{'target': 9, 'siblings': [], 'root': 'x'}], 'range': [1, 1]}}, {'name': 'root_mismatch_is_reported', 'payload': {'leaves': [{'index': 1, 'data': 'artifact_cas_retention_marker-one'}], 'proofs': [{'target': 1, 'siblings': [{'side': 'right', 'hash': '759cc6de170a115bc385c68f9b8a50be69f00e5eed979d68cd3614112f0ec55d'}, {'side': 'left', 'hash': 'b912f26097e7d55309c6c43280d7b5cbcf580dd83956131e892ec64ae1b9c220'}], 'root': '0000000000000000000000000000000000000000000000000000000000000000'}], 'range': [1, 1]}}, {'name': 'bad_sibling_side_is_reported', 'payload': {'leaves': [{'index': 2, 'data': 'artifact_cas_retention_marker-two'}], 'proofs': [{'target': 2, 'siblings': [{'side': 'above', 'hash': 'bc4506fa6a51aca036ad93ffc1c3d6feb634ce786b501b306b23036d7b638f79'}], 'root': 'cc213da013f7ffe3b3843783c960ab3c6092cfbd559b133f4331c64a6e0c5255'}], 'range': [2, 2]}}, {'name': 'range_gap_detects_missing_middle_leaf', 'payload': {'leaves': [{'index': 1, 'data': 'a'}, {'index': 3, 'data': 'c'}], 'proofs': [], 'range': [1, 3]}}, {'name': 'empty_proof_allows_root_equal_leaf_hash', 'payload': {'leaves': [{'index': 5, 'data': 'artifact_cas_retention_marker-solo'}], 'proofs': [{'target': 5, 'siblings': [], 'root': '826efba5dc18033296aa8bb18a2d8949270b662b656e2d7f1ca9950fb263b643'}], 'range': [5, 5]}}, {'name': 'multiple_verified_counts_are_accumulated', 'payload': {'leaves': [{'index': 1, 'data': 'artifact_cas_retention_marker-one'}, {'index': 3, 'data': 'artifact_cas_retention_marker-three'}], 'proofs': [{'target': 1, 'siblings': [{'side': 'right', 'hash': '759cc6de170a115bc385c68f9b8a50be69f00e5eed979d68cd3614112f0ec55d'}, {'side': 'left', 'hash': 'b912f26097e7d55309c6c43280d7b5cbcf580dd83956131e892ec64ae1b9c220'}], 'root': '27dd4495bf8a61ea1e297e7b62c89d9803ac58e89a8713d6bdc6086b673f095d'}, {'target': 3, 'siblings': [{'side': 'left', 'hash': 'f7123be851c1fe3e01524f8a29b2a6efb09136fff0d0deffb1ad5a2b34e23826'}], 'root': '3467dbeae621536f2a8fc7b7d1d47afc17466caf39e9de46c0f4b9567f93cf0a'}], 'range': [1, 3]}}, {'name': 'failed_and_gap_counts_coexist', 'payload': {'leaves': [{'index': 1, 'data': 'artifact_cas_retention_marker-one'}], 'proofs': [{'target': 1, 'siblings': [{'side': 'right', 'hash': '759cc6de170a115bc385c68f9b8a50be69f00e5eed979d68cd3614112f0ec55d'}, {'side': 'left', 'hash': 'b912f26097e7d55309c6c43280d7b5cbcf580dd83956131e892ec64ae1b9c220'}], 'root': '0000000000000000000000000000000000000000000000000000000000000000'}], 'range': [1, 2]}}]
CASE_MAP = {case["name"]: case["payload"] for case in CASES}
SUMMARY_KEYS = ['failed_count', 'gap_count', 'leaf_count', 'verified_count']


import hashlib


def _h_leaf(index, data):
    return hashlib.sha256(f"L:{index}:".encode() + str(data).encode()).hexdigest()


def _h_node(left, right):
    return hashlib.sha256(("N:" + left + ":" + right).encode()).hexdigest()


def solve_payload(payload: dict) -> dict:
    leaves = {int(leaf["index"]): str(leaf.get("data", "")) for leaf in payload.get("leaves", [])}
    proofs = payload.get("proofs", [])
    wanted = payload.get("range", [0, -1])
    errors = []
    items = []
    verified = 0

    for pos, proof in enumerate(proofs):
        target = int(proof.get("target", -1))
        path = f"proofs[{pos}]"
        if target not in leaves:
            errors.append({"code": "missing_leaf", "path": path, "detail": str(target)})
            items.append({"target": target, "verified": False, "root": str(proof.get("root", ""))})
            continue
        cur = _h_leaf(target, leaves[target])
        bad = False
        for spos, sib in enumerate(proof.get("siblings", [])):
            side = sib.get("side")
            digest = str(sib.get("hash", ""))
            if side == "left":
                cur = _h_node(digest, cur)
            elif side == "right":
                cur = _h_node(cur, digest)
            else:
                errors.append({"code": "bad_sibling_side", "path": f"{path}.siblings[{spos}]", "detail": str(side)})
                bad = True
                break
        ok = (not bad) and cur == str(proof.get("root", ""))
        if ok:
            verified += 1
        else:
            errors.append({"code": "root_mismatch", "path": path, "detail": str(target)})
        items.append({"target": target, "verified": ok, "root": str(proof.get("root", ""))})

    start, end = int(wanted[0]), int(wanted[1])
    gaps = [idx for idx in range(start, end + 1) if idx not in leaves]
    for idx in gaps:
        errors.append({"code": "range_gap", "path": "range", "detail": str(idx)})
    summary = {"verified_count": verified, "failed_count": len(proofs) - verified, "gap_count": len(gaps), "leaf_count": len(leaves)}
    return {"valid": not errors, "summary": summary, "items": sorted(items, key=lambda i: i["target"]), "errors": errors}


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

def test_single_valid_proof_verifies(tmp_path: Path) -> None:
    _check_case(tmp_path, 'single_valid_proof_verifies')

def test_proofs_are_sorted_by_target(tmp_path: Path) -> None:
    _check_case(tmp_path, 'proofs_are_sorted_by_target')

def test_missing_leaf_fails_proof(tmp_path: Path) -> None:
    _check_case(tmp_path, 'missing_leaf_fails_proof')

def test_root_mismatch_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'root_mismatch_is_reported')

def test_bad_sibling_side_is_reported(tmp_path: Path) -> None:
    _check_case(tmp_path, 'bad_sibling_side_is_reported')

def test_range_gap_detects_missing_middle_leaf(tmp_path: Path) -> None:
    _check_case(tmp_path, 'range_gap_detects_missing_middle_leaf')

def test_empty_proof_allows_root_equal_leaf_hash(tmp_path: Path) -> None:
    _check_case(tmp_path, 'empty_proof_allows_root_equal_leaf_hash')

def test_multiple_verified_counts_are_accumulated(tmp_path: Path) -> None:
    _check_case(tmp_path, 'multiple_verified_counts_are_accumulated')

def test_failed_and_gap_counts_coexist(tmp_path: Path) -> None:
    _check_case(tmp_path, 'failed_and_gap_counts_coexist')

