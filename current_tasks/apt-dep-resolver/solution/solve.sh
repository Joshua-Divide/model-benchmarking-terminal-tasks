#!/usr/bin/env bash
# harbor-task apt-dep-resolver
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/aptdep/resolve.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing aptdep/resolve.py" >&2
  exit 1
fi

cd "$task_root"
cat > aptdep/resolve.py <<'PYCODE'
from __future__ import annotations

import json
import re
import sys
from typing import Any


def parse_version(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in v.split(".") if p)


def cmp_version(a: str, b: str) -> int:
    pa = parse_version(a)
    pb = parse_version(b)
    length = max(len(pa), len(pb))
    pa = pa + (0,) * (length - len(pa))
    pb = pb + (0,) * (length - len(pb))
    if pa < pb:
        return -1
    if pa > pb:
        return 1
    return 0


CONSTRAINT_RE = re.compile(r"^([A-Za-z0-9_\-]+)(?:\s*\((>=|<=|=|>|<|!=)\s*([^)]+)\))?$")


def parse_constraint(s: str) -> tuple[str, str | None, str | None]:
    m = CONSTRAINT_RE.match(s.strip())
    if not m:
        return s.strip(), None, None
    return m.group(1), m.group(2), m.group(3)


def satisfies(constraint: str, version: str | None) -> bool:
    _, op, want = parse_constraint(constraint)
    if op is None:
        return True
    if version is None:
        return False  # virtual provider can't satisfy versioned constraint
    c = cmp_version(version, want)
    if op == ">=":
        return c >= 0
    if op == "<=":
        return c <= 0
    if op == "=":
        return c == 0
    if op == ">":
        return c > 0
    if op == "<":
        return c < 0
    if op == "!=":
        return c != 0
    return False


def resolve_plan(payload: dict[str, Any]) -> dict[str, Any]:
    packages = payload.get("packages", []) or []
    installed = payload.get("installed", []) or []
    request = payload.get("request", []) or []

    # Index by name
    by_name: dict[str, list[dict[str, Any]]] = {}
    for p in packages:
        by_name.setdefault(p["name"], []).append(p)
    # Sort versions descending
    for n in by_name:
        by_name[n].sort(key=lambda p: parse_version(p["version"]), reverse=True)

    installed_map: dict[str, dict[str, Any]] = {p["name"]: p for p in installed}

    errors: list[dict[str, Any]] = []

    install_targets: list[str] = []
    for req in request:
        if req.get("op") != "install":
            errors.append({"kind": "unknown_op", "detail": req.get("op", "")})
            continue
        if req["name"] not in by_name and req["name"] not in installed_map:
            errors.append({"kind": "package_not_found", "detail": req["name"]})
            continue
        install_targets.append(req["name"])

    if errors and any(e["kind"] == "package_not_found" for e in errors):
        return {"plan": [], "errors": errors, "valid": False}

    # Tentative selections: name -> package dict
    selected: dict[str, dict[str, Any]] = {}

    def provider_satisfies(constraint: str, pkg_or_installed: dict[str, Any]) -> bool:
        name, op, want = parse_constraint(constraint)
        # Direct name match
        if pkg_or_installed["name"] == name:
            return satisfies(constraint, pkg_or_installed["version"])
        # Virtual provides
        for prov in pkg_or_installed.get("provides", []) or []:
            if prov == name:
                return op is None  # virtual provider only matches bare names
        return False

    def find_satisfier_in_selected_or_installed(constraint: str) -> dict[str, Any] | None:
        for cand in list(selected.values()) + list(installed_map.values()):
            if provider_satisfies(constraint, cand):
                return cand
        return None

    def conflicts_with_selected(candidate: dict[str, Any]) -> str | None:
        # candidate's conflicts: any selected matches?
        for con in candidate.get("conflicts", []) or []:
            hit = find_satisfier_in_selected_or_installed(con)
            if hit:
                return f"{candidate['name']} conflicts {con}"
        # Selected's conflicts: any matches candidate?
        for sel in selected.values():
            for con in sel.get("conflicts", []) or []:
                if provider_satisfies(con, candidate):
                    return f"{sel['name']} conflicts {con}"
        # Breaks
        for sel in selected.values():
            for br in sel.get("breaks", []) or []:
                if provider_satisfies(br, candidate):
                    return f"{sel['name']} breaks {br}"
        for br in candidate.get("breaks", []) or []:
            hit = find_satisfier_in_selected_or_installed(br)
            if hit:
                return f"{candidate['name']} breaks {br}"
        return None

    def try_resolve(constraint: str, requester: str) -> bool:
        # If already satisfied by selected or installed → done.
        if find_satisfier_in_selected_or_installed(constraint):
            return True
        name, _, _ = parse_constraint(constraint)
        # Try each candidate version of `name` newest-first.
        candidates = by_name.get(name, [])
        # Also: any package with provides==name that satisfies the constraint
        for n2, plist in by_name.items():
            if n2 == name:
                continue
            for p in plist:
                if provider_satisfies(constraint, p) and p not in candidates:
                    candidates = candidates + [p]
        for cand in candidates:
            if not provider_satisfies(constraint, cand):
                continue
            if cand["name"] in selected:
                # Already trying a different version; skip
                if selected[cand["name"]]["version"] != cand["version"]:
                    continue
            conf = conflicts_with_selected(cand)
            if conf:
                continue
            # Tentatively select
            prev = selected.get(cand["name"])
            selected[cand["name"]] = cand
            ok = True
            for dep in cand.get("depends", []) or []:
                if not try_resolve(dep, cand["name"]):
                    ok = False
                    break
            if ok:
                return True
            # Backtrack
            if prev is None:
                del selected[cand["name"]]
            else:
                selected[cand["name"]] = prev
        errors.append({"kind": "unsatisfiable_dependency", "detail": f"{constraint} for {requester}(install)"})
        return False

    for target in install_targets:
        if target in installed_map:
            continue
        if not try_resolve(target, target):
            return {"plan": [], "errors": errors, "valid": False}

    # Topological order
    new_pkgs = {n: p for n, p in selected.items() if n not in installed_map}
    visited: set[str] = set()
    order: list[str] = []

    def visit(n: str) -> None:
        if n in visited or n not in new_pkgs:
            return
        visited.add(n)
        for dep in new_pkgs[n].get("depends", []) or []:
            dn, _, _ = parse_constraint(dep)
            if dn in new_pkgs:
                visit(dn)
            else:
                # check provides
                for n2, p2 in new_pkgs.items():
                    if dn in (p2.get("provides", []) or []):
                        visit(n2)
        order.append(n)

    for n in sorted(new_pkgs):
        visit(n)

    plan = [{"name": n, "version": new_pkgs[n]["version"]} for n in order]
    return {"plan": plan, "errors": errors, "valid": not errors}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python -m aptdep.resolve INPUT.json OUTPUT.json", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as h:
            payload = json.load(h)
        out = resolve_plan(payload)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"resolve error: {exc}", file=sys.stderr)
        return 2
    with open(args[1], "w", encoding="utf-8") as h:
        json.dump(out, h, indent=2, sort_keys=True)
        h.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
