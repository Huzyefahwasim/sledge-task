"""Boxes to tick for an answer, and which of the answers is marked.

Forms lay them out in many ways, and the boxes can stand under each other as well:

    [ ] Approved   [X] Denied             Approved: [X]   Denied: [ ]
    Approved ____  Denied _X_             X Approved      Denied
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass

from ..layout import Row

_CROSS = "[xX\u2713\u2714\u00d7]"
_MARK = re.compile(
    r"(?<![^\s:])[xX]\s*_{4,}"  # "X ____________" is a line to sign on
    rf"|\[\s*(?P<box>{_CROSS}?)\s*\]|\(\s*(?P<round>(?:{_CROSS}|\*)?)\s*\)|_+\s*(?P<ruled>{_CROSS})\s*_+|_{{2,}}|(?<![^\s:])(?P<bare>{_CROSS})(?!\S)")
_WORDS = re.compile(r"[^\s/|:?]+(?: [^\s/|:?]+)*")


@dataclass(frozen=True)
class Choice:
    answer: str
    marked: bool | None  # None when there is no box for it, or no telling which one
    row: int


@dataclass(frozen=True)
class _Piece:
    """A box or some words, with its reach on the page."""

    x0: float
    x1: float
    box: bool | None = None  # whether it is marked, None for words
    said: str | None = None  # the answer that the words stand for


def choices(rows: list[Row], i: int, known: Callable[[str], str | None]) -> list[Choice]:
    """The answers offered on this row, and those under it when each has a row of its own. known() tells what some words stand for."""
    pieces = _pieces(rows[i], known)
    offered = _offered(pieces, i)
    if len(offered) >= 2 and all(p.box is None for p in pieces):
        return _marked_below(rows, i, [p for p in pieces if p.said]) or offered
    for j in range(i + 1, min(i + 8, len(rows))) if len(offered) == 1 else ():
        pieces = _pieces(rows[j], known)
        words = [p for p in pieces if p.box is None]
        if len(words) != 1 or len(pieces) == 1 and not words[0].said:
            break
        offered += _offered(pieces, j)
    return offered


def _pieces(row: Row, known: Callable[[str], str | None]) -> list[_Piece]:
    """The boxes and the words of a row from left to right. Words end at a colon, a slash or a gap."""
    at, starts, letters = 0, [], []
    for cell in row.cells:
        for word in cell.words:
            starts.append(at)
            letters.append(word)
            at += len(word.text) + 1
        at += 2  # three spaces between two cells

    def x(at: int) -> float:
        k = bisect_right(starts, at) - 1
        return letters[k].x0 + (letters[k].x1 - letters[k].x0) * (at - starts[k]) / max(len(letters[k].text), 1)

    without = _MARK.sub(lambda m: "|" * len(m.group()), row.text)
    found = [(m, any(m.group("box", "round", "ruled", "bare")), None) for m in _MARK.finditer(row.text)]
    found += [(m, None, known(m.group())) for m in _WORDS.finditer(without)]
    return [_Piece(x(m.start()), x(m.end()), box, said) for m, box, said in sorted(found, key=lambda f: f[0].start())]


def _offered(pieces: list[_Piece], row: int) -> list[Choice]:
    """The answers of a row, each with whether its box is marked. The boxes of a row stand all in front of their words or all behind them."""
    pairs = list(zip(pieces, pieces[1:]))
    in_front = [(box, words) for box, words in pairs if box.box is not None and words.box is None]
    behind = [(box, words) for words, box in pairs if box.box is not None and words.box is None]

    def fits(found: list[tuple[_Piece, _Piece]]) -> tuple[int, int, float]:
        return sum(w.said is not None for _, w in found), len(found), -sum(max(w.x0 - box.x1, box.x0 - w.x1) for box, w in found)

    unclear = fits(in_front) == fits(behind)
    marked = {} if unclear else {id(w): box.box for box, w in max(in_front, behind, key=fits)}
    return [Choice(p.said, marked.get(id(p)), row) for p in pieces if p.said]


def _marked_below(rows: list[Row], i: int, words: list[_Piece]) -> list[Choice]:
    """The answers of a heading such as "Approved   Denied" when the row under it is only a cross in one of the columns."""
    under = rows[i + 1].cells if i + 1 < len(rows) else []
    if len(under) != 1 or not re.fullmatch(_CROSS, under[0].text):
        return []
    middle = (under[0].x0 + under[0].x1) / 2
    nearest = min(words, key=lambda w: max(w.x0 - middle, middle - w.x1, 0))
    return [Choice(w.said, w is nearest, i) for w in words]
