"""What a reader found and how good the evidence for it is.

A reader does not return one answer. It returns every candidate it came across, each
with a score, the kind of evidence and the line it was found on. settle() then picks
the winner and remembers how it won. That last part is what confidence is based on.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from .labels import is_address
from .layout import Document, Row
from .parse import Found, writes_day_first
from .sections import Section, row_weights, split
from .wording import fold, ticked


@dataclass
class Candidate:
    value: object
    score: float
    basis: str          # "label", "wording", "worked out", "blank" or "open"
    row: int
    quote: str


@dataclass
class Reading:
    """The answer for one field.

    evidence is one of
      confirmed   printed in more than one place, or proved by the contract sums
      label       printed once, next to its label
      wording     read out of a sentence
      worked out  not printed, but it follows from other figures
      contested   another value has nearly as much support
      blank       the form asks for it and the space is empty
      open        the document says it is still to be decided
      unread      the document has a word about it, but no value could be read
      absent      no sign of it
    """

    value: object = None
    evidence: str = "absent"
    page: int | None = None
    quote: str = ""
    rivals: list = field(default_factory=list)              # values with nearly as much support
    seen: list[Candidate] = field(default_factory=list)     # the best line for every value that has any, the best of all first


@dataclass
class Paragraph:
    """Lines of running text that belong together, without the options nobody ticked."""

    text: str
    first: int
    last: int


class Context:
    """The document plus the things every reader needs to know about it."""

    def __init__(self, doc: Document) -> None:
        self.doc = doc
        self.rows: list[Row] = doc.rows
        self.parts: list[Section] = split(doc)
        self.weight: list[float] = row_weights(doc, self.parts)
        self.day_first: bool = writes_day_first(doc.text)
        self.paragraphs: list[Paragraph] = list(_paragraphs(self.rows))
        self.running = frozenset(i for p in self.paragraphs for i in range(p.first + 1, p.last + 1))

    def part_of(self, row: int) -> Section:
        return next(p for p in self.parts if p.start <= row < p.end)

    def pieces(self) -> Iterable[tuple[int, int, str]]:
        """First row, last row and text of every paragraph, with table rows taken cell by cell."""
        for part in self.paragraphs:
            cells = self.rows[part.first].cells
            if part.first == part.last and len(cells) > 1:
                yield from ((part.first, part.last, ticked(c.text)) for c in cells)
            else:
                yield part.first, part.last, part.text

    def candidate(self, value: object, score: float, basis: str, row: int, quote: str = "") -> Candidate:
        return Candidate(value, score + self.weight[row], basis, row, (quote or self.rows[row].text)[:300])


_ITEM_LETTER = re.compile(r"^\s*\(?\w[.)]\s+")
_BOX_FIRST = re.compile(r"^\s*[\[(]\s*[xX]?\s*[\])]")
_FIELD = re.compile(r"^\s*[A-Z][\w /.'()&#-]{2,40}:\s+\S")  # "New completion date: June 29, 2025"
_NEW_ITEM = re.compile(r"^\s*(?:\(?[a-zA-Z0-9]{1,2}[.)]|[-*\u2022]|\[.?\]|\(.?\))\s")


# How the second half of a word starts when it was broken at the end of a line, as in "instal-" and "lation".
_BROKEN_OFF = re.compile(r"(?!cement|action)(?:[a-z]{0,2}(?:tion|sion|ment)s?|(?:sary|ture|crete|rial|ance|ence|able|ible|age|ing|ed|er|ly|al|ity|ive|ous|ical)s?)\b")


def join_lines(text: str, line: str) -> str:
    """Put the next line behind a text. "instal-" and "lation" become one word, "ductile-" and "iron" keep the hyphen."""
    if not re.search(r"\w-$", text):
        return f"{text} {line}"
    return (text[:-1] if _BROKEN_OFF.match(line) else text) + line


def _paragraphs(rows: list[Row]) -> Iterable[Paragraph]:
    group: list[int] = []

    def finish() -> Paragraph:
        text = ticked(rows[group[0]].text)
        for i in group[1:]:
            line = ticked(rows[i].text if len(rows[i].cells) == 1 else rows[i].cells[0].text)
            text = join_lines(text, line)
        said = re.sub(r"\s+", " ", text)
        over = group[0]
        while over and _BOX_FIRST.match(rows[over].text):
            over -= 1
        if over < group[0] and not is_address(rows[over].text):
            said = f"{rows[over].text} {_ITEM_LETTER.sub('', said)}"  # the boxes answer the line above them
        return Paragraph(said, group[0], group[-1])

    for i, row in enumerate(rows):
        if group:
            last = rows[group[-1]]
            height = max(last.bottom - last.top, 0.9)
            joins = (
                row.page == last.page
                and row.top - last.bottom < 0.7 * height
                and len(last.text) >= 38
                and len(last.cells) < 4
                and (len(row.cells) == 1 or _ends_a_sentence(last, row))
                and not last.text.rstrip().endswith(":")
                and not _NEW_ITEM.match(row.text)
                and not (_FIELD.match(row.text) and (_FIELD.match(last.text) or last.text.rstrip().endswith(".")))
                and not re.match(r"\s*\d+\s+[A-Z]", row.text)  # a street address or a line of a table
            )
            if not joins:
                yield finish()
                group = []
        group.append(i)
    if group:
        yield finish()


def _ends_a_sentence(last: Row, row: Row) -> bool:
    """True for the last words of a sentence that share their line with something else."""
    first = row.cells[0]
    return len(last.cells) == 1 and bool(re.match(r"[a-z]{3}", first.text)) and not re.search(r"[.:;]$", last.text) and abs(first.x0 - last.cells[0].x0) < 3


def sentences(text: str) -> list[str]:
    return re.split(r"(?<=[a-z0-9)][.;!])\s+(?=[A-Z(])", text)


_FROM_TO = re.compile(r"(?<=\d)( ?)[-\u2013\u2014]\1(?=[$£€]?\d)")  # "8,600.00-9,400.00"
_TO_THE_HIGH_END = re.compile(r"(?:or |and )?(?:up )?(?:to|thru|through|/)(?: an?)?(?: (?:max|maximum|limit|high)(?: of)?)?")
_AT_LEAST = re.compile(r"\b(?:at least|(?:not?|never) less than|minimum(?: of)?|starting (?:at|from)|upwards? of)\W*$")
_OR_MORE = re.compile(r"^\W*(?:or more|or higher|or longer|and up|at least|minimum|at a minimum)\b")
_SUM_TO_DO = ("+", "plus", "less", "minus")  # "$9,900.00 less $1,300.00" is neither of the two
_EACH = re.compile(r"^\s*/|^\W*(?:per|each|apiece|an? (?:day|week|month|hour|piece))\b")


def give_up_ranges(candidates: list[Candidate], find: Callable[[str], list[Found]]) -> None:
    """A price or a time that is only given as a range is still open, unless another line prints the figure on its own."""
    loose = [bool(c.value) and _is_in_a_range(c.quote, c.value, find) for c in candidates]
    firm = {abs(c.value) for c, in_a_range in zip(candidates, loose) if c.value and not in_a_range}
    for c, in_a_range in zip(candidates, loose):
        if in_a_range and abs(c.value) not in firm:
            c.value, c.basis = None, "open"


def _is_in_a_range(text: str, value: float, find: Callable[[str], list[Found]]) -> bool:
    """True when the figure is one end of a range, as in "$8,600.00 to $9,400.00", or only the least that it can be."""
    text = _FROM_TO.sub(" to ", text)
    figures = [(m, abs(m.value)) for m in find(text)]
    for (first, one), (second, other) in zip(figures, figures[1:]):
        if abs(value) not in (one, other) or one == other or "=" in text[second.end:]:
            continue
        before, between = fold(text[: first.start]).text, fold(text[first.end: second.start]).text.strip(" ,.;:(") or text[second.start]
        if between == "and" and re.search(r"\bbetween\W*$", before) or abs(value) == one and (between in _SUM_TO_DO or between == "to" and one > other):
            return True
        if max(one, other) > 4 * min(one, other):
            continue  # "adds $8,600.00 to $100,000.00"
        if between == "or" and not _EACH.match(fold(text[second.end:]).text) or _TO_THE_HIGH_END.fullmatch(between) and (one < other or re.search(r"\bfrom\W*$", before)):
            return True
    return any(size == abs(value) and (_AT_LEAST.search(fold(text[: m.start]).text) or _OR_MORE.match(fold(text[m.end:]).text)) for m, size in figures)


TOO_WEAK = 1.3
BESIDE_A_LABEL = 1.25  # a value at another label still answers an empty label when its score is less than this much lower
IN_THE_TEXT = 0.55     # the same for a value in a sentence or on a line of its own


_A_SUM = re.compile(r"[-(\s]*(?:[$£€]\s*\d[\d., ]*|\d{1,3}(?:,\d{3})+(?:\.\d\d)?|\d+\.\d\d)[\s)-]*")


def ends_in_a_sum(row: Row) -> bool:
    """True for a line such as "Change Order No. 1 (05/06/2025)   $2,350.00". What stands in it belongs to that sum."""
    return len(row.cells) > 1 and bool(_A_SUM.fullmatch(row.cells[-1].text))


def settle(context: Context, candidates: list[Candidate], same=None) -> Reading:
    """Choose between candidates and describe the evidence for the winner."""
    same = same or (lambda a, b: a == b)
    candidates = [c for c in candidates if c.score >= TOO_WEAK]
    stated = [c for c in candidates if c.value is not None]
    empty = [c for c in candidates if c.value is None]

    groups: list[list[Candidate]] = []
    for c in sorted(stated, key=lambda c: -c.score):
        group = next((g for g in groups if same(g[0].value, c.value)), None)
        if group is None:
            groups.append([c])
        elif all(abs(c.row - other.row) > 0 for other in group):
            group.append(c)

    form = max((context.weight[c.row] for c in stated), default=0.0)

    def strength(group: list[Candidate]) -> float:
        """The best score, and a little more when the value turns up again. Letters behind the form that only repeat each other get nothing extra."""
        on_the_form = any(context.weight[c.row] >= form for c in group)
        return group[0].score + 0.3 * min(len(group) - 1, 2) * on_the_form

    groups.sort(key=lambda g: -strength(g))
    if empty:
        gap = max(empty, key=lambda c: c.score)
        home = context.part_of(gap.row)

        def answers(c: Candidate) -> bool:
            """True for a value in the same part of the file that is nearly as plain as the question. "To be determined" is an answer already."""
            behind = BESIDE_A_LABEL if c.basis == "label" and gap.basis != "open" else IN_THE_TEXT
            return home.start <= c.row < home.end and c.score > gap.score - behind

        answered = [g for g in groups if strength(g) > gap.score or any(answers(c) for c in g)]
        if not answered:
            return Reading(None, gap.basis, context.rows[gap.row].page, gap.quote, [g[0].value for g in groups[:2]])
        groups = answered
    if not groups:
        return Reading()

    best = groups[0]
    rivals = [g[0].value for g in groups[1:] if strength(best) - strength(g) < 0.45]
    if rivals:
        evidence = "contested"
    elif len(best) > 1 and best[0].basis in ("label", "wording") and best[1].basis != "contested":
        evidence = "confirmed" if any(c.basis == "label" for c in best) else "wording"
    else:
        evidence = best[0].basis
    return Reading(best[0].value, evidence, context.rows[best[0].row].page, best[0].quote, rivals, [g[0] for g in groups])


def same_words(a: str, b: str) -> bool:
    """True when one name contains the other, ignoring case and punctuation."""
    first, second = (set(re.findall(r"[a-z0-9]+", t.lower())) for t in (a, b))
    return bool(first and second) and (first <= second or second <= first)
