# Chess FEN Legality Auditor

The module at `/workspace/fenaudit/audit.py` is a stub. Replace it with a JSON
CLI that audits Forsyth-Edwards Notation positions for a focused set of
legality constraints. The verifier uses system-wide Python and pytest.

## CLI

```
python -m fenaudit.audit INPUT.json OUTPUT.json
```

Return `0` for readable JSON payloads. Return `2` only for unreadable JSON or a
wrong CLI shape.

## Input schema

```json
{
  "positions": [
    {"id": "start", "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"}
  ]
}
```

Each FEN must have six fields: board, side to move, castling rights, en-passant
target, halfmove clock, and fullmove number.

## Audit rules

Emit a per-position audit even when the FEN is illegal. `errors` inside that
audit is a list of string codes:

- `field_count`: not exactly six FEN fields.
- `bad_board`: board does not expand to eight ranks of eight squares or uses an
  invalid piece character.
- `bad_side`: side field is not `w` or `b`.
- `bad_castling`: castling field is malformed or claims a right without the
  corresponding king and rook on their starting squares.
- `bad_en_passant`: target is not `-` or a square on rank 3/6 consistent with
  side to move and with adjacent capturing pawn plus just-moved pawn support.
- `bad_counters`: halfmove clock is negative or fullmove number is below 1.
- `king_count`: either side does not have exactly one king.
- `adjacent_kings`: kings occupy adjacent squares.
- `pawn_rank`: a pawn is on rank 1 or rank 8.
- `material_count`: orthodox inventory is exceeded for a side (more than eight
  pawns, one queen, two rooks, two bishops, or two knights).
- `opponent_in_check`: the side to move attacks the opponent king, which cannot
  be a legal position after the opponent's previous move.
- `both_kings_in_check`: both kings are attacked.

Generate normal chess attacks for kings, queens, rooks, bishops, knights, and
pawns. White pawns attack toward rank increasing from White's side (toward rank
8); black pawns attack toward rank decreasing.

## Output schema

```json
{
  "audits": [
    {
      "id": "start",
      "valid": true,
      "errors": [],
      "side_to_move": "w",
      "kings": {"white": "e1", "black": "e8"},
      "piece_counts": {"white": {"P": 8, "N": 2}, "black": {"p": 8, "n": 2}}
    }
  ],
  "errors": [],
  "valid": true
}
```

Top-level `errors` is only for malformed input records and uses objects
`{"id": "...", "kind": "invalid_record", "detail": "..."}`. Top-level `valid`
is `true` iff all audits are valid and no top-level errors exist.
