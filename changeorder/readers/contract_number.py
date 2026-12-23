"""The number of the contract, which is easily mixed up with the numbers of projects, bids and jobs."""

from __future__ import annotations

import re

from ..evidence import Context, Reading, settle
from ..labels import clean, find
from ..layout import Row
from ..parse import find_dates, find_days
from ..wording import fold

_CONTRACT = [
    re.compile(r"\b(?:sub)?(?:contract|agreement)(?: ?(?:agreement|no\.?|id|ref\.?|numbered|is|:|,))* "),
    re.compile(r"\b(?:contract|agreement)\b[^.]{0,120}?\breference "),
]

_WHOLE_ROW = [
    re.compile(r"contract for\W+(?=[^\s:]*-\d)([^\s:]+):", re.I),  # "Contract for:   PC-23041-01:Stonegate Commons Prime Contract"
    re.compile(r"contract ?/ ?job\b\W*(\S.*)", re.I),  # "Contract/Job #   24-0117"
]
_MARK = r"(?:[xX\u00d7\u2713\u2714\u2611\u2612]|[\[(]\s*[xX]?\s*[\])])"


# The standard terms a contract is written on, and the parts of its documents.
_NOT_A_CONTRACT = re.compile(
    r"^(?:AIA|EJCDC|DBIA|AGC|JCT|NEC|FIDIC|CCDC|CONSENSUSDOCS?|ASTM|ACI|FAR|SHEETS?|DRAWINGS?|DWG|SECTIONS?|SPEC\w*|ITEMS?|PLANS?|DETAILS?|PAGES?|EXHIBITS?|ARTICLES?|DIVISION|PARAGRAPH|PART|LINE|NOTES?|ATTACHMENTS?|SCHEDULE|LOT)\b"
    r"|^[AG][1-7]\d\d(?:-\d{4})?$", re.I)


def reference(text: str) -> str | None:
    """The identifier at the start of the text, or None if there is none.

    It has to look like one: capitals and digits, two digits at least, and not a
    date, a sum of money or a number of days.
    """
    taken: list[str] = []
    text = re.sub(rf"^\s*{_MARK}\s+(?=\S)|^\W*(?:no|nr|number)\b[\s.:#]*(?=\S)", "", text, flags=re.I)
    for token in clean(text).split()[:5]:
        bare = token.strip(".,;:()")
        if taken and not re.search(r"\d", bare) and len(bare) > 2:
            break
        looks_right = re.fullmatch(r"[A-Z0-9][A-Z0-9./&-]*", bare) or (not taken and re.fullmatch(r"(?=.*\d)(?=.*[-/])[\w./-]+", bare))
        if not looks_right or (not taken and not re.search(r"\d", bare) and len(bare) > 6):
            break
        taken.append(bare)
        if bare != token.lstrip("("):
            break
    whole = len(taken) == len(clean(text).split()) and re.fullmatch(r"[A-Z]", taken[-1] if taken else "")  # "WTP 1907 A"
    while taken and not re.search(r"\d", taken[-1]) and not whole:
        taken.pop()
    value = " ".join(taken)
    if _NOT_A_CONTRACT.match(value):
        return None
    digits = len(re.findall(r"\d", value))
    if digits < 2 or (value.isdigit() and (digits < 3 or re.fullmatch(r"(?:19|20)\d\d", value))):
        return None
    if find_dates(value) or find_days(text[: len(value) + 14]) or re.match(r"\d{1,3}(?:,\d{3})+|\d+\.\d\d$", value):
        return None
    return value


def _answer(text: str) -> str | None:
    """What stands beside "Contract No.:". A job let in parts can have "2" as its whole contract number."""
    return reference(text) or (text if re.fullmatch(r"\d{1,2}|[A-Z]-?\d", text) else None)


def _without_marks(row: Row) -> Row:
    """The row without the cells that only hold a tick, which some forms print between the label and the number."""
    cells = [c for c in row.cells if not re.fullmatch(_MARK, c.text)]
    return Row(cells, row.page, row.top, row.bottom) if cells and len(cells) < len(row.cells) else row


def read_contract_number(context: Context) -> Reading:
    candidates = []
    rows = [_without_marks(row) for row in context.rows]
    for hit in find(rows, "contract_number", lambda t: _answer(t) is not None, context.running):
        label = fold(hit.label).text
        if "contract id code" in label:
            continue  # on federal forms this box holds a letter for the kind of contract
        value = _answer(hit.text) if hit.score >= 2.7 else reference(hit.text)
        if value or hit.where == "blank" and hit.score >= 3:
            of_the_owner = bool(re.search(r"\b(?:prime|main|master|head|owner'?s?)\b", label))  # on a subcontract the other number is the one that changes
            candidates.append(context.candidate(value, hit.score - 0.6 * of_the_owner, "label" if value else "blank", hit.row, hit.quote))
    for i, row in enumerate(rows):
        for m in filter(None, (pattern.match(row.text) for pattern in _WHOLE_ROW)):
            if reference(m[1]):
                candidates.append(context.candidate(reference(m[1]), 2.9, "label", i, row.text))
    for first, _, text in context.pieces():
        folded = fold(text)
        for m in (m for pattern in _CONTRACT for m in pattern.finditer(folded.text)):
            value = reference(text[folded.original_end(m.end()):])
            if value and not re.search(r"\b(?:bid|grant|loan|purchase)\W*$", folded.text[: m.start()]):
                candidates.append(context.candidate(value, 2.4, "wording", first, text))
    return settle(context, candidates, lambda a, b: _bare(a) == _bare(b))


def _bare(number: str) -> str:
    """009430 and 9430 are the same contract."""
    return re.sub(r"\W", "", number).upper().lstrip("0")
