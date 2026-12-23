"""Where the words that a model quotes are printed, and what stands around them.

A quote is looked up by its letters and digits alone, because a model quietly closes
gaps and repairs what a scanner got wrong. Letters may differ here and there. Digits
may not. Every place knows the words in front of it, the heading over it, its sentence
and its line in the document, and the modules in proofs/ judge from these what it proves.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from functools import cached_property
from itertools import islice

from .evidence import Context
from .labels import find, is_header, is_label, opens_with_label
from .layout import Document, Row
from .parse import find_dates, find_money, tidy_order_number
from .readers.approval import read_status
from .wording import fold, speaks_to_a_program, ticked

LONGEST = 3000  # letters of a quote that are looked at. Nobody needs a page of text to prove one value
PLACES = 40     # places that are looked at for the same words

Place = tuple[int, int]  # start and end in the text, or the row and the number of a cell


@dataclass(frozen=True)
class Spot:
    """What a quote points at. A label and its value can be printed apart, which makes two places."""

    paper: Printed = field(repr=False, compare=False)
    places: tuple[Place, ...]
    quote: str  # what the model copied

    @cached_property
    def words(self) -> str:
        """What is printed there."""
        return "   ".join(self.paper.text[a:b] for a, b in self.places)

    @cached_property
    def lines(self) -> list[str]:
        """The whole lines that the words stand on."""
        return [self.paper.text[self.paper.line_start(a): self.paper.line_end(b)] for a, b in self.places]

    @cached_property
    def row(self) -> int | None:
        """The row on which the words begin, or their last piece when they are printed apart."""
        return self.paper.row_at(self.places[-1][0])

    @cached_property
    def lead(self) -> str:
        """What stands in front of the words on their line."""
        start = self.places[0][0]
        return self.paper.text[self.paper.line_start(start): start]

    @cached_property
    def _lines_before(self) -> str:
        start = self.places[0][0]
        return self.paper.text[self.paper.paragraph_at(start)[0]: start]

    @cached_property
    def _lines_behind(self) -> str:
        end = self.places[-1][1]
        return self.paper.text[end: max(self.paper.paragraph_at(end - 1)[1], end)]

    @cached_property
    def before(self) -> str:
        """The running text in front, from the start of the paragraph."""
        return _on_one_line(self._lines_before)

    @cached_property
    def behind(self) -> str:
        """The running text that follows, up to the end of the paragraph."""
        return _on_one_line(self._lines_behind)

    def texts(self) -> list[str]:
        """The printed words, once as they are and once with the letters in a number put right."""
        words = ticked(self.words).replace("_", " ")
        return list(dict.fromkeys([words, cleaned(words)]))

    def readings(self) -> list[str]:
        """The same, and the quote itself when all of it is printed here, because a model can read what a scanner garbled."""
        whole = len(bare(self.words)) >= 0.9 * len(bare(self.quote))
        return list(dict.fromkeys([*self.texts(), *([self.quote] if whole else [])]))

    def pieces(self) -> list[Spot]:
        """A place for every line, and for what stands in brackets, when the words are more than one of these."""
        found = [(a + m.start(), a + m.end()) for a, b in self.places for m in re.finditer(r"\([^()\n]*\w[^()\n]*\)|[^()\n]*\w[^()\n]*", self.paper.text[a:b])]
        return [Spot(self.paper, (piece,), self.paper.text[piece[0]: piece[1]]) for piece in found] if len(found) > 1 else []

    def with_more(self, wanted: re.Pattern) -> Spot:
        """The same words together with what is wanted, when that follows right behind them."""
        start, end = self.places[-1]
        more = wanted.match(self.paper.text[end: end + 200].replace("_", " "))
        return replace(self, places=(*self.places[:-1], (start, end + more.end()))) if more else self

    def label(self, at: int = 0, words: str = "") -> str:
        """The folded words right in front of a value, back to the next gap, the last sentence or the value before."""
        return self._in_front(at, words)[0]

    def named(self, at: int = 0, words: str = "") -> str:
        """What a value is called: the words in front of it, or the heading over it when those are only the value in the next column."""
        label, in_the_same_cell = self._in_front(at, words)
        spoken = bool(re.search(r"[a-z]{2}", label))
        if spoken and (in_the_same_cell or _heads(label) and not re.search(r"\n\s*$", words[:at])):
            return label
        over, in_a_table = self.paper.heading_at(self._place(at, words))
        return over if over and (in_a_table or not spoken) else label

    def names_in_front(self, at: int = 0, words: str = "") -> bool:
        """True when the words in front of a value stand in the same cell."""
        return self._in_front(at, words)[1]

    def _in_front(self, at: int, words: str) -> tuple[str, bool]:
        text = f"{self.lead}{words[:at]}"
        if not re.search(r"\w", text) and _RUNS_ON.search(self.paper.above(self.places[0][0]).rpartition("\n")[2]):
            text = self.before  # the sentence began on the line above
        text = _sentences(_after_the_last_value(text.replace("_", " ")))[-1]
        pieces = re.split(r"\s{3,}| \| |\n", "" if _IS_OVER.search(text) else text)
        spoken = [p for p in pieces if re.search(r"\w", p)]
        label = fold(_IN_A_KEY.sub(" ", spoken[-1])).text.strip(" .:") if spoken else ""
        if re.fullmatch(r"\W*(?:no|name|title|sum|amount|amt|id|dated?|status|state)\W*", label):
            label = f"{self.paper.section_over(self.places[0][0])} {label}".strip(" \"'")
        if spoken:
            label = f"{self.paper.begun_above(self._place(at, words))} {label}".strip()
        return label, bool(spoken) and spoken[-1] is pieces[-1]

    def heading(self, at: int = 0, words: str = "") -> str:
        """The folded heading of the column that a value stands in."""
        return self.paper.heading_at(self._place(at, words))[0]

    def heading_of_the_label(self, at: int = 0, words: str = "") -> str:
        """The folded heading over the label in front of a value: "Increase from earlier change orders:" over "Substantial completion:   0 days"."""
        own = self.paper._cell_at(self._place(at, words))
        return self.paper.heading_over((own[0], own[1] - 1))[0] if own and own[1] else ""

    def wrapped_label(self, at: int = 0, words: str = "") -> str:
        """The folded label beside a value when it goes on in the line below: "Change" over "requested by:"."""
        own = self.paper._cell_at(self._place(at, words))
        if not own or not own[1]:
            return ""
        first = own[0], own[1] - 1
        lines = [self.paper._text_of(cell).rstrip() for cell in (first, *self.paper._column(first, own[0] + 1, own[0] + 2)[:1])]
        return fold(" ".join(lines)).text.strip(" .:") if [line.endswith(":") for line in lines] == [False, True] else ""

    def beside(self, at: int, words: str) -> str:
        """The folded words behind a value in the same cell."""
        end = self.places[-1][1]
        return fold(re.split(r"\s{3,}|\n", f"{words[at:]}{self.paper.text[end: self.paper.line_end(end)]}")[0]).text

    def headings(self, at: int = 0, words: str = "") -> list[str]:
        """The folded headings of the column in a row with several sums."""
        row = self.paper.context.rows[self.row] if self.row is not None else None
        return self.paper.headings_over(self._place(at, words)) if row and sum(bool(find_money(c.text)) for c in row.cells) > 1 else []

    def columns(self) -> list[tuple[float, str]]:
        """Every sum on the line with the folded headings over it."""
        cells = self.paper.context.rows[self.row].cells if self.row is not None else []
        sums = [(k, _sum_of(cell.text)) for k, cell in enumerate(cells)]
        return [(value, " ".join(self.paper._headings_over((self.row, k)))) for k, value in sums if value]

    def over(self, at: int = 0, words: str = "") -> list[str]:
        """The folded cells of the column over a value, up to four rows above it, without the lines that run across the page."""
        own = self.paper._cell_at(self._place(at, words))
        cells = self.paper._column(own, max(0, own[0] - 4), own[0]) if own else []
        return [fold(self.paper._text_of(cell)).text for cell in cells if len(self.paper.context.rows[cell[0]].cells) > 1]

    def row_label(self) -> str:
        """The folded first cell of the row that the words stand on, when there is more than one."""
        cells = self.paper.context.rows[self.row].cells if self.row is not None else []
        return fold(cells[0].text).text.strip(" .:") if len(cells) > 1 else ""

    def front(self, at: int = 0, words: str = "") -> str:
        """The folded words of the sentence in front of a place in the words."""
        first = (words or self.words)[at: at + 1]
        said = ticked(_sentences(_on_one_line(f"{self._lines_before}{words[:at]}{first}").replace("_", " "))[-1])
        return fold(said[: len(said) - len(first)]).text

    def rear(self, at: int = 0, words: str = "") -> str:
        """The folded words of the sentence behind a place in the words."""
        last, line, more = words[max(at - 3, 0): at], *f"{words[at:]}{self._lines_behind}".partition("\n")[::2]
        line, *others = re.split(r"\s{3,}(?=[A-Z][\w /.&'#-]{1,40}:)", line, maxsplit=1)  # "Schedule impact: 4 days     Paid in full: No"
        place = self._place(at, words)
        if not others and not (_IS_AN_ANSWER.search(self.paper.text[self.paper.line_start(place): place]) and _A_NEW_STATEMENT.match(more)):
            line = f"{line}\n{more}"
        return fold(_sentences(_on_one_line(f"{last}{line}").replace("_", " "))[0][len(last):]).text

    @cached_property
    def passage(self) -> str:
        """The sentence, or the sentences, that the words belong to."""
        first = _sentences(self.before + self.words[:1])[-1][:-1]
        return ticked(f"{first}{self.words}{_sentences(self.words[-2:] + self.behind)[0][2:]}".replace("_", " "))

    def sentence(self) -> str:
        """The same, folded."""
        return fold(self.passage).text

    def sentence_before(self) -> str:
        """The folded sentence in front of that one."""
        said = _sentences(f"{self.paper.text_before(self.places[0][0])} {self.before}{self.words[:1]}")
        return fold(said[-2]).text if len(said) > 1 else ""

    def around(self) -> str:
        """Everything near the words, folded, for questions such as whether this is about time."""
        start = self.places[-1][0]
        own = self.paper.text[self.paper.line_start(start): start] if len(self.places) > 1 else ""  # in front of the last piece
        return fold(ticked(f"{self.paper.above(self.places[0][0])} {self.lead} {own} {self.words}".replace("_", " "))).text

    def left_on_the_line(self) -> int:
        """How many letters follow behind the words before the line ends."""
        end = self.places[-1][1]
        return self.paper.line_end(end) - end

    def near(self, count: int) -> list[Row]:
        """The rows around the words: so many above and as many below, on the same page."""
        rows, row = self.paper.context.rows, self.row
        return [] if row is None else [r for r in rows[max(0, row - count): row + count + 1] if r.page == rows[row].page and r is not rows[row]]

    def _place(self, at: int, words: str) -> int:
        """Where a piece of texts() stands in the document."""
        if len(words) != len(self.words):
            at = max(self.words.find(words[at: at + 8].strip()), 0)  # an option that nobody ticked was left out
        for start, end in self.places:
            if at <= end - start:
                return start + at
            at -= end - start + 3
        return self.places[-1][0]


_SENTENCE_END = re.compile(r"(?:(?<=[a-z0-9)\"'][.;!?])|(?<=[A-Z]{3}[.;!?])|(?<=[\d-][A-Z][.;!?]))(?<!\b[MD]r\.)(?<!\b[MS][st]\.)(?<!\bMrs\.)(?<!\b[EIei]xcl\.)(?<!\b[Ii]ncl\.)\s+(?!N(?:[or]|[OR]|br|BR)\b\W*(?:\d|[._:#]))(?=[A-Z\"']|\((?<!\b[Nn][Oo]\. \())")


_IN_A_KEY = re.compile(r"(?<=[A-Za-z]{2})[._](?=[A-Za-z]{2})")  # "contract.id" and "contract_id" in an export


_IS_OVER = re.compile(r"^(?:\S+\s+){4,}\S*[a-z]{2}(?<!\bno)(?<!\bNo)(?<!\bref)(?<!\bnbr)[.!?]\s*$")


_RUNS_ON = re.compile(r"^\s*(?:\S+ ){6,}\S*[a-z0-9,]\s*$")  # a line of running text that has not come to its end


_IS_AN_ANSWER = re.compile(r"\w\W*?(?::|=|\s{3}|\|)\s*(?:[^\s:=|]+ ?){1,4}$")  # "Contract time so far: 210 days"
_A_NEW_STATEMENT = re.compile(r"\s*(?:[A-Z]|\d+[.)] )[^\n:]*(?: [^\s:]+){2}")
_LEADS_INTO = re.compile(r"(?i)\b(?:by|of|in|on|to|for|from|per|with|under|and|or|the|as|our|your|this|is|was|before|after|through|thru|including|prior|held|paid|used)$")


_IN_A_KEY = re.compile(r"(?<=[A-Za-z]{2})[._](?=[A-Za-z]{2})")  # "contract.id" and "contract_id" in an export


def _sentences(text: str) -> list[str]:
    return _SENTENCE_END.split(text)


def _heads(text: str) -> bool:
    """True for a label, also one with a word that forms seldom use, such as "Bond No."."""
    return is_label(text) or len(text.split()) < 9 and bool(re.search(r"^date of\b|\b(?:no|by|date|name)$", fold(text).text.strip(" .:")))


def _on_one_line(text: str) -> str:
    """Lines that wrap are joined. A label with its answer and the name of a change order say something new, unless the line before leads up to them."""
    return re.sub(r"\s*\n\s*", " ", _NEW_LINE.sub(_new_statement, text)) if "\n" in text else text


_NEW_LINE = re.compile(r"(?<![\s.;:,])[ \t]*\n\s*(?=(?i:change order|modification|amendment|cor?|pco)\b\W{1,5}(?i:no\W{1,5})?\d|[A-Z][A-Za-z /.'&-]{1,40}:|[A-Z][^\n:|]{1,60}?(?: {3,}| \| )[-+$(]*\d[^\n]{0,20}(?:\n|$))")


_LEADS_UP = re.compile(r"(?i)\b(?:by|of|in|on|to|for|from|per|with|under|and|or|the|as|see|our|your|this|is|was|before|after|through|thru|contract|subcontract)$")


def _new_statement(m: re.Match) -> str:
    return " " if _LEADS_UP.search(m.string[: m.start()][-20:]) else ". "


def _after_the_last_value(text: str) -> str:
    """The text behind the last sum or date in it, unless the text ends there."""
    ends = [found.end for found in find_money(text) + find_dates(text) if found.end < len(text.rstrip())]
    return text[max(ends, default=0):]


class Printed:
    """The text that the model was shown, and the same text as bare letters and digits with the way back."""

    def __init__(self, doc: Document, text: str) -> None:
        self.context = Context(doc)
        self.text, self._rows = _with_wide_gaps(text, self.context)
        self.number: str | None = None  # the number of this change order
        self.own: set[str] = set()      # all the numbers that it goes by, as order_key() writes them
        self.paired = self              # the copy that has every answer beside its label
        self.bare, self._starts, self._ends = letters(self.text)
        self._row_starts = [start for start, _ in self._rows]
        self._paragraphs = {i: p for p in self.context.paragraphs for i in range(p.first, p.last + 1)}
        self._parts: dict[int, str] = {}

    @cached_property
    def said(self) -> str:
        """The whole text, folded."""
        return fold(_on_one_line(self.text)).text

    @cached_property
    def _status(self) -> tuple:
        return read_status(self.paired.context, self.number)

    @property
    def signatures(self) -> dict:
        """How many places to sign are signed and how many are empty."""
        return self._status[1]

    def is_voided(self, row: int | None) -> bool:
        """True when the form that a row stands on is stamped or marked as void."""
        found, context = self._status[0], self.paired.context
        return found.value == "void" and (row is None or not found.seen or context.part_of(found.seen[0].row) is context.part_of(row))

    def is_decided_after(self, row: int | None) -> bool:
        """True when a field, the signatures or a later sentence show that somebody approved, rejected or cancelled the change."""
        found = self._status[0]
        said_first = found.evidence == "wording" and row is not None and bool(found.seen) and found.seen[0].row <= row
        return found.value in ("approved", "rejected", "void") and not said_first

    @cached_property
    def orders_by_page(self) -> dict[int, str]:
        """The number that a form shows beside its label at the top of each page, and on the pages that follow."""
        rows, found = self.context.rows, {}
        for hit in find(rows, "change_order_number", lambda text: tidy_order_number(text) is not None):
            page = rows[hit.row].page
            top = next(i for i, r in enumerate(rows) if r.page == page)
            if hit.text and hit.score > 2.5 and hit.row - top < 15:
                found.setdefault(page, order_key(tidy_order_number(hit.text)))
        last = None
        for page in range(1, max((r.page for r in rows), default=0) + 1):
            last = found.setdefault(page, last)
        return found

    @cached_property
    def _words(self) -> dict[int, set[str]]:
        """Every printed word as bare letters, by its length."""
        found: dict[int, set[str]] = {}
        for word in map(bare, set(re.findall(r"\w{5,}", self.text))):
            found.setdefault(len(word), set()).add(word)
        return found

    def has_nearly(self, word: str) -> bool:
        """True when a word is printed with one or two letters misread, as "dclivery" for "delivery"."""
        return len(word) > 4 and any(sum(a != b for a, b in zip(word, other)) <= 1 + (len(word) > 9) for other in self._words.get(len(word), ()))

    @cached_property
    def listed(self) -> dict[int, float]:
        """The rows of a list with a total below them, and that total. They are the parts of a price and not the price."""
        rows, found = self.context.rows, {}
        said = [fold(row.text).text for row in rows]
        last = [next((s for s in (_sum_of(c.text) for c in reversed(row.cells)) if s is not None), None) for row in rows]
        for i, row in enumerate(rows):
            if last[i] is None or _OF_THE_CONTRACT.search(_TO_IT.sub("", said[i])):
                continue
            sums = [(k, _sum_of(cell.text)) for k, cell in enumerate(row.cells)]
            for k, total in [(k, total) for k, total in sums if total]:
                column = [(r, _sum_of(self._text_of((r, j)))) for r, j in reversed(self._column((i, k), max(0, i - 40), i))]
                over = [(r, last[r]) for r in range(i - 1, max(-1, i - 40), -1) if rows[r].page == row.page] if total == last[i] else []
                found |= {r: total for values in (column, over) for r in _added_up(i, total, values, said, len(row.cells) > 2) if r not in found}
            both = [abs(total) for _, total in sums if total is not None]
            net = next((last[r] for r in range(i + 1, min(i + 5, len(rows))) if last[r] and len(both) == 2 and round(abs(both[0] - both[1]), 2) == abs(last[r])), None)
            if net and _TOTALS.match(said[i]):  # "Totals   $15,000   $4,000" over "Net change   $11,000"
                top = next((r for r in range(i - 1, -1, -1) if last[r] is None and len(rows[r].cells) > 2 or rows[r].page != row.page), i)
                found |= {r: net for r in range(top + 1, i + 1) if last[r] is not None}
        found |= {r: 0.0 for i in range(len(rows)) for r in self._items(i, last, said) if r not in found}
        return {r: total for r, total in found.items() if not _THIS_CHANGE.search(said[r])}

    def _items(self, i: int, last: list[float | None], said: list[str]) -> list[int]:
        """The rows with a price under a row of headings such as "Quantity   Unit price   Amount", when there are several."""
        rows, found = self.context.rows, []
        if len(rows[i].cells) < 3 or last[i] is not None or not _COUNTS.search(said[i]):
            return []
        for r in range(i + 1, min(i + 40, len(rows))):
            if rows[r].page != rows[i].page or last[r] is not None and _TOTALS.match(said[r]) or _OF_THE_CONTRACT.search(said[r]) or _THIS_CHANGE.search(said[r]):
                break
            if last[r] is not None and len(rows[r].cells) > 2:
                found.append(r)
        return found if len(found) > 1 else []

    @cached_property
    def price_is_open(self) -> bool:
        """True for "Amount of this change order: to be determined"."""
        lines = [fold(row.text).text for row in self.context.rows]
        return any(PRICE_OF_IT.search(line[: m.start()].strip(" .:$=")) for line in lines for m in [_TO_BE_SET.search(line)] if m)

    @cached_property
    def priced(self) -> set[float]:
        """The sums behind a label that can only mean the price of this change, such as "Amount of this change order"."""
        found = set()
        for row in self.context.rows:
            for k, cell in enumerate(row.cells):
                sums = find_money(cell.text)
                if sums and any(find_money(more.text) and not re.search(r"[A-Za-z]{2}", more.text) for more in row.cells[k + 1: k + 2]):
                    break  # "Total of this change   $1,200.00   $2,200.00   $3,400.00", where the headings decide
                label = cell.text[: sums[0].start] if sums else ""
                if k and not re.search(r"[A-Za-z]{2}", label):
                    label = row.cells[k - 1].text
                said = fold(label).text.strip(" .:")
                moved = re.sub(r"^.*\b(?=(?:increased|decreased|changed) by )", "", said)  # "The contract sum will be increased by this change order"
                if len(sums) == 1 and PRICE_OF_IT.search(said) and not _OF_THE_CONTRACT.search(_TO_IT.sub("", moved)):
                    found.add(abs(sums[0].value))
        return found

    @cached_property
    def contract_sums(self) -> list[float]:
        """What the contract is worth before and after, in the order in which it is printed."""
        found = []
        for row in self.context.rows:
            sums = [value for value in (_sum_of(cell.text) for cell in row.cells) if value]
            if len(sums) == 1 and _OF_THE_CONTRACT.search(_TO_IT.sub("", fold(row.text).text)):
                found.append(sums[0])
        return found

    def adds_up_the_contract(self, row: int) -> bool:
        """True for the total of a list that begins with what the contract is worth: "Contract", "Credit" and then "Total"."""
        rows = self.context.rows
        total, made = _sum_of(rows[row].text), 0.0
        for above in reversed(rows[max(0, row - 8): row] if total else []):
            value, said = _sum_of(above.text), fold(above.text).text
            if above.page != rows[row].page or value is None:
                return False
            made += -abs(value) if _TAKEN_OFF.search(said) else value
            if _OF_THE_CONTRACT.search(_TO_IT.sub("", said)) and round(abs(made), 2) == round(abs(total), 2):
                return True
        return False

    def words_over(self, row: int) -> str:
        """The folded short lines over a sum that has no words of its own, up to the sum before it."""
        rows, found = self.context.rows, []
        for r in reversed(range(max(0, row - 6), row)):
            if rows[r].page != rows[row].page or find_money(rows[r].text):
                break
            if len(rows[r].text.split()) < 16:
                found.append(rows[r].text)
        return fold("\n".join(reversed(found))).text

    def headings_over(self, place: int) -> list[str]:
        """The folded headings at the top of the column that a sum stands in, also when there are two lines of them."""
        own = self._cell_at(place)
        return self._headings_over(own) if own else []

    def _headings_over(self, own: Place) -> list[str]:
        found = []
        for cell in reversed(self._column(own, max(0, own[0] - 30), own[0])):
            text = self._text_of(cell)
            if _sum_of(text) is not None:
                if found:
                    break
            elif re.search(r"[A-Za-z]{3}", text) and len(self.context.rows[cell[0]].cells) > 1:
                found.append(fold(text).text.strip(" .:"))
            elif found:
                break
        return found[:3]

    def part_text(self, row: int) -> str:
        """The folded text of the form, the letter or the email that a row belongs to."""
        part = self.context.part_of(row)
        if part.start not in self._parts:
            self._parts[part.start] = fold(" ".join(r.text for r in self.context.rows[part.start: part.end])).text
        return self._parts[part.start]

    # What stands where ------------------------------------------------------------

    def line_start(self, place: int) -> int:
        return self.text.rfind("\n", 0, place) + 1

    def line_end(self, place: int) -> int:
        end = self.text.find("\n", place)
        return end if end >= 0 else len(self.text)

    def above(self, place: int) -> str:
        """The two lines over a place."""
        before = self.text[: self.line_start(place)][-3000:]
        return "\n".join([line for line in before.split("\n")[-6:] if line.strip()][-2:])

    def begun_above(self, place: int) -> str:
        """The folded start of a label that a narrow column broke: "Contract sum prior to" over "this change order   $8,600.00"."""
        row, in_front = self.row_at(place), self.text[self.line_start(place): place]
        cells = len([piece for piece in re.split(r"\s{3,}", in_front) if re.search(r"\w", piece)])
        if row is None or cells > 1 or not cells and row and len(self.context.rows[row - 1].cells) > 1:
            return ""
        return self._begun_over(row if cells else row - 1)

    def _begun_over(self, row: int) -> str:
        rows, begun = self.context.rows, []
        for i in range(row - 1, max(row - 4, -1), -1):
            text = rows[i].cells[0].text.strip()
            if rows[i].page != rows[row].page or len(rows[i].cells) > 1 or ":" in text or not _LEADS_INTO.search(text) or find_money(text) or len(text.split()) > 12:
                break
            begun.append(text)
        return fold(" ".join(reversed(begun))).text

    def section_over(self, place: int) -> str:
        """The folded name of the block that an indented line belongs to: "contract" for the "No." under "CONTRACT:"."""
        start = self.line_start(place)
        depth = len(self.text[start: self.line_end(place)]) - len(self.text[start: self.line_end(place)].lstrip())
        for line in reversed(self.text[max(0, start - 1500): start].split("\n")[-15:]):
            if line.strip() and len(line) - len(line.lstrip()) < depth:
                named = re.fullmatch(r"\W*([A-Za-z][\w /.'&-]{1,40}?)[\"']?\s*:\s*[{\[]?\s*", line)
                return fold(named[1]).text.strip() if named else ""
        return ""

    def row_at(self, place: int) -> int | None:
        """The row that is printed at this place, or None for a page heading or a remark that is not in the document."""
        i = bisect_right(self._row_starts, place) - 1
        return i if i >= 0 and place <= self._rows[i][1] else None

    def paragraph_at(self, place: int) -> Place:
        """Where the paragraph around a place starts and ends."""
        row = self.row_at(place)
        if row is None:
            return self.line_start(place), self.line_end(place)
        paragraph = self._paragraphs[row]
        return self._rows[paragraph.first][0], self._rows[min(paragraph.last, len(self._rows) - 1)][1]

    def text_before(self, place: int) -> str:
        """The paragraph in front of the one around a place."""
        row = self.row_at(place)
        first = self._paragraphs[row].first if row is not None else 0
        return self._paragraphs[first - 1].text if first else ""

    def heading_at(self, place: int) -> tuple[str, bool]:
        """The folded label of the column that a place stands in, and whether other headings stand beside it."""
        found = self._cell_at(place)
        return self.heading_over(found) if found else ("", False)

    def heading_over(self, found: Place) -> tuple[str, bool]:
        """The same for a cell. The label is over it, or under the ruled line that the value is written on."""
        row, nearest = found[0], ""
        under = self._column(found, row + 1, row + 3)
        if len(under) == 2 and re.fullmatch(r"\W*(?:_|--|\.\.)[\W_]*", self._text_of(under[0])) and re.search(r"[A-Za-z]{2}", self._text_of(under[1])):
            return fold(self._text_of(under[1])).text.strip(" .:"), len(self.context.rows[under[1][0]].cells) > 1
        for over in reversed(self._column(found, max(0, row - 6), row)):
            text, alone = _ITEM_NUMBER.sub("", self._text_of(over)), len(self.context.rows[over[0]].cells) == 1
            if over[0] < row - 1 and text.rstrip().endswith(":") and any(re.search(r":\s*\S", self._text_of((over[0], k))) or self._is_answered((over[0], k)) for k in range(over[1])):
                continue  # "Contract No.: SC-118     Date:" is no row of headings for the lines further down
            said = f"{self._begun_over(over[0]) if alone else ''} {fold(ticked(text)).text}".strip(" .:")
            if (_heads(said) or text.rstrip().endswith(":") or self._heads_a_table(over, found)) and not self._is_answered(over):
                return said, not alone
            if alone and over[0] == row - 1 and not found[1] and re.search(r"[a-z]{3}", said) and len(said.split()) <= 12:
                return said, False  # labels and values take turns, one to a line
            nearest = nearest or ("" if alone or re.match(r"\W*\d", said) or len(said.split()) > 5 or not re.search(r"[a-z]{2}", said) else said)
        if not nearest and not found[1] and row and self.context.rows[row - 1].page == self.context.rows[row].page:
            beside = self.context.rows[row - 1].cells[0]  # "Price before this change order:" with the sum under it and further to the right
            if beside.text.rstrip().endswith(":") and beside.x1 < self.context.rows[row].cells[0].x0:
                return fold(beside.text).text.strip(" .:"), False
        return nearest, False

    def _heads_a_table(self, over: Place, own: Place) -> bool:
        """True for a cell in a row of headings, right over a row with as many values: "Job address   Approval deadline   Price"."""
        above, row = self.context.rows[over[0]], self.context.rows[own[0]]
        if over[0] != own[0] - 1 or len(above.cells) != len(row.cells) or len(above.cells) % 2 == 0 or re.search(r"\d|:", above.text):
            return False
        return any(_heads(c.text) for c in above.cells)

    def _column(self, own: Place, first: int, last: int) -> list[Place]:
        """Row and number of the cells between two rows that stand over or under a cell, on the same page."""
        rows = self.context.rows
        row, cell = rows[own[0]], rows[own[0]].cells[own[1]]
        found = []
        for i in range(first, min(last, len(rows))):
            if rows[i].page != row.page:
                continue
            more = len(row.cells) - len(rows[i].cells)  # the name of a line often has no heading over it
            if len(row.cells) > 2 and _has_equal_gaps(row) and _has_equal_gaps(rows[i]) and (more == 0 or more == 1 and all(re.search(r"\d", c.text) for c in row.cells[1:])):
                found += [(i, own[1] - more)] if own[1] >= more else []  # pasted text, where a value seldom stands under its heading
            else:
                found += [(i, k) for k, c in enumerate(rows[i].cells) if c.x0 <= cell.x1 and c.x1 >= cell.x0]
        return found

    def _text_of(self, cell: Place) -> str:
        return self.context.rows[cell[0]].cells[cell[1]].text

    def _is_answered(self, cell: Place) -> bool:
        """True for a label with its answer beside it, as in "Price of this change:    to follow"."""
        row = self.context.rows[cell[0]]
        beside = row.cells[cell[1] + 1: cell[1] + 2]
        if not beside or not _heads(self._text_of(cell)) or is_header(row):
            return False
        below = self.context.rows[cell[0] + 1].cells if cell[0] + 1 < len(self.context.rows) else []
        if ":" not in row.text and len(below) == len(row.cells) and not any(_heads(c.text) for c in below):
            return False  # labels with their answers under them, where the one beside it may be a rare one such as "Reason Code"
        return not (_heads(beside[0].text) or opens_with_label(beside[0].text))

    def _cell_at(self, place: int) -> Place | None:
        """Row and number of the cell that is printed at a place."""
        row = self.row_at(place)
        if row is None:
            return None
        at, cells = self._rows[row][0], self.context.rows[row].cells
        for k, cell in enumerate(cells):
            at = self.text.find(cell.text, at) + len(cell.text)
            if place < at:
                return row, k
        return row, len(cells) - 1

    # Where a quote is printed -----------------------------------------------------

    def spots(self, quote: str) -> list[Spot]:
        """Every place where the words of a quote are printed, without the lines that are written for a program."""
        quote = quote[:LONGEST]
        found = [(place,) for place in self._places(quote)] or self._in_pieces(quote) or [(place,) for place in self._nearly(quote)]
        return [spot for spot in (Spot(self, places, quote) for places in found) if not self._is_for_a_program(spot)]

    def _places(self, quote: str) -> list[Place]:
        piece = bare(quote)
        if not piece:
            return []
        found = [(self._starts[m.start()], self._ends[m.start() + len(piece) - 1]) for m in islice(re.finditer(f"(?={re.escape(piece)})", self.bare), PLACES)]
        return [self._with_its_sign(*place) for place in found if self._stands_alone(*place)]

    def _in_pieces(self, quote: str) -> list[tuple[Place, ...]]:
        """A label and its value that are printed apart, as under the headings of a form.

        Every piece has to be printed, and a short one has to fill a field of its own. When
        each piece is where one looks after reading the piece before it, together they are
        one place. Otherwise the quote was put together from different corners of the
        document, and every piece only speaks for itself.
        """
        words, i, pieces = re.sub(r"[|\u2026]|\.{3,}", " ", quote).split(), 0, []
        letters = [bare(word) for word in words]
        while i < len(words):
            j = i + 1
            while j < len(words) and "".join(letters[i: j + 1]) in self.bare:
                j += 1
            for end in range(j, i, -1):
                places = [p for p in self._places(" ".join(words[i:end])) if sum(map(len, letters[i:end])) >= 10 or self._fills_a_field(*p)]
                if places or not any(letters[i:end]):
                    break
            else:
                return []
            pieces += [places] if places else []
            i = end
        chains = [(place,) for place in pieces[0]] if pieces else []
        for places in pieces[1:]:
            chains = [longer for chain in chains for place in places for longer in [self._read_on(chain, place)] if longer][:PLACES]
        return chains or [(place,) for places in pieces for place in places]

    def _read_on(self, chain: tuple[Place, ...], then: Place) -> tuple[Place, ...] | None:
        """The chain with one more place, when that is beside its end, under it or further on in the sentence."""
        last = chain[-1]
        if last[1] <= then[0]:
            between = self.text[last[1]: then[0]]
            if not re.search(r"\w", between) or then[1] <= self.paragraph_at(last[0])[1] and "   " not in _on_one_line(between):
                return *chain[:-1], (last[0], then[1])  # with the words between them, which may say something else
        return (*chain, then) if self._is_under(self._cell_at(last[0]), self._cell_at(then[0])) else None

    def _is_under(self, first: Place | None, then: Place | None) -> bool:
        """True when a cell is the next one below another in the same column, and the upper one has no answer beside it."""
        if first is None or then is None or not 0 < then[0] - first[0] <= 4 or self._is_answered(first):
            return False
        column = [c for c in self._column(first, first[0] + 1, then[0] + 1) if re.search(r"[^\W_]", self._text_of(c))]
        return column[:1] == [then]

    def _fills_a_field(self, start: int, end: int) -> bool:
        """True for a few letters with a gap on both sides, such as the "4" beside "No."."""
        return bool(re.search(r"\w", self.text[start:end]) and _FIELD_BEGINS.search(self.text[self.line_start(start): start]) and _FIELD_ENDS.match(self.text[end: end + 25]))

    def _nearly(self, quote: str) -> list[Place]:
        """The place that has nearly the same letters and exactly the same digits."""
        piece = bare(quote)
        if len(piece) < 8:
            return []
        votes = Counter((m.start() - i) // 10 for i in range(0, len(piece) - 5, 3) for m in islice(re.finditer(re.escape(piece[i:i + 6]), self.bare), PLACES))
        for slot, _ in votes.most_common(3):
            start = max(0, 10 * slot - 10)
            window = self.bare[start: start + len(piece) + 30]
            blocks = shared(piece, window)
            if sum(b.size for b in blocks) >= 0.85 * len(piece) and all(n in window for n in numbers(quote)):
                place = self._starts[start + blocks[0].b], self._ends[start + blocks[-1].b + blocks[-1].size - 1]
                return [self._with_its_sign(*place)] if self._stands_alone(*place) else []
        return []

    def _stands_alone(self, start: int, end: int) -> bool:
        """False for a piece cut out of a longer number or word, such as the 650.00 in 12,650.00."""
        before, after = self.text[max(0, start - 2): start], self.text[end: end + 4]
        short = end - start < 6
        if (short or self.text[start].isdigit()) and re.search(r"[^\W_]\Z|\d[.,]\Z", before):
            return False
        return not ((short or self.text[end - 1].isdigit()) and re.match(r"[^\W_]|[.,](?!00?\b)\d", after))

    def _with_its_sign(self, start: int, end: int) -> Place:
        """The place with the sign or bracket that belongs to the figure."""
        while start and self.text[start - 1] in "-+($<\u20ac\u00a3\u2212\u2013":
            start -= 1
        if re.search(r"(?:^|\s\s|\n)[-\u2212\u2013] \Z", self.text[max(0, start - 4): start]) and re.match(r"[($\u20ac\u00a3]?\d", self.text[start:]):
            start -= 2  # "- $1,250.00" in a cell of its own
        return start, end + re.match(r"[)>\-\u2212]*(?:\s?\(?CR\b\)?)?", self.text[end: end + 20]).end()

    def _is_for_a_program(self, spot: Spot) -> bool:
        """True when the line, or the line with a neighbour that it may run on from or into, gives orders to a program."""
        lines = spot.lines
        if spot.row is not None:
            near = [r.text for r in self.context.rows[max(0, spot.row - 1): spot.row + 2]]
            lines = [*lines, *map(" ".join, zip(near, near[1:]))]
        return any(speaks_to_a_program(line) for line in lines)


def _with_wide_gaps(text: str, context: Context) -> tuple[str, list[Place]]:
    """The text with a clear gap between the cells of every row, and where each row starts and ends in it. Page headings and remarks are not rows."""
    lines: list[str] = []
    found: list[Place] = []
    rows, at = context.rows, 0
    for line in text.split("\n"):
        while len(found) < len(rows) and not rows[len(found)].text.strip():
            found.append((at, at))
        if line.strip() and len(found) < len(rows) and _squeezed(line) == _squeezed(rows[len(found)].text):
            line = line[: len(line) - len(line.lstrip())] + rows[len(found)].text
            found.append((at, at + len(line)))
        lines.append(line)
        at += len(line) + 1
    return "\n".join(lines), found


def _has_equal_gaps(row: Row) -> bool:
    """True when the cells of a row are kept apart by the same few blanks, so that they do not stand in columns."""
    gaps = {round(b.x0 - a.x1) for a, b in zip(row.cells, row.cells[1:])}
    return len(gaps) == 1 and gaps.pop() < 5


def _squeezed(text: str) -> str:
    return re.sub(r"[\s|]+", "", text)


def _added_up(row: int, total: float, values: list[tuple[int, float | None]], said: list[str], in_a_table: bool = False) -> list[int]:
    """The rows over a total whose sums make it, or all of them when the line is called a total and still does not add up."""
    above: list[int] = []
    plain = signed = 0.0
    last = row
    for r, value in values:
        between, last = said[r:last], r
        if any(map(_OF_THE_CONTRACT.search, between)) or value is None and len(above) < 2 and row - r > 3:
            break  # "Contract sum before", "This change" and "New contract sum" add up as well
        if value is not None:
            above.append(r)
            plain, signed = plain + value, signed + (-abs(value) if _TAKEN_OFF.search(said[r]) else value)
            if len(above) > 1 and round(abs(total), 2) in (round(abs(plain), 2), round(abs(signed), 2)):
                return above
    together = [r for n, r in enumerate(above) if r == row - 1 - n]
    return together if together and _TOTALS.match(said[row]) and (len(together) > 1 or in_a_table) else []


def _sum_of(text: str) -> float | None:
    """The sum at the end of a cell, also in a column of figures without a currency."""
    found = find_money(text, need_symbol=not re.search(r"(?:^|[\s:])\W*\d[\d., ']*[.,]\d\d\W*(?:CR)?\W*$", text))
    return found[-1].value if found else None


# Letters and digits -------------------------------------------------------------

_ITEM_NUMBER = re.compile(r"^\s*\d{1,2}[A-Za-z]?\s?[.)]\s+(?=[A-Za-z])")  # "10. Reduction in contract price"
_COUNTS = re.compile(r"\b(?:qty|quantity|unit (?:price|cost)|rate|each)\b")
_OF_THE_CONTRACT = re.compile(r"(?<!\.)\b(?:(?:sub)?contract|agreement|commitment|purchase order|original|previous\w*|prior|before|to date|revised|new (?:\w+ )?(?:sum|price|amount|total|value))\b")
_TO_IT = re.compile(r"\b(?:to|in|of|from) (?:the |your |our )?(?:contract|agreement)(?: (?:sum|price|amount))?\b")  # "Net addition to the contract sum"
_THIS_CHANGE = re.compile(r"\bthis (?:change|order|request|co|one|modification|amendment|variation)\b|\bchange (?:to|in|of|order)\b|\bnet change\b|\badjustment\b")
PRICE_OF_IT = re.compile(
    r"\b(?:amount|price|cost|sum|value|total|charge) (?:of|for) (?:this|the) (?:proposed )?(?:change(?: order| request)?|order|modification|amendment|variation)$|^(?:total |net )?(?:amount |price |cost )?(?:of )?this (?:change order|change|order|co|cor|modification|amendment|variation)$|"
    r"\b(?:change order|change request|cor|pco|modification|amendment) (?:amount|total|price|sum|value|cost)$|\b(?:increased|decreased|changed) by (?:this|the) change order(?: in the (?:amount|sum) of)?$|^net (?:change|increase|decrease|add|deduct)(?: (?:by|for|from|to|of|in) (?:this|the) .*)?$")
_TO_BE_SET = re.compile(r"\W*\b(?:tb[da]|to be (?:determined|advised|agreed|confirmed|set)|(?:to|will) follows?|not (?:yet )?(?:priced?|figured|known|determined)|open|pending)\W*$")
_TAKEN_OFF = re.compile(r"\b(?:deduct\w*|credit\w*|omi(?:t|ssion)\w*|less|minus|delet\w+)\b")
_TOTALS = re.compile(r"\W*(?:\w+ ){0,3}?(?:sub ?total|total|net|sum)\b")
_FIELD_BEGINS = re.compile(r"(?:^|\s{3}|\| ?)$")
_FIELD_ENDS = re.compile(r"[.:,)]*(?:\s{3}|\s*(?:\||\n|\Z))")
_PAIRS = {"rn": "m", "vv": "w"}
_LETTER = re.compile(r"rn|vv|[^\W_]")
_ALIKE = str.maketrans("i1058", "llosb")
_AS_DIGITS = str.maketrans("lI|OoSB", "1110058")
_WITH_A_DIGIT = re.compile(r"(?<![^\s:#|])[^\s:#|]*\d[^\s:#|]*")
_LONE = re.compile(r"(?i)(?<=\bno)(?P<gap>\W{1,4})(?P<n>[lIO|]{1,2})(?!\w)")


def bare(text: str) -> str:
    """Letters and digits only, with the ones that a scanner mixes up made equal."""
    return "".join(_PAIRS.get(m[0], m[0]) for m in _LETTER.finditer(text.lower())).translate(_ALIKE)


def letters(text: str) -> tuple[str, list[int], list[int]]:
    """The same, together with the places where each letter starts and ends in the text."""
    found = list(_LETTER.finditer("".join(c.lower() if len(c.lower()) == 1 else c for c in text)))
    return "".join(_PAIRS.get(m[0], m[0]) for m in found).translate(_ALIKE), [m.start() for m in found], [m.end() for m in found]


def numbers(text: str) -> list[str]:
    """Everything in a text that has a digit in it, as bare letters."""
    return [bare(m[0]) for m in _WITH_A_DIGIT.finditer(text)]


def shared(a: str, b: str) -> list:
    """The runs of letters that two texts have in common, in the same order."""
    return [m for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks() if m.size > 1]


def order_key(number: str) -> str:
    """A change order number without its prefix and zeros, so that "PCO 014" and "14" count as the same one."""
    return re.sub(r"^[a-z]*[-. ]*0*(?=\d)", "", number.lower())


def cleaned(text: str) -> str:
    """With the letters in a number put right: "l-9-24" and "1,2OO.00", but not the l in Replace."""
    text = _WITH_A_DIGIT.sub(lambda m: m[0] if re.search(r"[^\W\d_]", re.sub(r"[lI|OoSB]", "", m[0])) else m[0].translate(_AS_DIGITS), text)
    return _LONE.sub(lambda m: m["gap"] + m["n"].translate(_AS_DIGITS), text)
