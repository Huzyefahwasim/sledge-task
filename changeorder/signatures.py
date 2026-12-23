"""Signature lines on a page: whom each one is for and whether anybody has signed it.

A signature is ink and not text, so it is looked for in the picture of the page. These
are places to sign:

* the line or the box that goes with "By:" or "Signature"
* the line beside "Approved by:", and beside "Owner:" when a date is asked for behind it
* a line with a person or a party printed under it, such as "Ann Lee, Mayor"
* the cells of a table under the heading "Signature"

"Contractor" with "By: ____" below it is one place to sign and not two. Lines for a
date, a title or an address are none.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace

import numpy as np
from PIL import Image

from .layout import Cell, Page, Row, Signature, Word
from .parse import find_dates, find_money
from .parties import is_only_a_post, party_in
from .wording import VOCABULARY, fold

INK_DPI = 110
_ZOOM = INK_DPI / 72
_ROOM = 26  # points above a line in which people sign

_WORTH_A_LOOK = re.compile(r"\b(?:by|sign\w*|approv\w+|accept\w*|authori[sz]\w*|attest|executed|agreed)\b")
_SIGN_HERE = re.compile(
    r"^(?!signatures$)(?!.*\b(?:not|valid|without|until|upon|requires?|required|your|after|before|pending|awaiting|needs?|see|this)\b)"
    r"(?:x|by|bv|signed(?: by)?|sign(?: here)?|(?:[\w'’/&.]+,? ){0,5}\(?signatures?\)?(?: (?:of|for) (?:the )?\w+(?: \w+){0,6}| \([^)]*\)?)?(?:(?: and| &| /|/) ?(?:date|title))?"
    r"|(?:print(?:ed)? )?name ?/ ?(?:title ?/ ?)?dated?)$")
_SIGNS_FOR = re.compile(r"^(?i:(?:[\w'’]+ ){0,2}signature), [A-Z&\d][\w.,'’&-]*(?: (?:[A-Z&\d][\w.,'’&-]*|of|the|and)){0,8}$")  # "Authorized signature, Hale Paving, Inc."
_PARTY = (
    r"(?:owner|contractor|subcontractor|architect|engineer|builder|client|customer|homeowner|superintendent|manager|director|mayor|president|chair\w*|secretary|treasurer|clerk|auditor|administrator|"
    r"inspector|consultant|commissioner|trustee|supervisor|representative|agent|vendor|supplier|department|district|agency|authority|board|council|city|county|town|village|witness)")
_HEADING = re.compile(rf"^(?:approved|accepted|authorized|agreed(?: to)?|endorsed|executed|recommended|ratified|attest(?:ed)?)(?: by(?: the)?(?: [\w'’]+){{0,4}}| for (?:the )?{_PARTY})?$")
_HANDED_ON = re.compile(r"^(?:submitted|reviewed|checked|verified|prepared|received|concurred|certified)(?: by)?$")
_BY_WHOM = re.compile(r"^(?:approved|accepted|authorized|recommended|reviewed|submitted|issued|agreed|executed)(?:,| by| for) [^.:;]{2,60}$|^.{1,40}\bby$")  # "Approved, City Engineer" and "Contractor acceptance by"
_ROLE = re.compile(  # "Contractor", "City Engineer", "District 2", "Chair, County Board" and "For the Owner, Alder Valley District", but not "by the Board"
    rf"^(?:for (?:the )?)?(?!(?:and|at|by|from|in|is|of|on|or|that|this|to|with)\b)(?:[\w'’&/-]+ ){{0,3}}{_PARTY}(?:['’]s)?(?: \d{{1,3}})?(?: \([^)]*\))?(?:, [\w'’&./-]+(?:,? [\w'’&./-]+){{0,6}})?$")
_OTHER_USE = re.compile(r"^state$|\bcity\W+state\b|\b(?:date|name|title|address|zip|phone|telephone|e?mail|fax|company|firm|initials?|license|number|no|amount|total|price|days?|completion)\b")
_DATE = re.compile(r"^dated?\b")
_PERSON = re.compile(r"^[A-Z][\w.'’-]*(?:\s+[A-Z][\w.'’-]*){1,5}(?:,\s*.{2,40})?$")
_NO_NAME = re.compile(r"\b(?:check|one|information|use|only|attached|none|note|see|section|page|item|form)\b")
_BEFORE_A_NAME = re.compile(r"^(?:\([^)]*\)|(?:by|for|name)\s*:)\s*", re.I)  # "(Owner) Ann Lee, Mayor" and "By: Ann Lee"
_OPTIONAL = re.compile(r"\b(?:when|if|as) (?:required|applicable|needed)\b|\bsurety\b|\battorney in fact\b|\bnotary\b")
_WITNESS = re.compile(r"\bwitness", re.I)  # sees somebody sign and approves nothing
_NOT_NEEDED = re.compile(r"\W*(?:n ?/ ?a|not (?:required|applicable|needed)|waived)\b", re.I)
_STAMPED = re.compile(r"\b(?:digitally|electronically|docu|e-?) ?signed by\b", re.I)
_TYPED = re.compile(r"/s/|\((?:\S+ ?/ ?)?signed\)|\b(?:digitally|electronically|docu)? ?signed by\b", re.I)
_BLOCK_WORDS = VOCABULARY | set("attest auditor chair city clerk consent endorsed executed mayor president regional reviewed secretary state surety treasurer witness".split())
_NEXT_LABEL = re.compile(r"(?:by|x|date|title|signature)\W*", re.I)
_LEADS_IN = re.compile(r"^(?:by|x|signed(?: by)?|signature)\b\W*", re.I)


@dataclass(frozen=True)
class Line:
    """A straight line on the page, in points from the top left corner."""

    x0: float
    x1: float
    top: float
    bottom: float

    @property
    def y(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass(frozen=True)
class _Label:
    """What is printed at a line or in a box, without the blanks and without what was written behind it."""

    words: str       # in small letters, for the patterns above
    text: str        # as printed
    row: int
    x0: float
    x1: float
    top: float
    bottom: float

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass
class _Place:
    label: _Label
    who: str
    line: Line | None
    box: tuple[float, float, float, float]   # where the ink of a signature would be


@dataclass
class _Sheet:
    rows: list[Row]
    labels: list[_Label]
    lines: list[Line]    # to write on
    edges: list[Line]    # the horizontal ones of boxes and tables
    sides: list[Line]    # the vertical ones, with x and y the other way round
    height: float


def read_signatures(page: Page, picture: Image.Image, scanned: bool) -> list[Signature]:
    """Every place to sign on the page. The picture is the page at INK_DPI."""
    if not _WORTH_A_LOOK.search(fold(page.text).text):
        return []
    grey = np.asarray(picture.convert("L"))
    lines, edges = _across(grey)
    stamps = [(i, cell) for i, row in enumerate(page.rows) for cell in row.cells if _STAMPED.search(cell.text)]
    lines = [n for n in lines if not _runs_through_print(n, page.rows) and not any(_is_frame(n, page.rows[i].top, cell) for i, cell in stamps)]
    sheet = _Sheet(page.rows, list(_labels(page.rows, lines)), lines, edges, _down(grey), len(grey) / _ZOOM)
    places = _places(sheet)
    stamped = [Signature(_stamped_for(sheet, i, cell), True) for i, cell in stamps]
    places = [p for p in places if not any(_is_under_a_stamp(p, page.rows[i].top, cell) for i, cell in stamps)]
    if not places:
        return stamped
    ink = _Ink(grey, sheet, scanned)
    if scanned:
        places += _without_a_label(sheet, places, ink)
    judged = [(place, _is_signed(place, page.rows, ink)) for place in sorted(places, key=lambda p: (p.label.row, p.box[0]))]
    return stamped + [Signature(place.who, signed) for place, signed in judged if signed is not None]


# "DocuSigned by: Ann Lee 3F9A2C81..." in a frame ----------------------------------------

def _is_frame(line: Line, top: float, cell: Cell) -> bool:
    return -12 < line.y - top < 45 and line.x0 < cell.x1 + 15 and line.x1 > cell.x0 - 15


def _is_under_a_stamp(place: _Place, top: float, cell: Cell) -> bool:
    x0, over, x1, under = place.box
    return x0 - 10 < cell.x1 and x1 + 10 > cell.x0 and over - 25 < top < under + 10


def _stamped_for(sheet: _Sheet, i: int, cell: Cell) -> str:
    """The party named over an electronic signature, or else what follows it."""
    near = [n for n in sheet.labels if n.x0 < cell.x1 and n.x1 > cell.x0 - 5 and i - 3 <= n.row <= i + 4 and not _STAMPED.search(n.text)]
    return next((n.text for n in near if n.row > i and _PERSON.match(n.text)), next((n.text for n in near if n.row < i and _is_a_role(n)), "electronic signature"))


# Lines ----------------------------------------------------------------------------

_SHORTEST = int(0.25 * INK_DPI)


def _runs_through_print(line: Line, rows: list[Row]) -> bool:
    """True when the line is made of small letters, or strikes some words out."""
    level = [row for row in rows if 0.35 < (line.y - row.top) / max(row.bottom - row.top, 1) < 0.75]  # a caption begins at the line over it
    covered = sum(max(0, min(w.x1, line.x1) - max(w.x0, line.x0)) for row in level for c in row.cells for w in c.words if w.clear and w.text.strip("_"))
    return covered > 0.8 * (line.x1 - line.x0)


def ruled_lines(picture: Image.Image, least: float = 0.7) -> list[Line]:
    """Lines of at least so many inches that somebody could write on."""
    return _across(np.asarray(picture.convert("L")), least)[0]


def _across(grey: np.ndarray, least: float = 0.7) -> tuple[list[Line], list[Line]]:
    """The horizontal lines: those to write on, and the edges of boxes and tables."""
    dark = grey < 205
    width = dark.shape[1]

    def meets_a_side(x: int, y: int) -> bool:
        beside = dark[:, max(0, x - 4): x + 5]
        return any(part.shape[0] >= 9 and part.all(axis=0).any() for part in (beside[max(0, y - 12): max(0, y - 2)], beside[y + 3: y + 13]))

    lines, edges = [], []
    for left, right, top, bottom, filled in _joined([*_solid(dark), *_broken(dark)]):
        if right - left < least * INK_DPI or filled > 5 * (right - left) or bottom - top > 5 + 0.015 * (right - left):
            continue  # too short, a thick bar, or something that is not straight
        middle = (top + bottom) // 2
        boxed = right - left > 0.75 * width or meets_a_side(left, middle) and meets_a_side(right, middle)
        (edges if boxed else lines).append(Line(left / _ZOOM, right / _ZOOM, top / _ZOOM, (bottom + 1) / _ZOOM))
    return [n for n in lines if not any(abs(n.y - e.y) < 2.5 and e.x0 - 3 <= n.x0 and n.x1 <= e.x1 + 3 for e in edges)], edges  # without pieces of an edge


def _down(grey: np.ndarray) -> list[Line]:
    return [Line(a / _ZOOM, b / _ZOOM, top / _ZOOM, (bottom + 1) / _ZOOM) for a, b, top, bottom, _ in _joined(_solid((grey < 205).T)) if bottom - top <= 5]


def _joined(strokes: list[tuple[int, int, int, int]]) -> list[list[int]]:
    """Strokes of neighbouring rows as one line. A scan is never quite straight, so a line may go on one row lower."""
    drawn: list[list[int]] = []  # left, right, first row, last row, dark pixels
    for y, left, right, filled in sorted(strokes):
        for line in drawn:
            apart = min(filled, line[4]) and min(right - left, line[1] - line[0]) > 0.7 * INK_DPI  # two long ones are two lines, dashes and short ones may be worn
            gap = 4 if apart else 14
            if y - line[3] <= 2 and left <= line[1] + gap and right >= line[0] - gap:
                line[0], line[1], line[3], line[4] = min(line[0], left), max(line[1], right), y, line[4] + filled
                break
        else:
            drawn.append([left, right, y, y, filled])
    return _mended(drawn)


def _mended(drawn: list[list[int]]) -> list[list[int]]:
    """Put pieces at the same height together: two that meet end to end, and three or more of the same length with the same gaps, which is what a scan can leave of a dotted line."""
    whole: list[list[int]] = []
    for piece in sorted(drawn):
        before = next((n for n in whole if abs(piece[0] - n[1]) <= 4 and piece[2] <= n[3] + 2 and piece[3] >= n[2] - 2), None)
        if before:
            before[1:] = max(before[1], piece[1]), min(before[2], piece[2]), max(before[3], piece[3]), before[4] + piece[4]
        else:
            whole.append(list(piece))
    for run in _even_pieces([n for n in whole if n[1] - n[0] < 0.7 * INK_DPI]):
        whole = [n for n in whole if n not in run]
        whole.append([run[0][0], run[-1][1], min(n[2] for n in run), max(n[3] for n in run), sum(n[4] for n in run)])
    return whole


def _even_pieces(short: list[list[int]]) -> list[list[list[int]]]:
    """Groups of three or more short pieces side by side, all of one length and with the same space between them."""
    runs: list[list[list[int]]] = []
    for piece in sorted(short, key=lambda n: (n[3] // 3, n[0])):
        last = runs[-1][-1] if runs else None
        gap = piece[0] - last[1] if last else 0
        follows = last and abs(piece[3] - last[3]) <= 1 and 4 < gap <= 24 and abs(piece[1] - piece[0] - last[1] + last[0]) <= 4
        if follows and (len(runs[-1]) == 1 or abs(gap - runs[-1][1][0] + runs[-1][0][1]) <= 4):
            runs[-1].append(piece)
        else:
            runs.append([piece])
    return [run for run in runs if len(run) >= 3]


def _runs(pixels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    edges = np.flatnonzero(np.diff(pixels.astype(np.int8), prepend=0, append=0))
    return edges[::2], edges[1::2]


def _solid(dark: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Row, left, right and length of every dark stretch that is longer than any letter."""
    found = []
    for y in np.flatnonzero(dark.sum(axis=1) >= _SHORTEST).tolist():
        starts, ends = _runs(dark[y])
        found += [(y, a, b, b - a) for a, b in zip(starts.tolist(), ends.tolist()) if b - a >= _SHORTEST]
    return found


def _broken(dark: np.ndarray) -> list[tuple[int, int, int, int]]:
    """The same for dashes, dots and worn lines.

    On a crooked scan no single row holds all of the dashes, so three rows are taken
    together. A row of letters can look like dashes too, but there is more print right
    over it or right under it.
    """
    thick = dark[:-2] | dark[1:-1] | dark[2:]
    found = []
    for y in np.flatnonzero(thick.sum(axis=1) >= _SHORTEST // 2).tolist():
        starts, ends = _runs(thick[y])
        if len(starts) < 6:
            continue
        for left, right in [*_even(starts, ends), *_worn(starts, ends)]:
            beside = dark[max(0, y - 5): max(0, y - 2), left:right], dark[y + 5: y + 8, left:right]
            if right - left >= _SHORTEST and all(part.any(axis=0).mean() < 0.4 for part in beside if part.size):
                found.append((y + 1, left, right, 0))
    return found


def _even(starts: np.ndarray, ends: np.ndarray) -> list[tuple[int, int]]:
    """Dashes or dots that are equally long and equally far apart."""
    if len(starts) < 8:
        return []
    lengths, steps = ends - starts, np.diff(starts)
    even = (np.abs(np.diff(steps)) <= 2) & (np.abs(np.diff(lengths[:-1])) <= 2) & (steps[1:] - lengths[1:-1] <= 14)
    rows: list[list] = []  # first, last, whether it is long enough
    for first, end in zip(*(part.tolist() for part in _runs(even))):
        last = end + 1  # each entry looks at two steps
        enough = last - first >= (8 if lengths[first + 1: last].min() >= 4 else 16)
        near = rows and starts[first] - ends[rows[-1][1]] <= 16 and abs(steps[first] - steps[rows[-1][0]]) <= 1
        if near and last - first >= 3 and (enough or rows[-1][2]):
            rows[-1][1:] = last, True  # a signature crosses the line here
        elif last - first >= 3:
            rows.append([max(first, rows[-1][1] + 1) if rows else first, last, enough])
    return [(int(starts[first]), int(ends[last])) for first, last, enough in rows if enough]


def _worn(starts: np.ndarray, ends: np.ndarray) -> list[tuple[int, int]]:
    """Long dashes with hardly any space between them."""
    found = []
    parts = np.split(np.arange(len(starts)), np.flatnonzero(starts[1:] - ends[:-1] > 3) + 1)
    for part in parts:
        if len(part) >= 6 and (ends[part] - starts[part])[1:-1].min() >= 4 and np.mean(starts[part[1:]] - ends[part[:-1]]) <= 2.5:
            found.append((int(starts[part[0]]), int(ends[part[-1]])))
    return found


def blank_lines(words: list[Word], picture: Image.Image) -> list[Word]:
    """Lines on a scan that nobody has written on, as the underscores that a typed form would have.

    Character recognition skips them, and with them the fact that something was left open.
    Only a line behind a printed word is taken, as in "Inspector  ________".
    """
    dark, found = np.asarray(picture.convert("L")) < 150, []
    for line in ruled_lines(picture, least=0.5):
        level = [w for w in words if (w.top + w.bottom) / 2 < line.y < w.bottom + 7]  # the next row may touch the line, but it is below it
        before = max((w for w in level if w.x0 < line.x0 and w.x1 <= line.x0 + 10), key=lambda w: w.x1, default=None)
        written_on = any(w.x0 < line.x1 - 4 and w.x1 > line.x0 + 10 for w in level)
        room = dark[int((line.y - 11) * _ZOOM): int((line.y - 2.5) * _ZOOM), int((line.x0 + 10) * _ZOOM): int((line.x1 - 2) * _ZOOM)]
        if before and not written_on and room.size and room.mean() < 0.004:
            found.append(Word("_" * max(4, int((line.x1 - line.x0) / 6)), line.x0, line.x1, before.top, before.bottom))
    return found


# Labels ---------------------------------------------------------------------------

def _labels(rows: list[Row], lines: list[Line]) -> Iterator[_Label]:
    for i, row in enumerate(rows):
        for cell in row.cells:
            over = [n for n in lines if row.top - 14 <= n.y <= (row.top + row.bottom) / 2 and n.x0 < cell.x1 and n.x1 > cell.x0]
            pieces: list[list[Word]] = [[]]
            for word in cell.words:
                last = pieces[-1][-1] if pieces[-1] else None
                if last and (_NEXT_LABEL.fullmatch(word.text) and (last.text[-1] in "_:" or not last.clear) or _nearest(over, last) != _nearest(over, word)):
                    pieces.append([])  # "By: ________ Date: ________" in one cell, or two names under two lines
                pieces[-1].append(word)
            for piece in pieces:
                label = _label(piece, i)
                if label:
                    yield label


def _nearest(lines: list[Line], word: Word) -> Line | None:
    middle = (word.x0 + word.x1) / 2
    return min(lines, key=lambda n: max(n.x0 - middle, middle - n.x1, 0), default=None)


def _label(piece: list[Word], i: int) -> _Label | None:
    printed = []
    for word in piece:
        bare = _without_blanks(word)
        if bare and word.clear:
            printed.append(bare)
        if printed and (not word.clear or word.text.endswith("_")):
            break
    if not printed:
        return None
    text = " ".join(w.text for w in printed)
    words = re.sub(r"^\W+|\W+$", "", fold(text.replace("×", "x")).text)
    return _Label(words, text.strip(" :"), i, printed[0].x0, printed[-1].x1, min(w.top for w in printed), max(w.bottom for w in printed))


def _without_blanks(word: Word) -> Word | None:
    """ "By:____" without its underscores."""
    m = re.search(r"[^_].*[^_]|[^_]", word.text)
    if not m or len(m.group()) == len(word.text):
        return word if m else None
    step = (word.x1 - word.x0) / len(word.text)
    return replace(word, text=m.group(), x0=word.x0 + m.start() * step, x1=word.x0 + m.end() * step)


def _over(line: Line, label: _Label) -> bool:
    """True when the label starts or has its middle within the reach of the line."""
    return line.x0 - 8 <= label.x0 < line.x1 - 5 or line.x0 < (label.x0 + label.x1) / 2 < line.x1


def _beside(sheet: _Sheet, label: _Label) -> Line | None:
    """The line that starts at the end of a label or runs on under it."""
    level = [n for n in sheet.lines if label.middle < n.y <= label.bottom + 7 and n.x1 > label.x1 + 40 and label.x0 - 5 <= n.x0]
    line = min(level, key=lambda n: n.x0, default=None)
    if line and line.x0 > label.x1 + 30:  # further away only when nothing is printed in between, as in a column of such words
        between = any(other is not label and other.row == label.row and label.x1 < other.x0 < line.x0 for other in sheet.labels)
        return None if between or line.x0 > label.x1 + 110 else line
    return line


def _above(sheet: _Sheet, label: _Label) -> Line | None:
    """The line a caption is printed under."""
    return max((n for n in sheet.lines if label.top - 14 <= n.y <= label.middle and _over(n, label)), key=lambda n: n.y, default=None)


def _below(sheet: _Sheet, label: _Label) -> list[Line]:
    return sorted((n for n in sheet.lines if 2 < n.y - label.bottom <= 45 and _over(n, label)), key=lambda n: n.y)


def _caption(sheet: _Sheet, line: Line) -> _Label | None:
    """What is printed right under a line."""
    return next((label for label in sheet.labels if label.top - 14 <= line.y <= label.middle and _over(line, label)), None)


# Places to sign -------------------------------------------------------------------

def _places(sheet: _Sheet) -> list[_Place]:
    sure, headed = [], []
    for label in sheet.labels:
        behind = [other for other in sheet.labels if other.row == label.row and other.x0 > label.x1]
        dated = any(_DATE.match(other.words) and other.x0 > label.x1 and -12 < other.middle - label.middle < 30 for other in sheet.labels)
        party = _is_a_role(label) and not _OTHER_USE.search(label.words) or _HANDED_ON.match(label.words)
        if _is_optional(sheet, label):
            continue
        beside = _beside(sheet, label)
        if label.words == "x" and not beside:
            continue  # a mark in a box
        column = _column(sheet, label, behind) if not beside and _asks_to_sign(label) else []
        if column:
            sure += column
            continue
        if _asks_to_sign(label):
            line = _line_for(sheet, label)
            box = _room(sheet, line, label) if line else _box_around(sheet, label) or _around(sheet, label, behind)
            sure.append(_Place(label, _who(sheet, label, line), line, box))
        elif _HEADING.match(label.words) or party and dated:
            under = None if party else next((n for n in _below(sheet, label) if not _is_for_something_else(sheet, n)), None)
            line = beside or under
            if line and not _asks_in_front(sheet, line):
                headed.append(_Place(label, label.text, line, _room(sheet, line, label if beside else None)))

    taken, sure = {p.line for p in sure if p.line}, [p for p in sure if not _is_for_a_witness(p)]
    kept = list(sure)
    for place in _over_a_name(sheet) + headed:  # a name says more than a heading, so it comes first
        if place.line not in taken and not _signs_further_down(sheet, place, sure):
            taken.add(place.line)
            kept.append(place)
    return [place for place in kept if not _is_for_a_witness(place)]


def _over_a_name(sheet: _Sheet) -> list[_Place]:
    """The lines with a person or a party printed under them."""
    found = []
    for line in sheet.lines:
        under = _caption(sheet, line)
        low_enough = line.y > 0.35 * sheet.height or len(sheet.rows) < 15
        if not under or not low_enough or not _is_a_signer(sheet.rows, under) or _is_optional(sheet, under) or _is_underline(sheet, line) or _asks_in_front(sheet, line):
            continue
        if any(other.x1 - other.x0 > line.x1 - line.x0 and _caption(sheet, other) == under for other in sheet.lines):
            continue  # the flourish under a signature
        found.append(_Place(under, _with_its_party(sheet, under, under.text), line, _room(sheet, line, under)))
    return found


def _is_for_a_witness(place: _Place) -> bool:
    return bool(_WITNESS.search(f"{place.who} {place.label.text}"))


def _asks_to_sign(label: _Label) -> bool:
    return bool(_SIGN_HERE.match(label.words) or _SIGNS_FOR.match(label.text))


def _line_for(sheet: _Sheet, label: _Label) -> Line | None:
    """The line that belongs to "By:" or "Signature". It can be beside, over or under the word."""
    beside, above = _beside(sheet, label), _above(sheet, label)
    if beside or above and not (label.words in ("by", "bv") and _has_label_on_it(sheet, above)):
        return beside or above
    return next((n for n in _below(sheet, label) if not _is_for_something_else(sheet, n)), None)


def _has_label_on_it(sheet: _Sheet, line: Line) -> bool:
    return any(0 <= line.y - row.bottom <= 14 and c.text.endswith(":") and line.x0 - 8 <= c.x0 < line.x1 - 5 for row in sheet.rows for c in row.cells)


def _is_for_something_else(sheet: _Sheet, line: Line) -> bool:
    under = _caption(sheet, line)
    return bool(under and _OTHER_USE.search(under.words) and not _asks_to_sign(under)) or _asks_in_front(sheet, line)


def _asks_in_front(sheet: _Sheet, line: Line) -> bool:
    """True for the line behind "Date" or "Title"."""
    before = [label for label in sheet.labels if label.middle < line.y <= label.bottom + 7 and -5 <= line.x0 - label.x1 < 30]
    return any(_OTHER_USE.match(label.words) and not _asks_to_sign(label) for label in before)


def _column(sheet: _Sheet, label: _Label, behind: list[_Label]) -> list[_Place]:
    """The cells below "Signature" in a table such as "Party | Signature | Date", one for each party."""
    if not [other for other in sheet.labels if other.row == label.row and other != label]:
        return []
    sides = [s.y for s in sheet.sides if s.x0 <= label.middle <= s.x1]
    left = max((x for x in sides if x <= label.x0 + 3), default=label.x0 - 5)
    right = min([x for x in sides if x >= label.x1 - 3] or [other.x0 - 5 for other in behind] or [label.x1 + 150])
    across = sorted({n.y for n in sheet.edges if n.y > label.middle and n.x0 <= label.x0 + 3 and n.x1 >= label.x1 - 3})
    found = []
    for over, under in zip(across, across[1:]):
        named = [other for other in sheet.labels if over < other.middle < under and not left < other.x0 < right]
        if not 14 <= under - over <= 90 or not named:
            break
        party = next((n for n in named if _is_a_signer(sheet.rows, n)), None)
        if party:
            found.append(_Place(party, party.text, None, (left + 2, over, right - 2, under)))
    return found if len(found) >= 2 else []


def _is_a_role(label: _Label) -> bool:
    return bool(_ROLE.match(label.words)) and not re.search(r",.*\b[a-z]{4}", label.text)  # "Owner, before the work starts" is part of a sentence


def _is_a_signer(rows: list[Row], label: _Label) -> bool:
    """True for "Contractor" and "Ann Lee, District 1" under a line."""
    text = _BEFORE_A_NAME.sub("", label.text)
    words = label.words if text == label.text else fold(text).text
    name = text.partition(",")[0]
    if find_money(rows[label.row].text) or _OTHER_USE.search(words) or _NO_NAME.search(words) or len(words.split()) > 9:
        return False
    if _is_a_role(replace(label, text=text, words=words)):
        return True
    strange = [w for w in re.findall(r"[a-z]+", words) if w not in _BLOCK_WORDS and len(w) >= 3]
    return bool(_PERSON.match(text)) and not re.search(r"\d", name) and not re.search(r"\b\d{5}\b", text) and len(strange) >= (2 if len(name.split()) > 4 else 1)


def _is_underline(sheet: _Sheet, line: Line) -> bool:
    """True when the line only underlines the words on it."""
    return any(-5 <= line.y - label.bottom <= 4 and _over(line, label) and label.x1 - label.x0 > 0.8 * (line.x1 - line.x0) for label in sheet.labels)


def _is_optional(sheet: _Sheet, label: _Label) -> bool:
    """True when the line, or the heading over it, says "when required"."""
    over = [c for row in sheet.rows[max(0, label.row - 4): label.row + 1] for c in row.cells if c.x0 < label.x1 + 20 and c.x1 > label.x0 - 20]
    return any(_OPTIONAL.search(fold(c.text).text) for c in over)


def _signs_further_down(sheet: _Sheet, place: _Place, sure: list[_Place]) -> bool:
    """True when "By:" or "Signature" follows for the same party, so that this line only takes its name."""
    line, row = place.line, place.label.row
    if any(p.label.row == row and 0 < p.label.x0 - line.x0 and p.label.x0 - line.x1 < 60 for p in sure):
        return True
    caption = _caption(sheet, line)
    after = max(row, caption.row if caption else 0)
    for label in sheet.labels:
        if label.row <= after or not (label.x0 < line.x1 and label.x1 > line.x0 - 5):
            continue
        if any(p.label == label for p in sure):
            return label.words != "x"  # that one stands before a line of its own
        if _DATE.match(label.words) or _HEADING.match(label.words) or _is_a_signer(sheet.rows, label):
            return False
    return False


def _without_a_label(sheet: _Sheet, places: list[_Place], ink: _Ink) -> list[_Place]:
    """Lines on a scan that were signed right across their label, so that the label could not be read.

    Somebody has written on them, nothing legible is printed at them, and they lie level
    with another place to sign or exactly over or under one.
    """
    found = []
    for line in sheet.lines:
        at_it = [_caption(sheet, line), *(n for n in sheet.labels if n.middle < line.y <= n.bottom + 7 and line.x0 - 60 < n.x0 < line.x1 - 15)]
        legible = [label for label in at_it if label and label != _date_under(sheet, line)]
        if any(p.line == line for p in places) or any(_asks_to_sign(label) or re.search("[a-z]{3}", label.words) for label in legible):
            continue
        for near in (p for p in places if p.line):
            level = abs(near.line.y - line.y) < 6 and abs((near.line.x1 - near.line.x0) - (line.x1 - line.x0)) < 12
            stacked = abs(near.line.x0 - line.x0) < 20 and abs(near.line.x1 - line.x1) < 12
            left, *rest = _room(sheet, line, None)
            box = (min(left, near.box[0]) if stacked else left, *rest)
            if (level or stacked) and ink.has_writing(box):
                found.append(_Place(near.label, "no legible name", line, box))
                break
    return found


# Where the ink would be -------------------------------------------------------------

def _room(sheet: _Sheet, line: Line, label: _Label | None) -> tuple[float, float, float, float]:
    """The space over a line, and behind its label when the line runs on under that."""
    left = line.x0
    if label and label.middle < line.y <= label.bottom + 7 and (line.x0 < label.x0 + 10 or line.x0 > label.x1):
        left = min(label.x1 + 2, line.x1 - 40)  # a dashed line can seem to begin only where the signature ends
    elif label and label.middle >= line.y:
        left = min(line.x0, max(label.x0, line.x0 - 40))  # a signature can hide where a dotted line begins
    over = [n.y + 2 for n in sheet.lines + sheet.edges if 4 < line.y - n.y < _ROOM and n.x0 < line.x1 and n.x1 > line.x0]
    over += [label.bottom] if label and label.bottom + 7 < line.y else []
    date = _date_under(sheet, line)
    return left, max([line.y - _ROOM, *over]), date.x0 - 5 if date else line.x1, line.y + 3


def _date_under(sheet: _Sheet, line: Line) -> _Label | None:
    """The word "Date" under the right half of a line that is there for the signature and the date."""
    return next((n for n in sheet.labels if _DATE.match(n.words) and n.top - 14 <= line.y <= n.middle and (line.x0 + line.x1) / 2 < n.x0 < line.x1), None)


def _box_around(sheet: _Sheet, label: _Label) -> tuple[float, float, float, float] | None:
    """The free part of the box that a label is printed in, or the box beside it when it fills its own."""
    over = max((n.y for n in sheet.edges if n.y <= label.top + 3 and n.x0 <= label.x0 + 3 and n.x1 >= label.x0 + 10), default=None)
    under = min((n.y for n in sheet.edges if n.y >= label.bottom - 3 and n.x0 <= label.x0 + 3 and n.x1 >= label.x0 + 10), default=None)
    sides = sorted(s.y for s in sheet.sides if s.x0 <= label.middle <= s.x1)
    left, right = max((x for x in sides if x <= label.x0 + 3), default=None), [x for x in sides if x >= label.x1 - 3]
    if None in (over, under, left) or not right or under - over > 90:
        return None
    if max(under - label.bottom, label.top - over) >= 9:
        if under - label.bottom >= label.top - over:
            return left + 2, label.bottom, right[0] - 2, under
        return left + 2, over, right[0] - 2, label.top
    if right[0] - label.x1 >= 50:
        return label.x1 + 2, over, right[0] - 2, under
    return (right[0] + 2, over, right[1] - 2, under) if len(right) > 1 else None


def _around(sheet: _Sheet, label: _Label, behind: list[_Label]) -> tuple[float, float, float, float]:
    """Neither a line nor a box: the space behind the label and over it, up to the next label."""
    right = min([other.x0 - 4 for other in behind if not _PERSON.match(other.text)] + [label.x0 + 200])
    return label.x0 - 2, label.top - _ROOM, right, label.bottom + 2


def _who(sheet: _Sheet, label: _Label, line: Line | None) -> str:
    """The person or party a "By:" is for: from its own words, those in front of its line, under it or over it."""
    if party_in(label.text):
        return label.text  # "Contractor (signature)"
    if line:
        for other in sheet.labels:
            if other != label and other.top < line.y <= other.bottom + 7 and 0 <= line.x0 - other.x1 < 30 and _is_a_role(other):
                return other.text
    under = [other for other in sheet.labels if other.row == label.row + 1 and _in_its_column(other, label)]
    over = [other for other in _over_it(sheet, label) if other.row >= label.row - 12 and _in_its_column(other, label)]
    return _with_its_party(sheet, label, next((other.text for other in under + over if _names_a_party(sheet, other)), "")) or label.text


def _names_a_party(sheet: _Sheet, label: _Label) -> bool:
    """True for a role, a person or a heading such as "ACCEPTED BY" and "Contractor: Hale Paving, Inc."."""
    if _asks_to_sign(label):
        return False
    heading = _HEADING.match(label.words) or _HANDED_ON.match(label.words) or _BY_WHOM.match(label.words) and party_in(label.text)
    company = re.match(rf"{_PARTY}: ", label.words) and party_in(label.text.partition(":")[2])
    return bool(heading or company or _is_a_role(label) and "/" not in label.words or _is_a_signer(sheet.rows, label))


def _over_it(sheet: _Sheet, label: _Label) -> list[_Label]:
    """The labels in the 160 points over this one, the nearest first."""
    return sorted((other for other in sheet.labels if other.row < label.row and label.top - other.top < 160), key=lambda other: -other.row)


def _in_its_column(other: _Label, label: _Label) -> bool:
    return other.x0 < label.x1 + 60 and other.x1 > label.x0 - 5 and abs(other.top - label.top) < 160


def _with_its_party(sheet: _Sheet, label: _Label, name: str) -> str:
    """A person's name with the party over it, so that "Ann Lee" under "OWNER" becomes "Ann Lee, OWNER".

    The party can also stand alone at the left, over a whole row with "Name", "Signature" and "Date".
    """
    if party_in(name):
        return name
    for other in _over_it(sheet, label):
        alone = other.x1 < label.x0 and label.top - other.top < 60 and not any(n.row == other.row and n != other for n in sheet.labels)
        if (alone or _in_its_column(other, label)) and _names_a_party(sheet, other) and party_in(other.text):
            return f"{name}, {other.text}" if name else other.text
    return name


# Ink --------------------------------------------------------------------------------

class _Ink:
    """What is dark on the page, to be asked for handwriting."""

    def __init__(self, grey: np.ndarray, sheet: _Sheet, scanned: bool) -> None:
        self.dark = grey < 150
        for line in sheet.lines + sheet.edges:
            _erase(self.dark, line)
        for line in sheet.sides:
            _erase(self.dark.T, line)
        self.print = list(_printed(sheet))
        self.scanned = scanned

    def has_writing(self, box: tuple[float, float, float, float]) -> bool:
        """True when the box holds strokes the size of handwriting that are not printed words.

        A signature often runs across a caption or a label, so each stroke is looked at as
        a whole, also where it leaves the box. A scan has specks on it too, so there the
        strokes have to be larger.
        """
        x0, top, x1, bottom = (max(0, int(v * _ZOOM)) for v in box)
        around = self._strokes(max(0, x0 - 14), max(0, top - 8), x1 + 14, bottom + 22)
        if any(c - a > box[2] - box[0] + 12 or d - b > box[3] - box[1] + 24 for a, b, c, d in around):
            around = self._strokes(x0 + 2, top + 2, x1 - 2, bottom)  # they hang together with a frame or a shaded heading, so only look inside
        wide, tall = (11, 9) if self.scanned else (8, 7)
        for stroke in around:
            w = min(stroke[2], box[2]) - max(stroke[0], box[0])
            h = min(stroke[3], box[3]) - max(stroke[1], box[1])
            if (w > wide and h > 4 or h > tall and w > 3) and not any(_covers(word, stroke) for word in self.print):
                return True
        return False

    def _strokes(self, left: int, top: int, right: int, bottom: int) -> list[tuple[float, float, float, float]]:
        """The boxes of all strokes in a part of the picture, in points on the page."""
        return [((left + a) / _ZOOM, (top + b) / _ZOOM, (left + c) / _ZOOM, (top + d) / _ZOOM) for a, b, c, d in _strokes(self.dark[top:bottom, left:right])]


def _printed(sheet: _Sheet) -> Iterator[tuple[float, float, float, float]]:
    """The boxes of printed words. Words side by side share one, as a scan only gives rough places for them."""
    for cell in (c for row in sheet.rows for c in row.cells):
        run: list[Word] = []
        for word in [*cell.words, None]:
            if word and word.clear and word.text.strip("_"):
                run.append(word)
            elif run:
                yield _at_its_line(sheet, run)
                run = []


def _at_its_line(sheet: _Sheet, run: list[Word]) -> tuple[float, float, float, float]:
    """The box of some printed words. A caption ends at the line over it, and a label where its line begins."""
    x0, top, x1, bottom = run[0].x0, min(w.top for w in run), run[-1].x1, max(w.bottom for w in run)
    middle = (top + bottom) / 2
    for line in sheet.lines:
        if top < line.y <= middle and line.x0 < x1 and line.x1 > x0:
            top = line.y
        elif middle < line.y <= bottom + 7 and x0 + 10 < line.x0 < x1 and re.search(r":$|^by$", run[-1].text, re.I):
            x1 = line.x0
    return x0, top, x1, bottom


def _covers(word: tuple[float, float, float, float], stroke: tuple[float, float, float, float]) -> bool:
    """True when most of the stroke lies on the word."""
    w = min(word[2], stroke[2]) - max(word[0], stroke[0])
    h = min(word[3], stroke[3]) - max(word[1], stroke[1])
    return w > 0 and h > 0 and w * h > 0.6 * (stroke[2] - stroke[0]) * (stroke[3] - stroke[1])


def _erase(ink: np.ndarray, line: Line) -> None:
    """Take a line out and leave the strokes that cross it."""
    top, bottom, left, right = int(line.top * _ZOOM) - 1, int(line.bottom * _ZOOM) + 2, int(line.x0 * _ZOOM), int(line.x1 * _ZOOM) + 1
    if top < 2 or bottom + 2 > ink.shape[0]:
        return
    crossed = ink[top - 2, left:right] | ink[bottom + 1, left:right]
    ink[top:bottom, left:right] &= crossed


def _is_signed(place: _Place, rows: list[Row], ink: _Ink) -> bool | None:
    """Whether somebody signed. None for a typed name without a date, which can be either, and for "N/A" on the line."""
    left, top, right, bottom = place.box
    bottom = place.line.y if place.line else bottom
    on_it = [w for row in rows for c in row.cells for w in c.words if top < (w.top + w.bottom) / 2 < bottom and left - 2 < (w.x0 + w.x1) / 2 < right]
    typed = " ".join(w.text for w in on_it if w.clear)
    if _NOT_NEEDED.match(typed):
        return None
    if _TYPED.search(typed) or ink.has_writing(place.box):
        return True
    name = _LEADS_IN.sub("", typed)
    if _PERSON.match(name) and not is_only_a_post(name):
        below = [c.text for row in rows if -4 <= row.top - top <= 80 for c in row.cells if c.x0 < right and c.x1 > left]
        twice = any(name.lower() in text.lower() for text in below if text.strip() != typed)  # on the line, and printed under it once more
        return True if twice or any(find_dates(text) for text in below) else None
    return False


def _strokes(ink: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Left, top, right and bottom of everything that hangs together."""
    boxes: list[list[int]] = []
    owner: list[int] = []

    def root(i: int) -> int:
        while owner[i] != i:
            i = owner[i]
        return i

    before: list[tuple[int, int, int]] = []
    for y, pixels in enumerate(ink):
        here = []
        for a, b in zip(*(part.tolist() for part in _runs(pixels))):
            touching = {root(i) for c, d, i in before if c <= b and d >= a}
            if touching:
                mine = min(touching)
                for i in touching - {mine}:
                    owner[i] = mine
                    boxes[mine] = [min(boxes[mine][0], boxes[i][0]), min(boxes[mine][1], boxes[i][1]), max(boxes[mine][2], boxes[i][2]), max(boxes[mine][3], boxes[i][3])]
                boxes[mine] = [min(boxes[mine][0], a), boxes[mine][1], max(boxes[mine][2], b), y + 1]
            else:
                mine = len(owner)
                owner.append(mine)
                boxes.append([a, y, b, y + 1])
            here.append((a, b, mine))
        before = here
    return [tuple(box) for i, box in enumerate(boxes) if owner[i] == i]
