#!/usr/bin/env bash
# harbor-task epub-spine-anchor-rewriter
set -euo pipefail
script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/epubanchor/rewrite.py" ]; then task_root="$(cd "$candidate" && pwd)"; break; fi
done
if [ -z "$task_root" ]; then echo "could not locate task root containing epubanchor/rewrite.py" >&2; exit 1; fi
cd "$task_root"
cat > epubanchor/rewrite.py <<'PYCODE'
from __future__ import annotations

import json
import posixpath
import sys
from typing import Any
from urllib.parse import quote, unquote, urlsplit


STATUSES = ("rewritten", "spine", "missing_anchor", "missing_document", "unspined_document")


def norm_href(path: str) -> str:
    parts = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        parts.append(part)
    return "/".join(parts)


def resolve(base_doc: str, href: str) -> tuple[str, str, str | None]:
    split = urlsplit(href)
    raw_path = split.path
    if raw_path == "":
        doc = base_doc
    elif raw_path.startswith("/"):
        doc = norm_href(raw_path.lstrip("/"))
    else:
        doc = norm_href(posixpath.join(posixpath.dirname(base_doc), raw_path))
    query = split.query
    fragment = unquote(split.fragment) if split.fragment != "" else None
    return doc, query, fragment


def join_href(doc: str, query: str, fragment: str | None) -> str:
    out = doc
    if query:
        out += "?" + query
    if fragment is not None:
        out += "#" + fragment
    return out


def rewrite(payload: dict[str, Any]) -> dict[str, Any]:
    docs: dict[str, dict[str, str]] = {}
    for doc in payload.get("documents", []):
        href = doc["href"]
        anchors = doc.get("anchors", {})
        if href in docs or not isinstance(anchors, dict):
            raise ValueError("duplicate or bad document")
        docs[href] = {str(k): str(v) for k, v in anchors.items()}
    spine_list = list(payload.get("spine", []))
    if len(set(spine_list)) != len(spine_list):
        raise ValueError("duplicate spine href")
    spine = {href: idx for idx, href in enumerate(spine_list)}
    counts = {key: 0 for key in STATUSES}
    output = []
    for link in payload.get("links", []):
        lid = link["id"]; source = link["from"]; href = link["href"]
        if source not in docs:
            raise ValueError("unknown source document")
        target_doc, query, fragment = resolve(source, href)
        if target_doc not in docs:
            status = "missing_document"
            target_index = None
            out_fragment = fragment
        elif target_doc not in spine:
            status = "unspined_document"
            target_index = None
            out_fragment = fragment
        elif fragment is None:
            status = "spine"
            target_index = spine[target_doc]
            out_fragment = None
        elif fragment not in docs[target_doc]:
            status = "missing_anchor"
            target_index = spine[target_doc]
            out_fragment = fragment
        else:
            status = "rewritten"
            target_index = spine[target_doc]
            out_fragment = docs[target_doc][fragment]
        counts[status] += 1
        output.append({
            "id": lid,
            "from": source,
            "original": href,
            "target_href": join_href(target_doc, query, out_fragment),
            "target_document": target_doc,
            "target_spine_index": target_index,
            "fragment": out_fragment,
            "status": status,
        })
    summary = {"link_count": len(output)}
    summary.update(counts)
    return {"links": output, "summary": summary}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        return 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise ValueError("payload must be object")
        report = rewrite(payload)
    except Exception:
        return 2
    with open(args[1], "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
