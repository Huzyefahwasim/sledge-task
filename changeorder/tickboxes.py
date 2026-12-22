"""Tick boxes that are drawn on a form and not typed.

"[ ] Approved  [X] Denied" is often printed with small squares, which are not text. They
are looked for in the picture of the page and handed on as the words "[ ]" and "[X]", so
that a drawn box, a form field and a typed box all look the same to the readers.
"""

from __future__ import annotations

import re
from dataclasses import replace

import numpy as np
from PIL import Image

from .layout import Word
from .wording import VOCABULARY, is_form_word

_SMALLEST, _LARGEST = 5.5, 15.0  # points
_SMALLEST_ON_A_SCAN = 7.0        # as smaller ones cannot be told from letters
_NEAR = 14                       # points between a box and its word
_MARK = re.compile(r"[xX\u00d7\u2713\u2714\u2717\u2718\u221a\u2022vV/\\]{1,2}")
_OPTION = re.compile(  # what is offered beside a box
    r"(?:approved?|disapproved?|reject(?:ed)?|denied|declined?|accept(?:ed)?|void|pending|yes|no|not|n/?a|none|increased?|decreased?|add(?:ed)?|deduct(?:ed)?|credit|unchanged|to|lump|fixed|time|unit|"
    r"owner|contractor|architect|engineer|client|draft|final)\b", re.I)
_LIKE_A_BOX = "\u53e3\u25a1\u2610\u2611\u2612\u56de\u533a\u56fe\u25a0[]ODQ0oxXvV\u2713\u221a\u00d7"  # what character recognition makes of one


def drawn_boxes(picture: Image.Image, scale: float, scanned: bool = False) -> list[tuple[Word, bool]]:
    """Every small square on a page, and whether it is marked. On a scan one alone is not believed, it may be a smudge."""
    boxes = _squares(np.asarray(picture.convert("L")), scale, scanned)
    return [b for b in boxes if _has_a_twin(b[0], [other for other, _ in boxes])] if scanned else boxes


def stands_in_a_word(box: Word, words: list[Word]) -> bool:
    """True when a box seems to lie in the middle of a word, because the two were read together."""
    middle = (box.x0 + box.x1) / 2
    return any(len(w.text) > 2 and w.x0 + 3 < middle < w.x1 - 3 and w.top - 2 < (box.top + box.bottom) / 2 < w.bottom + 2 for w in words)


def add_tick_boxes(words: list[Word], found: list[tuple[Word, bool]], scanned: bool = False) -> list[Word]:
    """The words of a page together with a "[ ]" or "[X]" for every drawn box that has a word beside it.

    On a scan a smudged letter can look like a box, so there it has to stand beside a word
    that is offered as a choice.
    """
    boxes = []
    for box, marked in found:
        inside = [w for w in words if _is_in(w, box)]
        if any("[" in w.text or "\u2610" <= w.text[0] <= "\u2612" for w in inside) or not scanned and any(not _MARK.fullmatch(w.text) for w in inside):
            continue  # a box that is known already, or a number in a frame
        level = [w for w in words if w not in inside and w.top - 2 < (box.top + box.bottom) / 2 < w.bottom + 2]
        third = (box.x1 - box.x0) / 3
        over = [w for w in level + inside if len(w.text) > 2 and w.x0 < box.x1 - third and w.x1 > box.x0 + third]
        if any(_is_part_of(w, box, scanned) for w in level) or scanned and any(is_form_word(w.text) and not _is_joined(w.text) for w in over):
            continue  # a letter
        beside = [w for w in level if -3 <= w.x0 - box.x1 <= _NEAR or 0 <= box.x0 - w.x1 <= _NEAR or scanned and w.x0 < box.x1 and w.x1 > box.x0]
        if beside and (not scanned or any(_OPTION.match(_without_box(w.text)) for w in beside)):
            boxes.append(replace(box, text="[X]" if marked else "[ ]"))
    if scanned:
        boxes = [b for b in boxes if _has_a_twin(b, boxes)]
    if not boxes:
        return words
    kept = []
    for word in words:
        box = next((b for b in boxes if b.top - 3 < (word.top + word.bottom) / 2 < b.bottom + 3 and word.x0 < b.x1 - 1 and word.x1 > b.x0 + 1), None)
        if box is None:
            kept.append(word)
        elif _is_in(word, box) and (_MARK.fullmatch(word.text) or scanned and all(letter in _LIKE_A_BOX for letter in word.text)):
            continue  # the mark itself
        elif scanned or _MARK.fullmatch(word.text[0]):
            kept.append(_moved_aside(word, box))
        else:
            kept.append(word)
    return kept + boxes


def _has_a_twin(box: Word, boxes: list[Word]) -> bool:
    return any(other is not box and abs((box.x1 - box.x0) - (other.x1 - other.x0)) < 1.5 for other in boxes)


def _is_part_of(word: Word, box: Word, scanned: bool) -> bool:
    """True when the "box" lies in the middle of a word. On a scan the places of words are only roughly known."""
    middle = (box.x0 + box.x1) / 2
    reach = max(6.0, (word.x1 - word.x0) / len(word.text)) if scanned else 1.0
    return word.x0 + reach < middle < word.x1 - reach


def _is_in(word: Word, box: Word) -> bool:
    return box.x0 - 1 <= (word.x0 + word.x1) / 2 <= box.x1 + 1 and box.top - 2 <= (word.top + word.bottom) / 2 <= box.bottom + 2


def _without_box(text: str) -> str:
    """"XDenied" without the letter that was made of the box in front of it."""
    if len(text) > 2 and text[0] in _LIKE_A_BOX and text[1].isalpha() and (text[1].isupper() or not text[0].isascii()):
        return text[1:]
    return text


def _is_joined(text: str) -> bool:
    """True for "0Denied" and "\u25a1Denied", but not for "OWNER"."""
    bare = _without_box(text)
    return bare != text and bare.lower() in VOCABULARY


def _moved_aside(word: Word, box: Word) -> Word:
    """A word that was read together with the box beside it, without the box."""
    if (box.x0 + box.x1) / 2 < (word.x0 + word.x1) / 2:
        return replace(word, text=_without_box(word.text), x0=box.x1 + 1, x1=max(word.x1, box.x1 + 2))
    return replace(word, x1=box.x0 - 1)


def _squares(grey: np.ndarray, scale: float, scanned: bool) -> list[tuple[Word, bool]]:
    """Every small square that stands by itself, and whether there is something in it."""
    dark = grey < 190
    level, upright = dark | _moved(dark, 1), dark | _moved(dark.T, 1).T  # an edge may be off by one pixel
    along = np.cumsum(np.pad(level, ((0, 0), (1, 0))), axis=1, dtype=np.int32)
    down = np.cumsum(np.pad(upright, ((1, 0), (0, 0))), axis=0, dtype=np.int32)
    ink = np.cumsum(np.cumsum(np.pad(dark, ((1, 0), (1, 0))), axis=0, dtype=np.int32), axis=1, dtype=np.int32)
    white = ~np.pad(dark, 3, constant_values=True)
    high, wide = dark.shape
    found: list[tuple[int, int, int]] = []
    crossed: list[tuple[int, int, int]] = []
    for size in range(int(_LARGEST / scale), int((_SMALLEST_ON_A_SCAN if scanned else _SMALLEST) / scale) - 1, -1):
        least, h, w = size - size // 10, high - size, wide - size
        if min(h, w) < 1:
            continue
        rows = along[:, size:] - along[:, :-size] >= least      # a dark stretch to the right of (y, x)
        columns = down[size:] - down[:-size] >= least           # and one below it
        corner = rows[:h, :w] & rows[size - 1: size - 1 + h, :w] & columns[:h, :w] & columns[:h, size - 1: size - 1 + w]
        if not corner.any():
            continue
        rim = _rim(size)
        filled = ink[size - rim: high - rim, size - rim: wide - rim] - ink[rim: h + rim, size - rim: wide - rim] - ink[size - rim: high - rim, rim: w + rim] + ink[rim: h + rim, rim: w + rim]
        corner &= filled < 0.9 * (size - 2 * rim) ** 2
        half = 3 + size // 2
        beside = [white[1: h + 1, half: half + w], white[size + 5: size + 5 + h, half: half + w], white[half: half + h, 1: w + 1], white[half: half + h, size + 5: size + 5 + w]]
        corner &= sum(side.astype(np.int8) for side in beside) >= 3  # a mark may run over one side, and in a photo it is dark all around
        for y, x in zip(*(part.tolist() for part in np.nonzero(corner))):
            if any(abs(y - b) < c and abs(x - a) < c for a, b, c in found):
                continue
            if _stands_free(dark, x, y, size) and (not scanned or _stands_alone(dark, x, y, size)):
                found.append((x, y, size))
            elif len(crossed) < 200:
                crossed.append((x, y, size))
    for x, y, size in crossed:  # a cross made with a pen runs past its box, which is then only known by the one beside or above it
        if any(abs(size - c) <= 1 and (abs(y - b) <= 2 or abs(x - a) <= 2) for a, b, c in found) and not any(abs(y - b) < c and abs(x - a) < c for a, b, c in found):
            found.append((x, y, size))
    boxes = []
    for x, y, size in found:
        rim = _rim(size)
        inner = grey[y + rim: y + size - rim, x + rim: x + size - rim] < 150
        boxes.append((Word("", x * scale, (x + size) * scale, y * scale, (y + size) * scale), float(inner.mean()) > (0.12 if scanned else 0.07)))
    return boxes


def _rim(size: int) -> int:
    """How far from its edge the inside of a box begins."""
    return max(3, size // 5)


def _moved(dark: np.ndarray, by: int) -> np.ndarray:
    out = np.zeros_like(dark)
    out[:-by] = dark[by:]
    return out


def _stands_alone(dark: np.ndarray, x: int, y: int, size: int) -> bool:
    """True when there is white space on the left and on the right. A letter that looks like a box on a scan has others beside it."""
    beside = dark[y + 2: y + size - 2, max(0, x - 5): x - 1], dark[y + 2: y + size - 2, x + size + 1: x + size + 5]
    return all(np.count_nonzero(side) <= 1 for side in beside)


def _stands_free(dark: np.ndarray, x: int, y: int, size: int) -> bool:
    """True when the four edges are straight with white space around them.

    A round letter has ink outside of the straight part of its edge, and the lines of a
    table run on past the corners.
    """
    part = dark[max(0, y - 6): y + size + 7, max(0, x - 6): x + size + 7]
    if part.shape != (size + 13, size + 13):
        return False
    runs_on = 0
    for view in (part, part[::-1], part.T, part.T[::-1]):  # each side in turn as the upper one
        across = view[:, 7: size + 5].mean(axis=1)
        edge = next((k for k in range(4, 9) if across[k] >= 0.7), None)
        if edge is None or max(across[edge - 1], across[edge - 2]) > 0.35 or across[edge - 1] + across[edge - 2] > 0.5:
            return False
        line = view[edge: edge + 2].any(axis=0)
        runs_on += bool(line[2:5].all()) + bool(line[-5:-2].all())
    return runs_on < 3
