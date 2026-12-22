"""The date of the change order itself, among all the other dates on the page."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from functools import lru_cache

from ..evidence import Candidate, Context, Reading, ends_in_a_sum, settle
from ..labels import Hit, find, is_about_another, is_label, is_label_of
from ..layout import Cell, Row
from ..parse import find_dates, find_money, impossible_date
from ..sections import Section
from ..wording import fold
from .messages import change_message
from .order_number import names_an_order, read_order_number

_DATED = re.compile(
    r"\b(?:change order|change|order|co|cor|pco|request|modification|amendment|variation|directive|supplemental agreement|it|it['’]s)\b(?: request| proposal)?(?: no)?(?: \W?(?=\w*\d)[\w-]+)?"
    r"(?:\W{1,3}(?:is |was |hereby |has been )*(?:dated|made(?: and entered into)?(?: on)?(?: this)?(?: the)?|entered into(?: on)?(?: this)?(?: the)?|issued(?: on)?)|\W{1,2}of)(?: as of)?\W*$")
_AN_ORDER = re.compile(r"\b(?:change|order|co|cor|pco|request|modification|amendment|variation|directive|notice|revision|supplemental)\b")
_MADE_AS_OF = re.compile(r"\bthis (?:change order|amendment|modification|supplemental agreement)\b[^.;]{0,150}\b(?:is|was) (?:hereby )?(?:made|entered into|made and entered into)(?: effective)? (?:as of|on)\W*$")
_OF_ANOTHER_PAPER = re.compile(r"\b(?:contract|(?<!supplemental )agreement|quote|proposal|letter)\W+(?:\w+\W+){0,2}$|\boriginal\b")
_NOT_ITS_DATE = re.compile(
    r"\b(?:(?:sub)?contract|agreement|award\w*|bids?|completion|complete|finish\w*|meeting|due|(?<!entry was )(?<!request was )received|signed|print|printed|run|rev|revised|expires?|proceed|tender|opened|opening|fax|returned|quote|"
    r"proposal|from|to|by|before|after|until|since|void|voided|form|start\w*|on file|stamp|as of|approved|rejected|refused|valid|holds?|entered|original)\W*(?:\w+\W+){0,2}$"
    r"|\b(?:sub)?contract\b(?:(?!\bchange\b)[^.;]){0,40}\bdated\W*$|\b(?<!order )(?<!change )of\W*$")
_ORDER_BEFORE = re.compile(r"\b(?:change order|change|order|co|cor|pco|modification|amendment|variation)(?: request)?(?: no)?\W{0,3}([a-z]{0,3}\W?\d{1,4}[a-z]?)\W+(?:\w+\W+){0,3}$")
_REPLACED = re.compile(r"\b(?:replace[sd]?|supersede[sd]?)\b[^.;]{0,60}$")
_STAMP = re.compile(r"(?i)\W*(?:received|approved|rejected|entered|posted|paid|filed|scanned|copy|void)(?: by\b[^:]{0,60})?\W*$")
_PRINTED_AT = re.compile(r"\d:\d\d.{0,80}\bpage\b|\b(?:export\w*|print\w*|user)\b.{0,80}\d:\d\d")  # "Mill Street Garage   6/9/2025 8:22 AM   Page 1"
_WEEKDAY = r"\b(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?\b"
_TIME_OR_DAY = re.compile(rf"(?i){_WEEKDAY}|\d{{1,2}}:\d\d|\b[AP]M\b|[\W_]")
_GOES_ON = re.compile(r",? [a-z]")  # "October 21, 2025, moves two doors", the end of a sentence from the line above
_BEHIND_A_LABEL = re.compile(rf"(?::|\bdate)\W{{0,12}}(?:{_WEEKDAY}\W{{0,3}})?$")

_ROLE = (
    r"(?!(?:attn|attention|to|from|cc|for)\b)(?:the )?(?:[a-z]+ ){0,2}(?:owner|contractor|subcontractor|architect|engineer|surety|consultant|developer|client|customer|tenant|homeowner|vendor|witness|"
    r"manager|director|president|mayor|clerk|officer|superintendent|inspector|representative|administrator|chair\w*|secretary|treasurer|commissioner|principal|agent)")
_ONLY_A_ROLE = re.compile(rf"\W*{_ROLE}\W*")
_SIGNER = re.compile(
    r"/s/|^\W*by\s*:|\b(?!(?:submitted|requested|prepared|issued|created|written|drafted|drawn|checked|entered|raised|ordered|initiated|originated|proposed)\b)\w+\W+by\s*:"
    r"|^\W*(?:accepted|approved|authorized|agreed|recommended|executed|acknowledged)\b[^\d:.]{0,20}\bby\b[^\d:.]{0,40}$"
    r"|^\W*(?:accepted|approved|authori[sz]ed|agreed|executed|signed)\b[^\d:.]{0,20}\b(?:for|on behalf of)\b"
    r"|^\W*signed\b|\bsigned by\b|\(signed\)|\bsignature\b|\battest\b|\bprinted name\b|\bname and title\b|^\W*(?:required |other )?approvals\b(?! *(?:date|no)\b)", re.I)
_NAME_AND_TITLE = re.compile(r"(?m)^\W*(?:printed? )?name\s*:.*\n(?:.*\n)?\W*title\s*:", re.I)
_WRITER = re.compile(r"\b(?:requested|submitted|prepared|initiated|originated|proposed|issued) by\b|\b(?:requestor|requester|originator)\b", re.I)
_SIGNED_ONLINE = re.compile(r"\b(?:docusigned|(?:electronically|digitally) signed)\b", re.I)
_LINE_TO_SIGN = re.compile(r"(?<!_)_{8,}[^_]*\bdate\b", re.I)
_LINE_TO_FILL_IN = re.compile(r"\b(?:no|job|project|contract|to|for|(?:submitted|requested|prepared|issued|ordered|initiated|proposed) by)\W*$")
_WROTE_IT = re.compile(r"\b(?:prepared|written|drafted|created|submitted|requested|initiated|originated|proposed) by\b")  # the day of the draft counts when the form has no other date
_NAMES_THE_ORDER = 2.6  # the score of a label such as "Change order date", which no place to sign has


def read_date(context: Context) -> Reading:
    message = change_message(context)
    told = list(_in_sentences(context))
    return settle(context, [*_labelled(context), *_on_two_lines(context), *told, *_near_the_top(context, message), *_of_the_message(context, message, told)])


def _labelled(context: Context) -> Iterable[Candidate]:
    """Every date behind a label, and every such label that has nothing behind it."""
    rows = context.rows

    def opens_with_a_date(text: str) -> bool:
        first = next(iter(find_dates(text, context.day_first)), None)
        if first is None:
            return impossible_date(text[:40]) is not None
        return first.start < 14 and not _NOT_ITS_DATE.search(fold(text[: first.start]).text + " ")

    for hit in find(rows, "date", opens_with_a_date, context.running):
        if context.part_of(hit.row).kind == "message" or _REPLACED.search(fold(hit.label.partition(":")[0]).text):
            continue
        if _is_of_another_paper(rows, hit) or _ends_a_longer_label(rows, hit):
            continue
        if hit.score < _NAMES_THE_ORDER and _is_signing_area(rows, hit.row, hit.cell, bool(hit.text)):
            continue
        found = find_dates(hit.text, context.day_first)
        value = found[0].value.isoformat() if found else None
        of_its_writer = _WROTE_IT.search(fold(" ".join(c.text for c in rows[hit.row].cells[: hit.cell])).text)
        yield context.candidate(value, hit.score - 1.2 * bool(of_its_writer), "label" if value else "blank", hit.row, hit.quote)


def _on_two_lines(context: Context) -> Iterable[Candidate]:
    """"Date of | November 6, 2025" over "Change order:", where the label needs two lines of a narrow column."""
    rows = context.rows
    for i, (row, under) in enumerate(zip(rows, rows[1:])):
        for cell, answer in zip(row.cells, row.cells[1:]):
            if not re.fullmatch(r"\W*date of(?: the| this)?", fold(cell.text).text):
                continue
            rest = next((c.text for c in under.cells if abs(c.x0 - cell.x0) < 3), "")
            found = find_dates(answer.text, context.day_first)
            if found and found[0].start == 0 and is_label_of("date", fold(f"{cell.text} {rest}").text):
                yield context.candidate(found[0].value.isoformat(), 3.0, "label", i)


def _in_sentences(context: Context) -> Iterable[Candidate]:
    """"This change order, made on June 3, 2025, adds one door."."""
    for part in context.paragraphs:
        for d in find_dates(part.text, context.day_first):
            before = fold(part.text[max(0, d.start - 200): d.start]).text + " "
            its_own = (_DATED.search(before) or _MADE_AS_OF.search(before)) and not _OF_ANOTHER_PAPER.search(before) and not _REPLACED.search(before)
            if its_own and not _names_another_order(context, before):
                yield context.candidate(d.value.isoformat(), 2.4, "wording", part.first, part.text)


def _names_another_order(context: Context, before: str) -> bool:
    """True for "Change order 4, dated May 1, 2025" on change order 5."""
    named = _ORDER_BEFORE.search(before)
    own = _own_number(context) if named else ""
    return bool(own) and own != _digits(named[1])


@lru_cache(maxsize=1)
def _own_number(context: Context) -> str:
    return _digits(read_order_number(context).value or "")


def _digits(number: str) -> str:
    return re.sub(r"^\D*0*|(?<=\d)\D.*$", "", number)


def _near_the_top(context: Context, message: Section | None) -> Iterable[Candidate]:
    """A date without a label in the first lines, alone or beside the title."""
    rows = context.rows
    for part in context.parts:
        if part.kind in ("log", "quote") or (part.kind == "message" and part is not message):
            continue
        for i in range(part.start, min(part.start + 16, part.end)):
            found = find_dates(rows[i].text, context.day_first)
            if len(found) != 1 or ends_in_a_sum(rows[i]):
                continue  # nothing, a range, or an earlier change in the list of sums
            value, before = found[0].value.isoformat(), fold(rows[i].text[: found[0].start]).text + " "
            if not _TIME_OR_DAY.sub("", rows[i].text[: found[0].start] + rows[i].text[found[0].end:]):
                stamped = any(_STAMP.match(r.text) for r in rows[max(0, i - 1): i + 2])
                if not (stamped or any("________" in r.text for r in rows[max(0, i - 3): i]) or _is_signing_area(rows, i)):
                    yield context.candidate(value, 2.1 - 0.01 * i, "wording", i)
                continue
            words = fold(rows[i].text).text
            titled = names_an_order(words)
            goes_on = i in context.running and not before.strip() and _GOES_ON.match(rows[i].text[found[0].end:])
            if goes_on or not (titled or i - part.start < 5):
                continue
            if any(pattern.search(before) for pattern in (_BEHIND_A_LABEL, _NOT_ITS_DATE, _REPLACED)) or _PRINTED_AT.search(words):
                continue
            if not (before.endswith("dated ") and not _AN_ORDER.search(before) or _names_another_order(context, before)):
                yield context.candidate(value, 1.7 + 0.5 * titled, "wording", i)


def _of_the_message(context: Context, message: Section | None, told: list[Candidate]) -> Iterable[Candidate]:
    """The day an email was sent, when the email is the change order. A date that it gives for the change order itself comes first."""
    if message and message.sent:
        says = any(message.start <= c.row < message.end for c in told)
        yield context.candidate(message.sent.isoformat(), 1.9 if says else 2.4, "label", message.start)
    for around, inside in zip(context.parts, context.parts[1:]):
        if around.kind == "message" and around.sent and inside.kind == "primary" and context.rows[inside.start].page == context.rows[around.start].page:
            yield context.candidate(around.sent.isoformat(), 1.9, "wording", around.start)  # a form typed into the text of the email


def signing_dates(context: Context) -> list[date]:
    """The dates that stand beside signatures on the change order."""
    rows = context.rows
    signing = (i for i, row in enumerate(rows) if context.weight[i] >= 0 and ("/s/" in row.text or re.search(r"\bdate\b", fold(row.text).text) and _is_signing_area(rows, i)))
    return [d.value for i in signing for d in find_dates(rows[i].text, context.day_first)]


def _is_of_another_paper(rows: list[Row], hit: Hit) -> bool:
    """True for a date in a column headed "Contract information:", for "Contract no. MS-1187   Dated: 09/03/2024" and for "Drawings dated May 6, 2025"."""
    heading = _heading_over(rows, hit.row, hit.cell)
    if re.search(r"\b(?:contract|agreement|owner|architect|bid)\b", heading) and not re.search(r"\bchange\b", heading):
        return True
    before, dated, _ = fold(" ".join(c.text for c in rows[hit.row].cells[: hit.cell + 1])).text.rpartition("dated")
    if not dated:
        return False
    paper = fold(hit.label).text.rpartition("dated")[0]  # what is dated stands in front of it
    return bool(re.search(r"\b(?:contract|previous|prior|earlier|original)\b", before) or re.search(r"[a-z]", paper) and not _AN_ORDER.search(paper))


def _heading_over(rows: list[Row], i: int, k: int) -> str:
    """The folded heading of the column that a cell stands in, up to four rows above it."""
    cell = rows[i].cells[k]
    for row in reversed(rows[max(0, i - 4): i]):
        if row.page == rows[i].page and len(row.cells) >= 2 and all(re.search(r":(?:\s*\([^)]*\))?$", c.text) for c in row.cells):
            return " ".join(fold(c.text).text for c in row.cells if c.x0 < cell.x1 and c.x1 > cell.x0)
    return ""


def _ends_a_longer_label(rows: list[Row], hit: Hit) -> bool:
    """True for "Date:" when the line above it makes it "Signed change order received date:"."""
    above = rows[hit.row - 1] if hit.row else None
    if hit.cell or not above or above.page != rows[hit.row].page or len(above.cells) > 1 or not hit.label.rstrip().endswith(":"):
        return False
    over = above.cells[0]
    if abs(over.x0 - rows[hit.row].cells[0].x0) > 3 or re.search(r"[:\d]", over.text) or not is_label(over.text):
        return False
    return is_about_another("date", fold(f"{over.text} {hit.label}").text)


def _is_signing_area(rows: list[Row], i: int, k: int | None = None, filled: bool = True) -> bool:
    """True when a date in this row, or in this cell of it, belongs to a signature."""
    row = rows[i]
    line = _LINE_TO_SIGN.search(row.text)
    if line and not (filled and _LINE_TO_FILL_IN.search(fold(row.text[max(0, line.start() - 60): line.start()]).text)):
        return True
    if _has_date_twice(rows, i) or k is not None and _is_beside_a_signer(rows, i, k, filled) or re.match(r"\W*[xX]\s+[A-Z_]", row.text):
        return True
    near = [r.text for r in rows[max(0, i - 3): i + 1] if r.page == row.page]
    under = [r.text for r in rows[i + 1: i + 2] if r.page == row.page]
    if _NAME_AND_TITLE.search("\n".join(near)) and not any(_WRITER.search(r.text) for r in rows[max(0, i - 5): i]):
        return True
    return any(_SIGNER.search(text) for text in near) or any(_SIGNED_ONLINE.search(text) for text in near + under)


def _has_date_twice(rows: list[Row], i: int) -> bool:
    """True for "Date: 6/09/2025 | Date: 6/11/2025" under two signatures.

    "Date issued" and "Effective date" are two different questions, and so are the dates
    in the columns "Contract information" and "Change order information".
    """
    cells = [fold(c.text).text for c in rows[i].cells]
    captions = len(re.findall(r"(?<!contract )(?<!agreement )\bdate\b", " | ".join(cells)))
    if captions < 2 or any(find_money(r.text) for r in rows[max(0, i - 2): i]):
        return False
    alike = [k for k, words in enumerate(cells) if re.match(r"\W*date\b(?! (?:of|issued|created|prepared|written|raised|submitted)\b)", words)]
    return len(find_dates(rows[i].text)) < captions or len(alike) >= 2 and not any(re.search(r"\bcontract\b|\bchange\b", _heading_over(rows, i, k)) for k in alike)


def _is_beside_a_signer(rows: list[Row], i: int, k: int, filled: bool) -> bool:
    """True for "Owner | Date" and for the caption under a signature, "Dana Whitlock, Mayor | Date"."""
    cells = rows[i].cells
    is_an_answer = k > 1 and is_label(cells[k - 2].text) and not _is_a_role(cells[k - 2])  # "To: | Owner | Date:"
    if k and not is_an_answer:
        signer = cells[k - 1]
        if _is_a_role(signer) or re.fullmatch(r"\W*[xX]\W*", signer.text):
            return True
        if not filled and k + 1 == len(cells) and not re.search(r"[:\d]", signer.text) and not is_label(signer.text):
            return True
    if filled or i == 0 or rows[i - 1].page != rows[i].page:
        return False
    over = rows[i - 1].cells
    return all(_is_a_role(c) for c in over) or any(re.fullmatch(r"[_\s.-]{6,}", c.text) for c in over)


def _is_a_role(cell: Cell) -> bool:
    return bool(_ONLY_A_ROLE.fullmatch(fold(cell.text).text))
