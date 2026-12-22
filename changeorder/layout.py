"""A document as rows of cells, whether it came from a PDF, a scan or pasted text.

Forms put a value to the right of its label or underneath it, so the position of
the words matters as much as the words. Everything downstream works on this one
shape and does not care where the text came from.
"""

from __future__ import annotations

import csv
import re
import textwrap
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from functools import cached_property

from .exports import json_to_form
from .pasted import align_rows
from .wording import VOCABULARY


csv.field_size_limit(10**8)  # pasted text can come without a single line break


class Unreadable(Exception):
    """The file is not something this program can read."""


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    x1: float
    top: float = 0.0
    bottom: float = 0.0
    clear: bool = True  # False for something on a scan that may be handwriting and not print


@dataclass
class Cell:
    words: list[Word]

    @property
    def x0(self) -> float:
        return self.words[0].x0

    @property
    def x1(self) -> float:
        return self.words[-1].x1

    @cached_property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


@dataclass
class Row:
    cells: list[Cell]
    page: int
    top: float
    bottom: float

    @cached_property
    def text(self) -> str:
        return "   ".join(c.text for c in self.cells)


@dataclass(frozen=True)
class Signature:
    who: str
    signed: bool


@dataclass
class Page:
    number: int
    rows: list[Row]
    source: str = "text"          # "text", "pdf" or "ocr"
    signatures: list[Signature] = field(default_factory=list)  # places to sign, found in the picture of the page
    image: Callable | None = None  # draws the page, only set when a model may need to look at it

    @cached_property
    def text(self) -> str:
        return "\n".join(r.text for r in self.rows)


@dataclass
class Document:
    pages: list[Page]
    problems: list[str] = field(default_factory=list)  # parts of the file that could not be read

    @cached_property
    def rows(self) -> list[Row]:
        return [r for p in self.pages for r in p.rows]

    @cached_property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages)

    @property
    def is_empty(self) -> bool:
        return not re.search(r"\w{3}", self.text)


_STUCK = re.compile(r"(?<=\w)\.{2,}(?=\w)|(?<=\b[Cc]\.[Oo]\.)(?=[Nn][OoRr]\b)|(?<=\b[Nn][\u00b0\u00ba])(?=\w)")


def close_up(words: list[Word]) -> list[Word]:
    """Join letters that were spaced out for effect, as in "C H A N G E", and part "CHG NO...0044" and "N°7"."""
    out: list[Word] = []
    if any(_STUCK.search(w.text) for w in words):
        words = [part for w in words for part in _parted(w)]
    i = 0
    while i < len(words):
        j = i
        while j < len(words) and re.fullmatch(r"[A-Z0]", words[j].text):
            j += 1
        if j - i >= 4:
            out.append(replace(words[i], text="".join(w.text for w in words[i:j]), x1=words[j - 1].x1))
            i = j
        else:
            out.append(words[i])
            i += 1
    return out


def _parted(word: Word) -> list[Word]:
    step = (word.x1 - word.x0) / len(word.text)
    ends = [m.end() for m in _STUCK.finditer(word.text)]
    return [replace(word, text=word.text[a:b], x0=word.x0 + a * step, x1=word.x0 + b * step) for a, b in zip([0, *ends], [*ends, len(word.text)])]


_BOXES = str.maketrans({"\u2610": "[ ]", "\u25a1": "[ ]", "\u25fb": "[ ]", "\u53e3": "[ ]", "\u2611": "[X]", "\u2612": "[X]", "\u2713": "[X]", "\u2714": "[X]"})
_BOX_IN_BRACKETS = re.compile(r"[\[(] ?(\[X\]) ?[\])]")  # what the line above makes of "[\u2713]"
_DIGITS_ONLY = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1"})


_SLIPS = {"tbe": "the", "thc": "the", "tlie": "the", "ofthe": "of the", "tbis": "this", "tliis": "this", "witb": "with", "witli": "with", "frorn": "from", "tirne": "time"}

_SCANNED_DIGIT = r"[\dOolISB]"
_DAMAGED_SUM = re.compile(rf"[($-]*(?=.*\d.*\d){_SCANNED_DIGIT}{{1,3}}(?:(?:,{_SCANNED_DIGIT}{{3}})+(?:\.{_SCANNED_DIGIT}{{2}})?|\.{_SCANNED_DIGIT}{{2}})[).,;]*")

# A word with one or two stray digits in it. A digit at the end only counts after
# small letters, so that "PCO1" keeps its number, and so does "Phase1".
_DAMAGED_WORD = re.compile(
    r"(?!(?:phase|level|unit|area|lot|bldg|building|room|floor|zone|stage|line|bay|pier|door|type|item|part|option|alt|rev|sheet|no|bid|stair|tower|wing|site|block)[01]\b)"
    r"(?=\D*[01]\D*[01]?\D*$)(?=(?:.*[A-Za-z]){3})(?:[A-Za-z01]{3,}[A-Za-z]|[A-Za-z01]*[a-z]{2}[01])[.,;:)]*", re.I)
_SURE_SIGN = re.compile(r"[A-Za-z]*[a-z][01][a-z]+[a-z.,;:)]*|(?=.*\d.*\d)[(-]*\$[(-]*(?=.*[OolIB])[\dOolISB]{1,3}(?:,[\dOolISB]{3})*(?:\.[\dOolISB]{2})?[).,;]*")


def is_damaged(tokens: Iterable[str]) -> bool:
    """True when some word shows that the text came from a poor scan: "boi1er", "$9,31O.00", "C0NTRACT", "tbe"."""
    return any(t.lower() in _SLIPS and not t.isupper() or _SURE_SIGN.fullmatch(t) or _is_broken_form_word(t) for t in tokens)


def _is_broken_form_word(token: str) -> bool:
    """True for "C0NTRACT" and "1NVOICE", which are form words once the digits are letters again."""
    word = token.strip(".,;:()").lower()
    return len(word) >= 5 and bool(re.search(r"[01]", word)) and any(word.replace("0", "o").replace("1", letter) in VOCABULARY for letter in "il")


def mend(token: str) -> str:
    """Put right what a poor scan mixes up: "9,31O.00" and "O4/03/2025", but also "boi1er" and "C0NTRACT".

    Only for text that is_damaged. On a clean page "I95" is a road and "S2.01" a drawing.
    """
    slip = _SLIPS.get(token.lower())
    if slip:
        return slip.capitalize() if token[0].isupper() else slip
    if not re.search(r"\d", token) or not re.search(r"[A-Za-z]", token):
        return token
    if _DAMAGED_SUM.fullmatch(token):
        token = re.sub(r"^([(-]*)S(?=\d)", r"\1$", token)  # a dollar sign that was read as a letter
        return token.translate(_DIGITS_ONLY).replace("S", "5").replace("B", "8")
    if _DAMAGED_WORD.fullmatch(token):
        upper = token.upper() == token
        return token.replace("0", "O" if upper or token[0] == "0" else "o").replace("1", "I" if upper else "l")
    return re.sub(r"(?<![A-Za-z])[\dOolI]*\d[\dOolI]*(?![A-Za-z])", lambda m: m.group().translate(_DIGITS_ONLY), token)


# Pasted text ----------------------------------------------------------------

_PAGE_MARK = re.compile(r"^\W*(?:page|pg\.?|sheet)\s*\d+\s*(?:of|/)\s*\d+\W*$", re.I)
_TABLE_RULE = re.compile(r"^[\s|:+=-]+$")


_TABLE_LINE = re.compile(r"^\s*\|(?:[^|]*\|){2,}\s*$")
_KEY_VALUE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)*)\s?=(?!=)\s?(.*)$")
_INPUT_BOX = re.compile(r"\[ (?!\s*[xX]?\s*\])([^\[\]]*?) *\]")


def _split_line(line: str) -> list[Cell]:
    """Break a line into cells at tabs, pipes and runs of two or more spaces."""
    setting = _KEY_VALUE.match(line)
    if setting:  # an export such as CHG_NO=0021
        line = f"{setting[1].replace('_', ' ')}:    {setting[2]}"
    line = _INPUT_BOX.sub(lambda m: f"  {m[1]}  ", line.expandtabs(8))  # "[ TC 2025 339   ]" on a printed web form
    line = re.sub(r"\[ {4,}\]", "", line)
    if _TABLE_LINE.match(line):
        return _by_column(line.strip().strip("|").split("|"))
    cells = []
    for m in re.finditer(r"[^|\s](?:[^|]*?[^|\s])??(?=\s{2,}|\s*\||\s*$)", line):
        words = [Word(w.group(), m.start() + w.start(), m.start() + w.end()) for w in re.finditer(r"\S+", m.group())]
        if words:
            cells.append(Cell(close_up(words)))
    return cells


_CUT_SUM = re.compile(r"[$£€]\s?\d{1,3}(?:,\d{3})*$")


def _records(lines: Iterable[str], mark: str) -> list[list[str]]:
    """The fields of every line. "$5,000.00" stays whole, also when the export has forgotten the quotes around it."""
    records = []
    for fields in csv.reader((line for line in lines if line.strip()), delimiter=mark):
        whole: list[str] = []
        for text in fields:
            if mark == "," and whole and _CUT_SUM.search(whole[-1]) and re.match(r"\d{3}(?!\d)", text):
                whole[-1] += f",{text}"
            else:
                whole.append(text)
        records.append(whole)
    return records


def _as_form(lines: list[str], mark: str) -> list[str] | None:
    """An export with one record, a line of headings and a line of values, written out as a form."""
    records = _records(lines, mark)
    if len(records) != 2 or len(records[0]) != len(records[1]) or any(re.search(r"\d{3}", heading) for heading in records[0]):
        return None
    return [f"{heading.strip()}:    {value.strip()}" for heading, value in zip(*records) if heading.strip()]


def _by_column(parts: list[str]) -> list[Cell]:
    """Give every column its own stretch of the page so that values line up under headings.

    An empty box between two others is kept as "_", so that nobody reads the next
    label as the answer to the one before it.
    """
    while parts and not parts[-1].strip():
        parts = parts[:-1]
    cells = []
    for column, part in enumerate(parts):
        words, x = [], column * 1000
        for token in part.split() or ["_"]:
            words.append(Word(token, x, x + len(token)))
            x += len(token) + 1
        cells.append(Cell(close_up(words)))
    return cells


def _csv_mark(lines: list[str]) -> str | None:
    """The separator when most lines split into the same number of fields, four or more."""
    if max(map(len, lines)) > 100_000:
        return None  # no table has lines like that, and the csv module refuses them
    for mark in ",;\t":
        counts = [len(fields) for fields in _records(lines, mark)]
        usual = max(set(counts), key=counts.count) if counts else 0
        if len(counts) >= 2 and usual >= 4 and counts.count(usual) >= 0.6 * len(counts):
            return mark
    return None


_CHAT_LINE = re.compile(
    r"^\[?(?P<when>\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4}),?\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AaPp]\.?[Mm]\.?)?\]?(?:\s+-\s+|\s+|,)(?P<who>[A-Z][^:,\"]{1,40}?)(?::\s+|,)\"?(?P<said>.*?)\"?$")


def _open_up_chat(lines: list[str]) -> list[str]:
    """Write an exported chat the way emails look, with one From line for each run of messages."""
    out, last = [], None
    for line in lines:
        m = _CHAT_LINE.match(line)
        if not m:
            out.append(line)
            continue
        if (m["who"], m["when"]) != last:
            out += ["", f"From: {m['who']}   Sent: {m['when']}"]
            last = (m["who"], m["when"])
        else:
            out.append("")  # the next message of the same person starts a new paragraph
        out.append(m["said"])
    return out


def from_text(text: str) -> Document:
    """Build a document from pasted text."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ").replace("\ufeff", "")
    text = _BOX_IN_BRACKETS.sub(r"\1", text.translate(_BOXES))
    text = re.sub(r"(?m)^[ \t]*#{1,6}[ \t]+|\*\*|^[ \t]*>[ \t]?", "", text)  # markdown headings, bold and quoting
    text, complete = json_to_form(text)
    lines = [part for line in text.split("\n") for part in (textwrap.wrap(line, 1000) if len(line) > 5000 else [line])]
    if sum(bool(_CHAT_LINE.match(line)) for line in lines) >= 3:
        lines = _open_up_chat(lines)
    lines = align_rows(lines)
    mark = _csv_mark(lines)
    form = _as_form(lines, mark) if mark else None
    if form:
        lines, mark = form, None
    pages, rows, y = [], [], 0

    def close_page() -> None:
        nonlocal rows
        if rows:
            pages.append(Page(len(pages) + 1, rows))
        rows = []

    for line in lines:
        for i, part in enumerate(line.split("\f")):
            if i:
                close_page()
            y += 1
            if _TABLE_RULE.match(part) and not re.search(r"\w", part):
                continue
            cells = _by_column(*_records([part], mark)) if mark and part.strip() else _split_line(part)
            if cells:
                rows.append(Row(cells, len(pages) + 1, y, y + 0.9))
        if _PAGE_MARK.match(line):
            close_page()
    close_page()
    if is_damaged(text.split()):
        for cell in (c for page in pages for row in page.rows for c in row.cells):
            cell.words = [replace(w, text=mend(w.text)) for w in cell.words]
    return Document(pages, [] if complete else ["the JSON in this text is cut off or damaged, so look for values that are missing"])


# Words with positions, from a PDF or from character recognition -------------

def rows_from_words(words: list[Word], page: int, scanned: bool = False) -> list[Row]:
    """Group loose words into rows, then into cells."""
    lines: list[dict] = []
    damaged = scanned or is_damaged(w.text for w in words)
    for word in sorted(words, key=lambda w: ((w.top + w.bottom) / 2, w.x0)):
        text = _BOX_IN_BRACKETS.sub(r"\1", word.text.translate(_BOXES))
        word = replace(word, text=mend(text) if damaged else text)
        middle, height = (word.top + word.bottom) / 2, word.bottom - word.top
        for line in reversed(lines[-5:]):
            stamp = max(height, line["height"]) > 3 * max(min(height, line["height"]), 5)  # large letters across the lines of a form
            if not stamp and abs(line["middle"] - middle) < 0.45 * max(min(height, line["height"]), 5):
                line["words"].append(word)
                break
        else:
            lines.append({"middle": middle, "height": height, "words": [word]})

    rows = []
    for line in lines:
        cells: list[list[Word]] = []
        for word in sorted(line["words"], key=lambda w: w.x0):
            if cells and word.x0 - cells[-1][-1].x1 < 0.9 * line["height"]:
                cells[-1].append(word)
            else:
                cells.append([word])
        rows.append(Row([Cell(close_up(c)) for c in cells], page, min(w.top for w in line["words"]), max(w.bottom for w in line["words"])))
    return rows
