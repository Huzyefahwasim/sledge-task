"""The places to sign on the change order: whose they are and whether somebody has signed there.

signatures.py finds them in the picture of a page. Pasted text has no picture, so there
the typed lines are read:

    Contractor: /s/ Bo Diaz          Date: 6/9/2025
    Owner:      ____________________ Date: ________
"""

from __future__ import annotations

import re
from dataclasses import replace

from ..evidence import Context
from ..layout import Cell, Row, Signature
from ..parse import find_dates, find_money
from ..parties import party_in
from ..sections import Section
from ..wording import VOCABULARY, fold

_SIGNER = (
    r"(?:by|signed|signature|sign|owner|contractor|subcontractor|architect|engineer|builder|client|customer|homeowner|vendor|inspector|consultant|district|director|superintendent|manager|mayor|"
    r"finance|public works|approved|accepted|recommended|for the \w+|authorized|project manager|general contractor|agency)")
PARTY = (
    r"(?:owner|(?:sub)?contractor|architect|engineer|builder|client|customer|homeowner|vendor|supplier|consultant|district|city|town|county|village|agency|authority|board|council|"
    r"superintendent|manager|director|mayor)")
_LEADS_ON = rf"(?!\s*(?!(?i:dated?|title|name|{_SIGNER})\b)[\w$£€(])"  # "Added by this order ........ 9 days" is not a line to sign on
BLANK_LINE = rf"(?<![_.-])(?:_{{6,59}}|\.{{6,59}}{_LEADS_ON}|-{{8,59}})(?![_.-])"  # longer ones only separate parts of the page
_MARK = re.compile(rf"(?P<signed>/s/(?!\s*_)|\(signed\)|/ ?signed\))|{BLANK_LINE}", re.I)
_NAME = re.compile(r"\b(?:[A-Z][\w.'’-]*\s+){1,3}[A-Z][\w'’-]+")
_CALENDAR = set("january february march april may june july august september october november december sept monday tuesday wednesday thursday friday saturday sunday".split())

_WAITING_LABEL = re.compile(r"^(?!\w+ (?:on|at|date|amount|with)\b)(?:(?:approved|accepted|authorized|agreed)(?: (?:by|for))?(?: the)?(?: \w+){0,4}|(?:[\w'’]+ ){0,3}(?:signature|sign here)|signed(?: by)?)$")
_BESIDE_IT = re.compile(r"^(?:(?:print(?:ed)? )?name|title|date|by|its|(?:approved|accepted|signed) (?:on|at|date)|date (?:approved|accepted|signed))?$")
_OTHER_BLANK = re.compile(r"\b(?:dated?|name|title|its|print(?:ed)?|company|address|phone|no|number|amount|price|sum|others?|specify|explain|remarks?|notes?|comments?)\W*$|[$£€]\s*$", re.I)  # "Date: ________"
_ASKS_A_NAME = re.compile(r"\b(?:requested|prepared|initiated|originated|issued|drawn|entered|written|proposed) by\W*$")
_APPROVED_BY = re.compile(r"\W*(?:approved|accepted|authorized|recommended|reviewed)(?: (?:by|for))?\W*", re.I)
_NEXT_PARTY = re.compile(  # where the lines of another party begin
    rf"\W*(?:(?P<party>(?:[\w.'’]+ ){{0,3}}?(?:(?:{PARTY}(?:['’]s)?|witness(?:ed)?|notary(?: public)?|surety)(?: signature)?(?: \([^)]*\))?|(?:approved|accepted|authorized|recommended|submitted|reviewed|witnessed)(?: by)?))"
    r"|by|signed|signature|x)\s*(?::|_{3,}|/s/|$)", re.I)
_NO_PARTY = re.compile(r"^\W*(?:[\w'’]+ )?(?:witness(?:ed|es)?(?! whereof)|notary|surety)\b|\b(?:when|if|as) (?:required|applicable|needed)\b")  # an empty line for one of these is not a missing approval
_UNSIGNED = re.compile(rf"^(?:[\w'’]+ ){{0,3}}?{PARTY}s?\W+(?:not (?:yet )?signed|unsigned|(?:signature\W+)?(?:awaited|missing|outstanding|pending|required)|awaiting (?:signature|approval)|to sign)\W*$")
_NOT_SIGNING = re.compile(
    r"\b(?:prepared|requested|submitted|asked(?: for)?|checked|issued|entered|proposed|initiated|made out|drawn up) by\b|\b(?:valid|until|once|when|must|please|copy)\b"
    r"|\b(?:to be|to sign|to countersign|to approve|to follow|will be|not|yet|previously|pending|unsigned|awaiting|drawings?|submittals?|plans|minutes)\b")
_DECIDES = re.compile(r"\b(?:approved|authorized(?= by\b|\W*$|\W*:)|(?:owner|client|customer|homeowner|district|city|county|town|village|agency|mayor)s?)\b")
_MAY_DECIDE = re.compile(r"\b(?:accepted|director)\b")
_COMPANY = re.compile(r"\bcontractor|\b(?:inc|llc|pllc|llp|ltd|corp|company|construction|paving|builders|electric|mechanical|plumbing|roofing)\b")
_WORKS_BELOW = r"\b(?:subcontractor|vendor|supplier)"


def signature_lines(context: Context, passed_over: set[int]) -> dict:
    """How many places to sign are signed and how many are empty, and whose the empty ones are."""
    rows, first, drawn = context.rows, 0, []
    primary = any(p.kind == "primary" for p in context.parts)
    apart = {"log", "quote", "cover", "form"} if primary else {"log", "quote", "cover"}
    typed = {i: _on_row(rows, i, context.part_of(i)) for i, row in enumerate(rows) if context.part_of(i).kind not in apart and i not in passed_over and not find_money(row.text)}
    for page in context.doc.pages:
        on_page = range(first, first + len(page.rows))
        in_print = [place.signed for i in on_page for place in typed.get(i, ())]
        better = page.source == "ocr" and any(in_print) and len(in_print) > len(page.signatures)  # a list of signers with typed names and dates
        kinds = {context.part_of(i).kind for i in on_page}
        if page.signatures and not better and ("primary" in kinds or not primary and kinds & {"plain", "form", "message"}):
            drawn += [(place, first) for place in page.signatures]
        first += len(page.rows)
    places = drawn or [(place, i) for i, found in typed.items() for place in found]
    signed = [place.who for place, _ in places if place.signed]
    return {
        "signed": len(signed),
        "blank": len(places) - len(signed),
        "row": places[-1][1] if places else 0,
        "enough": _can_approve(signed, [place.who for place, _ in places]),
        "empty": [party_in(place.who) or f"signature line {n}" for n, (place, _) in enumerate(places, 1) if not place.signed],
    }


def _can_approve(signed: list[str], everybody: list[str]) -> bool:
    """True when these signatures approve the change once no line is empty. Whoever asks for it cannot do that alone, and a single name may be his."""
    asks = _WORKS_BELOW if any(re.search(_WORKS_BELOW, fold(who).text) for who in everybody) else r"\bcontractor"
    others = [who for who in signed if _decides(who) or not re.search(asks + r"|\b(?:submitted|requested|prepared) by\b", fold(who).text)]
    return any(_decides(who) for who in others) or bool(others) and len(signed) > 1


def _decides(who: str) -> bool:
    """True when the one who signs here has the last word. "Accepted: Marlow Paving, Inc." may be the contractor who agrees."""
    words = fold(who).text
    return bool(_DECIDES.search(words)) or bool(_MAY_DECIDE.search(words)) and not _COMPANY.search(words)


# Typed lines -----------------------------------------------------------------------

def has_name(text: str) -> bool:
    """True when somebody's name is in the text. "City Engineer" and "Council May 20" are none."""
    named = (re.findall(r"[a-z]+", m.group().lower()) for m in _NAME.finditer(text))
    return any(not all(w in VOCABULARY or w in _CALENDAR or len(w) < 3 or re.fullmatch(f"{_SIGNER}|{PARTY}", w) for w in words) for words in named)


def is_signer_heading(row: Row) -> bool:
    """True for "ACCEPTED   RECOMMENDED   APPROVED" across the top of a signature block."""
    return len(row.cells) >= 2 and not re.search(BLANK_LINE, row.text) and all(re.fullmatch(rf"{_SIGNER}(?: by)?", fold(c.text).text.strip(" :.")) for c in row.cells)


def signs_below(rows: list[Row], i: int) -> bool:
    """True when the next lines are there to be signed, so that "APPROVED" above them is a heading and not a stamp."""
    return any(_MARK.search(row.text) or re.match(r"(?:by|sign(?:ed|ature)?|name|date|title)\W*(?::|$)", fold(row.cells[0].text).text) for row in rows[i + 1: i + 3])


def _on_row(rows: list[Row], i: int, part: Section) -> list[Signature]:
    """Every place to sign on this row."""
    long, down = part.end - part.start, (i - part.start) / (part.end - part.start)
    if part.kind != "primary":
        long, down = len(rows), max(down, i / len(rows))  # the page with the signatures can be a part of its own
    plain = not re.search(r"\b(?:sign\w*|approved|accepted|authorized)\b|/s/", fold(rows[i].text).text)
    if len(rows[i].cells) > 12 or plain and down < 0.35 and long >= 15:
        return []  # "Contractor: ________" at the top asks for the name of the company
    near = max(0, i - 6)
    places = [place for block in _blocks(rows[i]) for place in _in_block([*rows[near: i], block, *rows[i + 1: i + 9]], i - near)]
    return [place for place in places if not (place.signed and plain and down < 0.5)]  # "Owner: Ann Lee   Date: June 3, 2025" in the heading of a form


def _blocks(row: Row) -> list[Row]:
    """The row cut where another party begins, as in "Owner: ________   Contractor: ________", without the lines of a witness."""
    pieces = []
    for cell in row.cells:
        cuts = [0, *(k for k in range(1, len(cell.words)) if "___" in cell.words[k - 1].text and _NEXT_PARTY.match(" ".join(w.text for w in cell.words[k: k + 6])))]
        pieces += [Cell(cell.words[a:b]) for a, b in zip(cuts, [*cuts[1:], None])]
    blocks: list[list[Cell]] = [[]]
    for piece, following in zip(pieces, [*pieces[1:], None]):
        starts, before = _NEXT_PARTY.match(piece.text), "  ".join(c.text for c in blocks[-1])
        behind = starts and starts["party"] and not re.search(r"[:_]", piece.text) and (not following or _NEXT_PARTY.match(following.text))  # "Signed: ________  Owner"
        if starts and not behind and (_MARK.search(before) or find_dates(before) or starts["party"] and has_name(before)):
            blocks.append([])
        blocks[-1].append(piece)
    return [replace(row, cells=cells) for cells in blocks if cells and not _NO_PARTY.search(fold("   ".join(c.text for c in cells)).text)]


def _in_block(rows: list[Row], i: int) -> list[Signature]:
    """The places to sign in the part of a row that belongs to one party, or on a row of lines without any words."""
    row = rows[i]
    text = re.sub(r"(\w+)\.{2,}", lambda m: m[0] if re.fullmatch(_SIGNER, fold(m[1]).text) else m[1] + " ", row.text)  # "STATUS....... APPROVED"
    words = fold(text).text
    if is_signer_heading(row):
        names, dated = _names_below(rows, i)
        if dated:
            return [Signature(row.text, True)] * names
    empty = _empty_places(rows, i)
    if empty or is_signer_heading(row):
        return [Signature(who, False) for who in empty]
    if _UNSIGNED.match(words):
        return [Signature(row.text, False)]
    if not re.search(r"[a-z]", words):
        return _on_bare_lines(rows, i)
    marks = list(_MARK.finditer(text))
    if any(m["signed"] for m in marks) or marks and _is_signature_row(rows, i, words):
        return _at_marks(rows, i, text, marks)
    if re.match(rf"^(?:\w+ ){{0,2}}{_SIGNER}s?\b", words) or re.search(r"\bsign(?:ed|s)\b", words):
        if _NOT_SIGNING.search(words) or any(_empty_places(rows, j) for j in range(i + 1, min(i + 5, len(rows)))):
            return []  # under "By: Ann Lee" there is still an empty line to sign on
        beside = [c.text for c in row.cells[1:]]
        if re.search(r"\bdated?\W*$", words) and not find_dates(text) and has_name(text.partition(":")[2] or "   ".join(beside)):
            return [Signature(text, False)]  # "Approved by: Ann Lee   Date:" waits for its date
        named = has_name(text.partition(":")[2] or " ".join(beside)) and find_dates(text) or beside and re.search(r"\bsignature$", fold(row.cells[0].text).text.strip(" :")) and has_name(beside[0])
        return [Signature(text, True)] * (_typed_signatures(row) or (1 if named else 0))
    return []


def _at_marks(rows: list[Row], i: int, text: str, marks: list[re.Match]) -> list[Signature]:
    """One place for each "/s/" and each blank line of a row with words on it."""
    places, end = [], 0
    for m, following in zip(marks, [*marks[1:], None]):
        front, behind = text[end: m.start()], text[m.end(): following.start() if following else None]
        end = m.end()
        if not m["signed"] and (_OTHER_BLANK.search(front) or places and not re.search(r"\w", front)):
            continue  # for the date, with or without the word
        if not m["signed"] and _ASKS_A_NAME.search(fold(front).text) and not re.search(r"\bdate", text, re.I):
            continue
        cell = _cell_at(rows[i], m.start())
        who = next((part for part in (front, behind) if party_in(part)), None) or _printed_at(rows, i, cell, under_first=False) or front + behind
        if not m["signed"] and _APPROVED_BY.fullmatch(who):
            who = next((text for text in _under_it(rows, i, cell) if party_in(text) and len(text.split()) <= 6), who)  # "Ann Lee, Mayor" says more
        places.append(Signature(who, bool(m["signed"])))
    return places


def _cell_at(row: Row, position: int) -> Cell:
    """The cell that holds this character of the text of the row."""
    for cell in row.cells:
        position -= len(cell.text) + 3
        if position < 0:
            return cell
    return row.cells[-1]


def _on_bare_lines(rows: list[Row], i: int) -> list[Signature]:
    """Lines without any words beside them. What they are for is printed under them or over them."""
    places = []
    for cell in rows[i].cells if _MARK.search(rows[i].text) else ():
        over = _next_to(rows, i - 1, cell) if i and rows[i].top - rows[i - 1].bottom < 0.5 else ""
        under = _next_to(rows, i + 1, cell)
        if "/s/" in over.lower() or find_money(over) or find_money(under) or re.match(r"(?:from|sent|to|subject)\s*:", under, re.I):
            continue  # signed right over the line, or the line belongs to a sum or parts two messages
        who = _printed_at(rows, i, cell, under_first=True) or (under if has_name(under) and len(under.split()) <= 6 else "")
        above = " ".join(fold(r.text).text for r in rows[max(0, i - 4): i])
        if has_name(over) and re.search(r"\b(?:sign\w*|contractor|owner|architect|builder|by)\b", above):
            places.append(Signature(who or over, True))  # a name written on the line
        elif who and not has_name(over):
            places.append(Signature(who, False))
    return [place for place in places if not _NO_PARTY.search(fold(place.who).text)]


def _next_to(rows: list[Row], j: int, cell: Cell) -> str:
    """What stands in this row at the place of a cell of another row."""
    return next((c.text for c in rows[j].cells if c.x0 < cell.x1 and c.x1 > cell.x0), "") if 0 <= j < len(rows) else ""


def _under_it(rows: list[Row], i: int, cell: Cell) -> list[str]:
    """What is printed in the two rows under a place to sign, as far as the next one."""
    under = []
    for j in range(i + 1, min(i + 3, len(rows))):
        if _MARK.search(rows[j].text):
            break
        under.append(_next_to(rows, j, cell))
    return under


def _printed_at(rows: list[Row], i: int, cell: Cell, under_first: bool) -> str:
    """The party or the word "Signature" printed under or over a place to sign."""
    under = _under_it(rows, i, cell)
    over = [_next_to(rows, j, cell) for j in range(i - 1, max(-1, i - 5), -1) if not re.fullmatch("_{6,}", _next_to(rows, j - 1, cell))]  # without the words under another line
    near = under + over[:2] if under_first else over + under
    named = [text for text in near if len(text.split()) <= 9 and not find_money(text)]
    return next((text for text in named if party_in(text) or _NO_PARTY.search(fold(text).text)), None) or next((text for text in named if re.fullmatch(r"\W*(?:x|by|sign(?:ed|ature)?(?: by)?)\W*", text, re.I)), "")


def _empty_places(rows: list[Row], i: int) -> list[str]:
    """The labels on this row, such as "Signature:" or "Approved by:", that have nothing beside or below them."""
    labels = [re.sub(r"^\W+|\W+$", "", fold(c.text).text) for c in rows[i].cells]
    waiting = [bool(_WAITING_LABEL.match(label)) or bool(re.fullmatch(PARTY, label)) and "date" in labels and _is_among_signers(rows, i) for label in labels]
    if not any(waiting) or not all(waits or _BESIDE_IT.match(label) for waits, label in zip(waiting, labels)) or re.match(r"\W{2}", rows[i].text):
        return []
    for row in rows[i + 1: i + 4]:
        if row.page == rows[i].page and (_MARK.search(row.text) or has_name(row.text) or find_dates(row.text)):
            starts = _NEXT_PARTY.match(row.text)
            if starts and starts["party"] and not _heads_all(rows, i, labels):
                break  # that is the line of the next one
            return []  # the heading of a signature block
    return [cell.text if party_in(cell.text) else _printed_at(rows, i, cell, under_first=False) or cell.text for cell, waits in zip(rows[i].cells, waiting) if waits]


def _heads_all(rows: list[Row], i: int, labels: list[str]) -> bool:
    """True for "Agreed to:" right over the lines of two or more parties, when none of them has signed above it."""
    signs = [bool(m and m["party"]) and bool(_MARK.search(r.text) or find_dates(r.text)) for r in rows for m in [_NEXT_PARTY.match(r.text)]]
    return len(labels) == 1 and not re.search(rf"\b{PARTY}s?\b", labels[0]) and sum(signs[i + 1: i + 9]) > 1 and not any(signs[max(0, i - 3): i])


def _is_among_signers(rows: list[Row], i: int) -> bool:
    """True for "Owner:   Date:" right under "Contractor: Bo Diaz   Date: 6/9/2025"."""
    return any(_NEXT_PARTY.match(r.text) and (find_dates(r.text) or _MARK.search(r.text)) for r in rows[max(0, i - 3): i + 4])


def _typed_signatures(row: Row) -> int:
    """How many people sign on this row, as in "Signed  N. Corrigan   Signed  R. Pruwell"."""
    total = 0
    for k, cell in enumerate(row.cells):
        said = re.search(r"(?i)\b(?:signed|signs|by)\b", cell.text) or (total and re.match(r"for\b", cell.text))
        if said:
            beside = cell.text[said.end():] + "  " + (row.cells[k + 1].text if k + 1 < len(row.cells) else "")
            total += has_name(beside) or bool(re.match(r"\s*\d", beside))
    return total


def _names_below(rows: list[Row], i: int) -> tuple[int, bool]:
    """How many names and whether any dates stand under a row of signature headings."""
    names, dated = 0, False
    for row in rows[i + 1:i + 5]:
        if _MARK.search(row.text):
            return 0, False
        if len(row.cells) == len(rows[i].cells):
            names = max(names, sum(bool(re.search(r"[A-Z][\w.]*\s+[A-Z]\w+", c.text)) for c in row.cells))
            dated = dated or len(find_dates(row.text)) >= 2
    return names, dated


def _is_signature_row(rows: list[Row], i: int, words: str) -> bool:
    """True when the blank line beside some words waits for a signature and not for a price or a number of days."""
    if re.search(r"\b(?:days?|price|amount|add|deduct|no|completion|adjustment|agenda|will assign|title|name)\b", words) and not re.search(r"\b(?:by|sign\w*)\b", words):
        return False
    if re.match(rf"^\W*(?:x\b|(?:\w+ ){{0,2}}{_SIGNER}\b)", words):
        return True
    return any("/s/" in r.text.lower() or has_name(r.text) and find_dates(r.text) for r in rows[max(0, i - 4): i + 4])  # a blank line among signed ones
