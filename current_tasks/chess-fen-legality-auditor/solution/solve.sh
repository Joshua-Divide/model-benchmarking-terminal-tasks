#!/usr/bin/env bash
# harbor-task chess-fen-legality-auditor
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
task_root=""
for candidate in "$PWD" "$script_dir/.." "/workspace" "/app" "/task"; do
  if [ -f "$candidate/fenaudit/audit.py" ]; then
    task_root="$(cd "$candidate" && pwd)"
    break
  fi
done
if [ -z "$task_root" ]; then
  echo "could not locate task root containing fenaudit/audit.py" >&2
  exit 1
fi

cd "$task_root"
cat > fenaudit/audit.py <<'PYCODE'
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from typing import Any

FILES = "abcdefgh"
PIECES = set("PNBRQKpnbrqk")


def square(file_i: int, rank_i: int) -> str:
    return FILES[file_i] + str(rank_i + 1)


def parse_board(board_field: str) -> tuple[dict[tuple[int, int], str], list[str]]:
    errors: list[str] = []
    board: dict[tuple[int, int], str] = {}
    ranks = board_field.split("/")
    if len(ranks) != 8:
        return board, ["bad_board"]
    for fen_rank, text in enumerate(ranks):
        rank_i = 7 - fen_rank
        file_i = 0
        for ch in text:
            if ch.isdigit() and ch != "0":
                file_i += int(ch)
            elif ch in PIECES:
                if file_i >= 8:
                    errors.append("bad_board")
                else:
                    board[(file_i, rank_i)] = ch
                file_i += 1
            else:
                errors.append("bad_board")
        if file_i != 8:
            errors.append("bad_board")
    return board, sorted(set(errors))


def attacks_from(board: dict[tuple[int, int], str], at: tuple[int, int], piece: str) -> set[tuple[int, int]]:
    f, r = at
    lower = piece.islower()
    p = piece.lower()
    attacks: set[tuple[int, int]] = set()
    def add(nf: int, nr: int) -> bool:
        if 0 <= nf < 8 and 0 <= nr < 8:
            attacks.add((nf, nr))
            return (nf, nr) not in board
        return False
    if p == "p":
        step = -1 if lower else 1
        for df in (-1, 1):
            add(f + df, r + step)
    elif p == "n":
        for df, dr in ((1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1)):
            add(f + df, r + dr)
    elif p == "k":
        for df in (-1, 0, 1):
            for dr in (-1, 0, 1):
                if df or dr:
                    add(f + df, r + dr)
    elif p in {"b", "r", "q"}:
        dirs = []
        if p in {"b", "q"}:
            dirs += [(1, 1), (1, -1), (-1, 1), (-1, -1)]
        if p in {"r", "q"}:
            dirs += [(1, 0), (-1, 0), (0, 1), (0, -1)]
        for df, dr in dirs:
            nf, nr = f + df, r + dr
            while add(nf, nr):
                nf += df
                nr += dr
    return attacks


def attacked_by(board: dict[tuple[int, int], str], white: bool) -> set[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    for pos, piece in board.items():
        if piece.isupper() == white:
            out.update(attacks_from(board, pos, piece))
    return out


def find_king(board: dict[tuple[int, int], str], white: bool) -> tuple[int, int] | None:
    target = "K" if white else "k"
    found = [pos for pos, piece in board.items() if piece == target]
    return found[0] if len(found) == 1 else None


def check_castling(board: dict[tuple[int, int], str], castling: str) -> bool:
    if castling == "-":
        return True
    if not re.fullmatch(r"[KQkq]+", castling) or len(set(castling)) != len(castling):
        return False
    required = {
        "K": [((4, 0), "K"), ((7, 0), "R")],
        "Q": [((4, 0), "K"), ((0, 0), "R")],
        "k": [((4, 7), "k"), ((7, 7), "r")],
        "q": [((4, 7), "k"), ((0, 7), "r")],
    }
    return all(all(board.get(pos) == piece for pos, piece in required[ch]) for ch in castling)


def check_ep(board: dict[tuple[int, int], str], side: str, ep: str) -> bool:
    if ep == "-":
        return True
    if not re.fullmatch(r"[a-h][36]", ep):
        return False
    f = FILES.index(ep[0])
    rank = int(ep[1]) - 1
    if side == "w":
        if rank != 5 or board.get((f, 4)) != "p":
            return False
        return any(board.get((nf, 4)) == "P" for nf in (f - 1, f + 1) if 0 <= nf < 8)
    if rank != 2 or board.get((f, 3)) != "P":
        return False
    return any(board.get((nf, 3)) == "p" for nf in (f - 1, f + 1) if 0 <= nf < 8)


def audit_one(rid: str, fen: str) -> dict[str, Any]:
    errors: list[str] = []
    fields = fen.split()
    if len(fields) != 6:
        fields = (fields + ["", "", "", "", "", ""])[:6]
        errors.append("field_count")
    board, board_errors = parse_board(fields[0])
    errors.extend(board_errors)
    side = fields[1]
    if side not in {"w", "b"}:
        errors.append("bad_side")
    if not check_castling(board, fields[2]):
        errors.append("bad_castling")
    if side in {"w", "b"} and not check_ep(board, side, fields[3]):
        errors.append("bad_en_passant")
    try:
        if int(fields[4]) < 0 or int(fields[5]) < 1:
            errors.append("bad_counters")
    except ValueError:
        errors.append("bad_counters")
    counts = Counter(board.values())
    if counts["K"] != 1 or counts["k"] != 1:
        errors.append("king_count")
    for (file_i, rank_i), piece in board.items():
        if piece.lower() == "p" and rank_i in {0, 7}:
            errors.append("pawn_rank")
    limits = {"P": 8, "Q": 1, "R": 2, "B": 2, "N": 2, "p": 8, "q": 1, "r": 2, "b": 2, "n": 2}
    if any(counts[piece] > limit for piece, limit in limits.items()):
        errors.append("material_count")
    wk = find_king(board, True)
    bk = find_king(board, False)
    if wk and bk:
        if max(abs(wk[0] - bk[0]), abs(wk[1] - bk[1])) <= 1:
            errors.append("adjacent_kings")
        white_attacks = attacked_by(board, True)
        black_attacks = attacked_by(board, False)
        white_in_check = wk in black_attacks
        black_in_check = bk in white_attacks
        if white_in_check and black_in_check:
            errors.append("both_kings_in_check")
        if (side == "w" and black_in_check) or (side == "b" and white_in_check):
            errors.append("opponent_in_check")
    piece_counts = {
        "white": dict(Counter(p for p in board.values() if p.isupper())),
        "black": dict(Counter(p for p in board.values() if p.islower())),
    }
    kings = {
        "white": square(*wk) if wk else None,
        "black": square(*bk) if bk else None,
    }
    unique_errors = sorted(set(errors), key=errors.index)
    return {"id": rid, "valid": not unique_errors, "errors": unique_errors, "side_to_move": side, "kings": kings, "piece_counts": piece_counts}


def audit(payload: dict[str, Any]) -> dict[str, Any]:
    audits = []
    errors = []
    for index, record in enumerate(payload.get("positions") or []):
        rid = str(record.get("id", index)) if isinstance(record, dict) else str(index)
        if not isinstance(record, dict) or not isinstance(record.get("fen"), str):
            errors.append({"id": rid, "kind": "invalid_record", "detail": "position requires fen string"})
            continue
        audits.append(audit_one(rid, record["fen"]))
    return {"audits": audits, "errors": errors, "valid": not errors and all(item["valid"] for item in audits)}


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
        json.dump(audit(payload), handle, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PYCODE
