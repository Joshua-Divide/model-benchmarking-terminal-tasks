<!-- harbor-task epub-spine-anchor-rewriter -->
## Task

The EPUB link rewriter at `/workspace/epubanchor/rewrite.py` is a placeholder. Replace it with a deterministic rewriter for spine-aware document anchors.

The CLI must remain:

```bash
python -m epubanchor.rewrite INPUT.json OUTPUT.json
```

The validator runs with the system-wide Python interpreter. Use only the standard library. Keep the implementation inside `/workspace/epubanchor/rewrite.py`.

## Input JSON

```json
{
  "documents": [
    {"href": "Text/ch01.xhtml", "anchors": {"old-id": "new-id", "keep": "keep"}}
  ],
  "spine": ["Text/ch01.xhtml"],
  "links": [
    {"id": "l1", "from": "Text/ch01.xhtml", "href": "#old-id"}
  ]
}
```

`documents[*].href`, every `spine` entry, and each link's `from` are EPUB package-relative hrefs using forward slashes. `anchors` maps existing fragment identifiers to canonical fragment identifiers in that document.

## Required behavior

- Resolve link `href` values relative to the directory of the `from` document using POSIX URL path semantics.
- A link href with only a fragment, such as `#a`, targets the `from` document.
- Normalize `.` and `..` path segments without using platform-specific separators.
- Preserve query strings in rewritten hrefs.
- Percent-decode the fragment before anchor lookup. The rewritten fragment is the canonical value from the target document's `anchors` map.
- If the link has no fragment, the status is `spine` when the document exists in the spine.
- If the target document is absent from `documents`, status is `missing_document`.
- If the target document exists but is not in `spine`, status is `unspined_document`.
- If a fragment is present but not in the target document's anchors, status is `missing_anchor`.
- Otherwise status is `rewritten`.

## Output JSON

Write exactly one JSON object:

```json
{
  "links": [
    {
      "id": "l1",
      "from": "Text/ch01.xhtml",
      "original": "#old-id",
      "target_href": "Text/ch01.xhtml#new-id",
      "target_document": "Text/ch01.xhtml",
      "target_spine_index": 0,
      "fragment": "new-id",
      "status": "rewritten"
    }
  ],
  "summary": {
    "link_count": 1,
    "rewritten": 1,
    "spine": 0,
    "missing_anchor": 0,
    "missing_document": 0,
    "unspined_document": 0
  }
}
```

Preserve input link order. For missing or unspined targets, `target_spine_index` is `null`. For missing anchors, keep `fragment` as the decoded missing fragment and keep `target_href` as the normalized target document plus the original decoded fragment. On malformed input, duplicate document hrefs, duplicate spine hrefs, or links whose `from` document is unknown, write nothing and exit `2`.
