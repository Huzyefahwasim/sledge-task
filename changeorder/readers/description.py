"""What is changing and why.

The best source is the text under a caption such as "Description of change". Without
one it is the description column of a table, or the sentences that speak of work.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from ..evidence import TOO_WEAK, Candidate, Context, Paragraph, Reading, ends_in_a_sum, join_lines, settle
from ..labels import Hit, clean, find, is_header, is_label, opens_with_label, says_nothing
from ..layout import Cell, Row
from ..parse import find_money
from ..wording import fold, ticked
from .messages import change_message
from .order_number import names_an_order
from .sentences import INSTRUCTION, ITEM, is_small_talk, names_known_work, starts_with_work, the_answer, the_delay, the_price_starts, the_work, work_words

_WHY = re.compile(r"\b(?:because|due to|not shown|was(?:nt|n['’]t| not)|found|so that|since|conflict\w*|damaged?|rotted|rusted|leaked|failed|required by|needed)\b")
_WANT = re.compile(r"\b(?:we|i) (?:need|want|propose|would like|are asking|ask)\b|\bi'd like\b|\bis asking\b|\basked (?:us to|me to|for)\b|(?<!you )\bwants?\b|\b(?:we|you) are to\b|\bdirects? (?:the|you|us)\b|\bis for\b|\bthis change\b")
_WE = re.compile(r"(?:(?:so|then|and|ok|okay),? )?(?:we|i)\b")


def _is_prose(text: str) -> bool:
    return len(re.findall(r"[A-Za-z]{3,}", text)) >= 2 and not (is_label(text) and len(text.split()) < 4)


def _overlap(a: str, b: str) -> bool:
    first, second = (set(re.findall(r"[a-z0-9]{3,}", t.lower())) for t in (a, b))
    return bool(first and second) and len(first & second) >= 0.6 * min(len(first), len(second))


def read_description(context: Context) -> Reading:
    """What the captions, the tables and the running text say, and the printed reason behind it."""
    hits = [] if _is_a_diary(context) else list(find(context.rows, "description", _is_prose, context.running))
    tables = [t for t in (_table(context.rows, hit) for hit in hits) if t]
    reasons = _under_captions(context, "reason", list(find(context.rows, "reason", _is_prose, context.running)), tables)
    stated = _under_captions(context, "description", hits, tables) + _in_running_text(context, tables)
    said = [c for c in stated if c.value and c.score >= TOO_WEAK]
    for table in tables:  # the items only count where no text says the same
        home = context.part_of(table.head)
        if not any(context.part_of(c.row) is home or _overlap(c.value, table.text) for c in said):
            stated.append(context.candidate(table.text, table.score, "label", table.head, table.text))
    reading = _settle(context, stated)
    if not reading.value:
        reading = _settle(context, stated + reasons)
        if reading.evidence == "label" and not work_words(reading.value) and any(starts_with_work(ITEM.sub("", c.text)) for r in context.rows for c in r.cells):
            reading.evidence = "contested"  # only the reason, while the work stands in a line that was not understood
        return reading
    home = context.part_of(reading.seen[0].row)
    why = next((c.value for c in reasons if c.value and context.part_of(c.row) is home and not _overlap(c.value, reading.value)), "")
    if why and (len(reading.value.split()) < 6 or len(why.split()) > 6):  # "Design change" as a reason says nothing more
        reading.value = f"{reading.value.rstrip('.')}. {why}"
    return reading


def _settle(context: Context, candidates: list[Candidate]) -> Reading:
    reading = settle(context, candidates, _overlap)
    left_empty = any(c.basis == "blank" for c in candidates) and bool(reading.seen) and reading.seen[0].basis == "wording"
    if reading.evidence == "guess" or reading.value and (left_empty or _offers_options(context)):
        reading.evidence = "contested"  # one word about work and nothing else, an empty caption, or a choice that is still open
    return reading


_AN_OPTION = re.compile(r"\b(?:option|alternate|alternative) (?:no\.? ?|# ?)?([a-e]|\d|one|two|three)\b")


def _offers_options(context: Context) -> bool:
    """True for "Option A: replace all joints" and "Option B: patch five of them", which leave open what changes."""
    options: set[str] = set()
    for part in context.paragraphs:
        pieces = _AN_OPTION.split(part.text.lower())
        options.update(name for name, said in zip(pieces[1::2], pieces[2::2]) if work_words(said))
    return len(options) > 1


# Text under a caption --------------------------------------------------------

_REFUSED = re.compile(r"\b(?:is|are|was|were|been) (?:hereby )?(?:declined|rejected|denied|refused|turned down)\b")
_RULE = re.compile(r"(?:_{4,}|\.{6,})\W*$")  # "Description: ________" was left empty, so the next paragraph may be something else
_LOOK_THERE = re.compile(r"(?i)\W*(?:as )?(?:per|see|refer to|described in|shown (?:in|on)) (?:the )?(?:exhibit|attachment|attached|page|sheet|appendix|schedule|enclos\w+)\b(?:[ .,]+[\w-]+){0,6}\W*")


def _is_no_caption(rows: list[Row], hit: Hit) -> bool:
    """True for a heading over columns, for "Instructions", and for a sentence that only starts like a caption."""
    row = rows[hit.row]
    beside = [is_label(c.text) for c in row.cells[hit.cell + 1:]]
    if is_header(row) and len(row.cells) > 2 and beside != [True, False]:  # "Describe the work:   County:   Hale" is no heading
        return True
    if re.match(r"(?i)\W*instructions\b", hit.label):
        return True
    before = hit.label[: hit.label.rfind(hit.text)] if hit.where == "same" else ":"
    return not re.search(r"[:.?=)\]-]\s*$", before) and bool(re.match(r"[a-z(]", hit.text) or re.fullmatch(r"(?i)\W*(?:change|works?)\s*", before))


def _under_captions(context: Context, name: str, hits: list[Hit], tables: list[_Table]) -> list[Candidate]:
    """What the form says under a description label or a reason label."""
    found = []
    for hit in hits:
        if any(t.head == hit.row for t in tables) or _is_no_caption(context.rows, hit):
            continue
        said, last = _block(context.rows, hit, {t.head for t in tables})
        if name == "reason" and _REFUSED.search(fold(said).text):
            continue  # this is why the change was turned down
        text = the_answer(said)
        if says_nothing(text) or _LOOK_THERE.fullmatch(text) or len(text.split()) < 15 and is_small_talk(text) and not work_words(text):
            text = ""
        as_follows = re.search(r"\b(?:follow\w*|below)\b", hit.label.lower())
        table = next((t for t in tables if last < t.head <= last + 3), None)
        if table and as_follows and not work_words(text):
            text = table.text  # "The contract is changed as follows:" with the items in a table
        if text and _is_prose(text):
            basis = "guess" if hit.where == "below" and _RULE.search(hit.label) and _is_apart(context.rows, hit.row, hit.row + 1) else "label"
            found.append(context.candidate(text, hit.score - 0.5 * (len(text.split()) < 3), basis, hit.row, text))
        elif hit.score >= 2.5 and not as_follows:
            found.append(context.candidate(None, hit.score - 0.6, "blank", hit.row, hit.quote))
    return found


_A_PRICE = re.compile(r"(?i)\W*(?:(?:add|deduct|credit|extra|less|plus|minus|total)\b\W*)?\d[\d,]*(?:\.\d\d)?\W*(?:(?:cr|dr|credit|each|ea|ls)\b\W*)?")
_LIST_MARK = re.compile(r"(?i)^\W*(?:item\s*#?)?(\d{1,2}|[a-z])[.)-]+\s|^\s*([-*•])\s")


def _mark(text: str) -> str:
    """The number, letter or dot that an item of a list starts with."""
    found = _LIST_MARK.match(text)
    return (found[1] or found[2]).lower() if found else ""


def _follows(one: str, other: str) -> bool:
    """True for "1" and "2", for "a" and "b" and for two dots."""
    if one.isdigit() and other.isdigit():
        return int(other) == int(one) + 1
    return bool(one and other) and (ord(other[0]) == ord(one[0]) + 1 if one.isalpha() and other.isalpha() else one == other)


def _is_next_item(items: list[str], text: str) -> bool:
    """True when a line starts the next item of the list: "2." after "1.", or "Add ..." after "Replace ..."."""
    marks = [m for m in map(_mark, items) if m]
    if _mark(text):
        return _follows(marks[-1], _mark(text)) if marks else False
    return not marks and starts_with_work(text) and starts_with_work(items[0])


def _joined(items: list[str]) -> str:
    """Put the items of a list behind each other as sentences."""
    items = [ITEM.sub("", item) for item in items]
    return " ".join(item if re.search(r"[.;:!?]\W?$", item) or item is items[-1] else f"{item}." for item in items)


def _with_its_hyphen(text: str) -> str:
    """The text of a cell without rules and boxes. The hyphen of a broken word stays for the next line."""
    return clean(ticked(text)) + ("-" if re.search(r"\w-$", text) else ":" if text.endswith(":") else "")


def _behind_the_brackets(rows: list[Row], hit: Hit) -> tuple[int, str]:
    """Row and text where the answer starts, past an instruction in brackets that runs over a few lines."""
    text = hit.text if hit.where in ("same", "right") else ""
    start = hit.row
    opened = hit.label[hit.label.rfind("("):] if hit.label.count("(") > hit.label.count(")") and (hit.where != "same" or text.startswith("(")) else ""
    if not opened and not text and start + 1 < len(rows) and rows[start + 1].text.lstrip().startswith("("):
        start, opened = start + 1, rows[start + 1].text
    if INSTRUCTION.match(opened.rstrip() + ")"):
        for i in range(start, min(start + 5, len(rows))):
            if ")" in rows[i].text:
                return i, clean(rows[i].text.rsplit(")", 1)[1])
    return hit.row, text + ("-" if text and re.search(r"\w-$", rows[hit.row].text) else "")


_STAMP = re.compile(r"[A-Z]|(?:\w ){2,}\w")  # "C O P Y" across the page


def _own_cells(rows: list[Row], hit: Hit, i: int) -> list[Cell]:
    """The cells of a row that belong to the caption, without the column of another caption or the rest of its own label."""
    row, beside = rows[hit.row], rows[hit.row].cells[hit.cell + 1:]
    cells = [c for c in rows[i].cells if not _STAMP.fullmatch(c.text)] or rows[i].cells
    if beside and hit.where in ("below", "blank") and is_label(beside[0].text):
        return [c for c in cells if c.x0 < beside[0].x0]
    if hit.where == "right" and len(cells) == 2 and cells[0].text[0].islower() and row.cells[hit.cell].text[0].isupper() and abs(cells[1].x0 - beside[0].x0) < 3:
        return cells[1:]  # the label runs over two lines: "Description" and "of change:"
    return cells


_ENDS_IN_A_SUM = re.compile(r"[$£€]\s?\d[\d,]*(?:\.\d\d)?\W*$|\d\.\d\d\W*$")


def _is_the_end(cells: list[Cell], text: str) -> bool:
    """True where the text under a caption stops: at the next label, a table, the sums or the place to sign."""
    line = "   ".join(c.text for c in cells)
    first = cells[1].text if len(cells) > 1 and re.fullmatch(r"\(?\w{1,2}[.)]", cells[0].text) else cells[0].text
    if not text or is_label(first) and (len(cells) > 1 or not text.endswith(".")) or opens_with_label(line) or the_price_starts(text):
        return True
    if len(cells) > 1 and all(len(c.text) < 30 for c in cells) and not re.search(r"[.,;:]$|^\W*\w{1,2}[.)]?$", first):
        return True
    if len(cells) > 2 or re.search(r"\.{6,}|/s/", line) or len(cells) > 1 and (find_money(line) or re.search(r"\d\.\d\d\b", line)):
        return True
    return text[:1].isupper() and bool(_ENDS_IN_A_SUM.search(line)) and not work_words(text)  # "Labor 5 hr @ $61.00 = $305.00"


def _is_apart(rows: list[Row], above: int, below: int) -> bool:
    """True when a blank line or the end of a page lies between two rows."""
    one, other = rows[above], rows[below]
    return other.page != one.page or other.top - one.bottom > 0.7 * max(one.bottom - one.top, 0.9)


def _block(rows: list[Row], hit: Hit, tables: set[int]) -> tuple[str, int]:
    """The running text that answers a caption, and the last row of it. tables holds the rows where a table starts."""
    start, first = _behind_the_brackets(rows, hit)
    items = [first] if first else []
    number = _mark(rows[hit.row].text)
    last = start
    gap_used = priced = False
    for i in range(start + 1, min(start + 81, len(rows))):
        if i in tables:
            break
        cells = _own_cells(rows, hit, i)
        if not cells:
            continue
        price = len(cells) > 1 and _A_PRICE.fullmatch(cells[-1].text)
        text = _with_its_hyphen("   ".join(c.text for c in (cells[:-1] if price else cells)))
        if len(items) == 1 and len(text) > 3 and items[0].endswith(text):
            last = i
            continue  # the label finder took this line along
        if number and _follows(number, _mark(text)) or items and rows[i].page != rows[last].page:
            break  # the next numbered paragraph of the form, or a new page
        gap = _is_apart(rows, last, i)
        another = bool(items) and bool(gap or priced or _mark(text)) and _is_next_item(items, text)
        goes_on = bool(items) and bool(re.search(r"(?:[a-z,-]|:)$", items[-1]))  # the last line ends inside a sentence
        if items and not another and (gap and (gap_used or not goes_on) or priced and not (goes_on and text[:1].islower())):
            if the_answer(_joined(items)):
                break
            items, gap_used, priced = [], False, False  # only print so far, such as "NOTE: not valid until signed"
        if price and not is_label(text) and (another or work_words(text) or goes_on and (text[:1].islower() or re.search(r"(?:[:-]|\b(?:to|for|of|and|the))$", items[-1]))):
            priced = True  # "Add 30 feet of gutter      $330.00"
        elif _is_the_end(cells, text):
            if items or hit.where == "blank" or i - start > 2:
                break
            continue
        else:
            priced = False
        gap_used = gap_used or gap and bool(items) and not another
        if items and not another:
            items[-1] = join_lines(items[-1], text)
        else:
            items.append(text)
        last = i
    return re.sub(r"\s+", " ", _joined(items)).strip(), last


# Items in a table ------------------------------------------------------------

_FIGURES = re.compile(r"\b(?:qty|quantity|quantities|units?|uom|rates?|prices?|costs?|amounts?|total|increase|decrease|add|deduct|credit|estimate|extension|extended|hours|hrs|value)\b")
_OF_A_LOG = re.compile(r"\b(?:date|dated|status|approved|co no|change order)\b")
_TOTAL = re.compile(r"^\W*(?:[a-z]+ ){0,4}(?:sub ?-?)?totals?\b|^\W*net\b|\b(?:price|amount|cost|value) of (?:this|the) change\b")
_MARKUP = re.compile(r"^\W*(?:overhead|profit|o ?& ?p|mark ?up|bond|insurance|(?:sales )?tax|(?:\w+ )?fee|contingency)\b")


@dataclass
class _Table:
    """The items in the description column of a table."""

    head: int
    last: int
    score: float
    text: str


def _is_figure_heading(text: str) -> bool:
    """True for "Unit price" and "Contractor's estimate" over a column of figures."""
    return bool(_FIGURES.search(fold(text).text)) and len(text.split()) < 5 and not re.search(r"\d", text)


def _table(rows: list[Row], hit: Hit) -> _Table | None:
    """The table that has a description label over one of its columns, read down to the totals.

    Item numbers, quantities and prices stand in the other columns and are left out.
    """
    head = rows[hit.row]
    beside = head.cells[hit.cell + 1:]
    if hit.where == "same" or not any(_is_figure_heading(c.text) for c in beside) or any(_OF_A_LOG.search(fold(c.text).text) for c in head.cells):
        return None
    left = head.cells[hit.cell - 1].x1 if hit.cell else float("-inf")
    right = beside[0].x0
    items: list[str] = []
    last = hit.row
    for i in range(hit.row + 1, min(hit.row + 60, len(rows))):
        row = rows[i]
        inside = next((c for c in row.cells if left < c.x0 < right and re.search(r"[A-Za-z]{2}", c.text) and not find_money(c.text)), None)
        if row.page != head.page or any(_TOTAL.search(fold(c.text).text) for c in row.cells):
            break
        if inside is None or not items and (re.fullmatch(r"\([^()]*\)", inside.text) or all(_is_figure_heading(c.text) for c in row.cells)):
            if len(row.cells) == 1 and len(row.text.split()) > 5:
                break  # a note under the table
            continue  # a second line of headings
        if len(row.cells) == 1 and (inside.x1 > right or is_label(inside.text) or opens_with_label(inside.text)):
            break
        text = _with_its_hyphen(inside.text)
        if items and len(row.cells) == 1 and (not _is_apart(rows, last, i) or text[:1].islower()):
            items[-1] = join_lines(items[-1], text)
        else:
            items.append(text)
        last = i
    work = [t for t in items if not _MARKUP.search(t.lower())]
    if not any(work_words(t) for t in work):
        return None  # a price list, which does not say what is done
    return _Table(hit.row, last, hit.score - 0.7, _joined(work))


# Running text ----------------------------------------------------------------

_MAIL_HEADER = re.compile(r"(?i)\s*(?:from|sent|to|date|subject|cc)\s*:")
_DIARY = re.compile(r"\bdiary\b|\b(?:superintendent|foreman|supervisor|inspector|site|job|daily|field|crew)(?:['’]?s)? (?:daily )?(?:log|journal)\b")


def _is_a_diary(context: Context) -> bool:
    """True for a "Superintendent's log", where most of the work has nothing to do with the change."""
    return any(_DIARY.search(fold(r.text).text) for r in context.rows[:4])


_ITEM_OF_THE_MINUTES = re.compile(r"(?<=[\w.;:!?)]) (?=\d{1,3}\.\d{1,2}\.? [A-Z])")  # "31.4 Submittals: ..." has nothing to do with 31.3


def _in_running_text(context: Context, tables: list[_Table]) -> list[Candidate]:
    """Paragraphs that speak of work, or of a delay when that is all the change is about."""
    work, delays = [], []
    for row, said in _pieces(context, tables):
        for found, text in ((work, the_work(said)), (delays, the_delay(said))):
            support = _support(text, found is delays)
            if support >= 1.5:
                sure = support >= 2 and (found is delays or names_known_work(text))
                found.append(context.candidate(text, 1.2 + 0.18 * support, "wording" if sure else "guess", row, text))
    return work or sorted(delays, key=lambda c: -c.score)[:1]


def _pieces(context: Context, tables: list[_Table]) -> Iterable[tuple[int, str]]:
    """Row and text of every paragraph that can hold the change, so not of logs, other messages, tables, price lists and options."""
    message = change_message(context)
    options = _offers_options(context)
    diary = _is_a_diary(context)
    only_a_quote = all(p.kind == "quote" for p in context.parts)
    in_a_table = {i for t in tables for i in range(t.head, t.last + 1)}
    for part in context.paragraphs:
        section = context.part_of(part.first)
        if section.kind in ("log", "quote") and not only_a_quote or message and section is not message or part.first in in_a_table or _holds_figures(context.rows, part):
            continue
        if options and _AN_OPTION.search(part.text.lower()):
            continue
        said = _without_header(context.rows, part)
        if not diary or names_an_order(fold(said).text):
            yield from ((part.first, item) for item in _ITEM_OF_THE_MINUTES.split(said))


def _support(text: str, delay: bool) -> float:
    """How much in a text says that it describes the change: words for work, a reason, a request and some length."""
    words = text.lower()
    found = len(work_words(text))
    if len(text.split()) < 7 or not found and not delay:
        return 0
    opening = starts_with_work(text) or bool(_WE.match(words))
    return min(found, 3) + bool(_WHY.search(words)) + 1.5 * bool(_WANT.search(words)) + 0.5 * opening + delay + min(len(text), 240) / 160


def _without_header(rows: list[Row], part: Paragraph) -> str:
    """A paragraph of an email without the "From: ... Sent: ..." in front of it."""
    header = re.sub(r"\s+", " ", rows[part.first].text)
    return part.text[len(header):] if part.last > part.first and _MAIL_HEADER.match(header) and part.text.startswith(header) else part.text


def _holds_figures(rows: list[Row], part: Paragraph) -> bool:
    """True for lines of a table or a price list, such as "Days for this change   0"."""
    lines = rows[part.first: part.last + 1]
    figures = [r for r in lines if ends_in_a_sum(r) or re.search(r"\.{6,}", r.text) or len(r.cells) > 1 and re.fullmatch(r"[-+($]*[\d,.]+[)%-]*", r.cells[-1].text)]
    return 2 * len(figures) > len(lines)
