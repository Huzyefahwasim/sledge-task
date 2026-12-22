"""Split a document into its parts and work out which part is the change order.

A packet can hold a cover letter, the change order, a supplier's quote, a log of
older changes and a few emails. "Amount" in the log is not the amount we want, so
every part gets a kind, and every kind gets a weight that is added to the score of
whatever is found in it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from .layout import Document, Row
from .labels import find, is_label, opens_with_label
from .parse import find_dates, find_money, tidy_order_number, writes_day_first
from .wording import fold

_KINDS = [
    ("log", re.compile(r"\b(?:log|register|listing|orders to date|last change orders|change history)\b")),
    ("quote", re.compile(r"\b(?:quote|quotation|proposal|estimate|budget only|takeoff|invoice|work ?sheet|cost (?:sheet|detail|breakdown|summary|proposal))\b")),
    ("cover", re.compile(r"\b(?:transmittal|staff report|agenda|consent calendar|minutes|interoffice|memo|memorandum|change record|clarification|authorization letter)\b")),
    ("form", re.compile(
        r"\b(?:change (?:order|notice|request|slip|sheet|directive)|contract change|subcontract change|variation (?:order|request)|modification|amendment"
        r"|field directive|work ticket|work order revision|order for change|order change)\b|^(?:pco|cor|sco|rco|co|vo|vr|fd)[ -](?:no )?\d")),
]
WEIGHTS = {"primary": 0.7, "form": -0.8, "message": 0.0, "plain": 0.0, "cover": -0.6, "quote": -1.5, "log": -2.0}

# What a real change order form tends to have on it.
_FORM_PARTS = [re.compile(p) for p in (
    r"\boriginal\b", r"\b(?:new|revised|adjusted|amended|after)\b.*\b(?:contract|subcontract|agreement|total|sum|price|value|amount)\b",
    r"\b(?:prior to|before|current|previous)\b", r"\bthis (?:change|order|contract change|modification|revision|request|item)\b",
    r"\b(?:days?|weeks|time|completion|schedule)\b", r"\b(?:by|signature|signed|sign|accepted|approved)\b", r"\bdate[ds]?\b",
    r"\b(?:contract|agreement|subcontract) (?:no|id|nbr)\b", r"\b(?:description|scope|explanation|nature of|what changes|details)\b",
)]

# Headings over the prices of a change order, which make a part of their own only at the top of a page.
_PRICE_HEADING = re.compile(r"\b(?:cost (?:sheet|details?|breakdown|summary)|price breakdown|breakdown|work ?sheet|takeoff|estimate)\b")

# Lines that belong to the form again after a table of earlier changes or a price list in the middle of it.
_FORM_AGAIN = {
    "log": re.compile(r"^(?:contract time|time|schedule|days|status|approv\w+|accepted|recommended|authorized|owner|contractor|subcontractor|architect|engineer|requested by|description|sign\w+|by|reason)\b[^:]{0,40}:"),
    "quote": re.compile(r"^(?:contract time|status|owner|contractor|days added|this change)\b[^:]{0,40}:"),
}

# "per your quote" and "Invoice to follow" speak of another paper and are not the title of one.
_ONLY_MENTIONS = re.compile(r"^\W*(?:as|per|see|refer\w*|from|with|in|under|by|based)\b|\b(?:quoted|invoiced|is|are|was|were|has|have)\b|\b(?:attached|enclosed|follows?)\W*$", re.I)
# Work on a "cash register in the lobby" or on doors rated for "90 minutes".
_A_THING = re.compile(r"\d minutes\b|\b(?:log|register|minutes|memo|listing) (?!of|for|no|to|from|by|as|and|item|sheet|number|date)[a-z]", re.I)

_ONLY_ON_A_FORM = re.compile(
    r"\bthis change(?: order)?\b.{0,20}(?::|\d)|^\W*(?:days (?:added|requested|granted)|(?:added|additional|extra) (?:days|time)|contract (?:sum|price|time|amount)|(?:new|original|revised) contract|status|requested by|change order (?:no|number))\b")

_HEADER_LINE = re.compile(r"^\s*(from|sent|to|cc|subject|date|re)\s*:", re.I)
_WROTE = re.compile(r"^\s*On (?P<when>.{4,30}?\d{4}),?(?: at)? [\d:]+\s*(?:[AP]M)?,? (?P<who>[^<\n]+?)\s*(?:<[^>]*>)? wrote:", re.I)
_WEBMAIL = re.compile(
    r"^\s*(?P<who>[A-Z][\w.'\u2019-]*(?: [A-Z][\w.'\u2019-]*){1,3})(?: <[^>]*>)?\s+(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? )?(?P<when>[A-Z][a-z]{2,8}\.? \d{1,2}(?:, \d{4})?),?(?: at)? \d{1,2}:\d\d ?[AP]M")
_BREAK = re.compile(r"^(?:attachment|enclosure|exhibit|appendix|encl\.?) (?:no\.? )?[a-z0-9]{1,2}\b[^.]{0,60}$")
_ASIDE = re.compile(r"\b(?:for comparison|for reference|reference only|superseded|example)\b")


@dataclass
class Section:
    kind: str
    start: int
    end: int
    sender: str | None = None
    sent: date | None = None
    resumes: Section | None = None  # the part that goes on here after a table in the middle of it


def split(doc: Document) -> list[Section]:
    """Cut the document at page tops, titles and email headers."""
    rows = doc.rows
    day_first = writes_day_first(doc.text)
    parts: list[Section] = []
    top_of_page = 0
    for i, row in enumerate(rows):
        new_page = i == 0 or row.page != rows[i - 1].page
        sender, sent = _message_start(rows, i, day_first)
        if not sender and parts and parts[0].kind == "message":
            sender, sent = _comment_start(rows, i, day_first, parts[0].sent)
        if new_page:
            top_of_page = i
            if not sender and (not parts or parts[-1].kind != "message"):
                parts.append(Section("plain", i, len(rows)))
        if sender:
            parts.append(Section("message", i, len(rows), sender, sent))
            continue
        current = parts[-1]
        kind = _title_kind(row)
        if kind == "quote" and i - top_of_page > 3 and current.kind in ("plain", "form") and _PRICE_HEADING.search(fold(row.text).text):
            continue
        if kind and kind != "form" and current.kind == "form" and _is_a_line_of_the_form(rows, i, top_of_page, current.start):
            continue
        if kind and kind != current.kind and not (current.kind == "message" and kind != "form"):
            heading = current.kind == "cover" and kind == "form" and i - current.start < 3 and current.start == top_of_page  # "SITE MEMO" over "CO 5"
            if heading or current.kind == "plain" and i - current.start < 8 and current.start in (top_of_page, i - 1):
                current.kind = kind  # the title belongs to everything above it on the page
            else:
                parts.append(Section(kind, _top_of_block(rows, i, current), len(rows)))
        elif _BREAK.match(fold(row.text).text) and not _ends_a_sentence(row.text) or (current.kind == "log" and _is_heading(row) and i - current.start > 2):
            parts.append(Section("plain", i, len(rows)))
        elif current.kind in _FORM_AGAIN and len(parts) > 1 and top_of_page < current.start < i and _FORM_AGAIN[current.kind].match(fold(row.text).text):
            before = parts[-2].resumes or parts[-2]
            if before.kind in ("plain", "form"):
                parts.append(Section(before.kind, i, len(rows), resumes=before))
    for this, following in zip(parts, parts[1:]):
        this.end = following.start
    parts = _join_pages(rows, [p for p in parts if p.end > p.start])
    _mark_primary(rows, [p for p in parts if not p.resumes])
    for part in parts:
        part.kind = part.resumes.kind if part.resumes else part.kind
    return parts


def _ends_a_sentence(text: str) -> bool:
    return bool(re.search(r"[a-z0-9][.,;]$", text.strip()))


def _is_a_line_of_the_form(rows: list[Row], i: int, top_of_page: int, title: int) -> bool:
    """True for a line that only looks like the title of another paper.

    "Quote date      June 1, 2025" is one field among others, and a line close under
    "Description: Replace two drains" goes on with it. In both cases more of the form
    follows. A quote that was pasted under the form has only prices after its title.
    """
    row, over = rows[i], rows[i - 1]
    if _A_THING.search(row.text):
        return True
    if row.cells[0].text.isupper() or not _the_form_goes_on(rows, i):
        return False
    if min(len(row.cells), len(over.cells)) > 1 and over.page == row.page and abs(over.cells[1].x0 - row.cells[1].x0) < 3 and is_label(over.cells[0].text):
        return True
    top = i
    while top > max(top_of_page, i - 60) and rows[top].top - rows[top - 1].bottom < 0.7 * max(rows[top].bottom - rows[top].top, 0.9):
        top -= 1
    first = rows[top + (top == title)]
    return i - top_of_page > 3 and top < i and (opens_with_label(first.text) or len(first.cells) > 1 and is_label(first.cells[0].text))


def _the_form_goes_on(rows: list[Row], i: int) -> bool:
    """True when a field that only a change order has stands below this line, before the next title or page."""
    for row in rows[i + 1: i + 30]:
        if row.page != rows[i].page:
            return False
        if (":" in row.text or len(row.cells) > 1) and _ONLY_ON_A_FORM.search(fold(row.text).text) and not row.cells[0].text.isupper():
            return True
        if _title_kind(row):
            return False
    return False


def _top_of_block(rows: list[Row], i: int, current: Section) -> int:
    """Go up from a title to the first line of its block, which may be the name of the project."""
    if current.kind != "message":
        return i
    top = i
    while top - 1 > current.start and i - top < 4 and rows[top].page == rows[top - 1].page and rows[top].top - rows[top - 1].bottom < 0.5 and len(rows[top - 1].text) < 80:
        top -= 1
    return top


def _join_pages(rows: list[Row], parts: list[Section]) -> list[Section]:
    """Put the pages of one form back together.

    They open with the same heading, repeat a line such as "Contract 12-07, change
    order 5", have the same number in the same field, or are numbered "Sheet 1 of 2"
    and "Sheet 2 of 2".
    """
    joined = parts[:1]
    for part in parts[1:]:
        last = joined[-1]
        title = next((r.text for r in rows[part.start: min(part.start + 8, part.end)] if _title_kind(r) == "form"), "")
        repeated = re.search(r"\d", title) and any(r.text == title for r in rows[last.start: last.end])
        goes_on = part.kind == "form" and (repeated or rows[part.start].text == rows[last.start].text)
        if last.kind == "form" and part.kind in ("form", "plain") and rows[part.start].page != rows[part.start - 1].page:
            here, before = _printed_number(rows, part, 6), _printed_number(rows, last, 14)
            goes_on = goes_on or (here == before if here and before else part.kind == "plain" and _is_next_sheet(rows, last, part))
        if last.kind == "form" and goes_on:
            last.end = part.end
        else:
            joined.append(part)
    return joined


def _printed_number(rows: list[Row], part: Section, depth: int) -> tuple[bool, str] | None:
    """Whether the top of a part has a field for a request or an order, and the number in it."""
    top = rows[part.start: min(part.start + depth, part.end)]
    hits = [h for h in find(top, "change_order_number", lambda t: tidy_order_number(t) is not None) if h.text and h.score >= 2.7]
    if not hits:
        return None
    best = max(hits, key=lambda h: h.score)
    return bool(re.search(r"\b(?:request|proposal|proposed|cor|pco|rco)\b", fold(best.label).text)), tidy_order_number(best.text)


_SHEET = re.compile(r"\b(?:page|sheet) (\d) of (\d)\b")


def _is_next_sheet(rows: list[Row], last: Section, part: Section) -> bool:
    """True when the two pages are numbered one after the other, out of the same small number of pages."""
    counts = []
    for page in (rows[part.start - 1].page, rows[part.start].page):
        lines = [fold(r.text).text for r in rows[last.start: part.end] if r.page == page]
        counts.append(next((m.groups() for line in lines[-3:] + lines[:3] for m in [_SHEET.search(line)] if m), None))
    first, second = counts
    return bool(first and second) and first[1] == second[1] and int(first[0]) + 1 == int(second[0]) and int(first[1]) <= 4


def _title_kind(row: Row) -> str | None:
    """The kind of part that a row announces, if it reads like a title."""
    if any(find_money(c.text) for c in row.cells):
        return None
    whole = fold(" ".join(c.text for c in row.cells)).text
    if len(whole.split()) <= 5 and _KINDS[-1][1].search(whole):
        return "form"
    for k, cell in enumerate(row.cells[:3]):
        words = fold(cell.text).text
        if re.search(r":$", words):
            return None  # a label, so the rest of the row is its value
        if len(re.findall(r"[a-z0-9]+", words)) > (8 if k == 0 else 5) or re.search(r":\s|\bthis\b", words) or _ends_a_sentence(cell.text) or _ONLY_MENTIONS.search(cell.text):
            continue
        for kind, pattern in _KINDS:
            if pattern.search(words):
                return kind
    return None


def _is_heading(row: Row) -> bool:
    letters = re.sub(r"[^A-Za-z]", "", row.text)
    return len(row.cells) <= 2 and len(letters) >= 4 and not re.search(r"\d{2}", row.text) and letters.isupper()


def _message_start(rows: list[Row], i: int, day_first: bool) -> tuple[str | None, date | None]:
    """Sender and date when an email starts on this row."""
    text = rows[i].text
    quoted = _WROTE.match(text) or _WROTE.match(" ".join(r.text for r in rows[i:i + 2]))
    if quoted:
        when = find_dates(quoted["when"], day_first)
        return tidy_sender(quoted["who"]), when[0].value if when else None
    webmail = _WEBMAIL.match(text)
    if webmail and i + 1 < len(rows) and re.match(r"to:? \w", rows[i + 1].text):
        when = find_dates(webmail["when"], day_first)
        return webmail["who"], when[0].value if when else None
    if not re.match(r"^\s*from\s*:", text, re.I):
        return None, None
    header = [r.text for r in rows[i:i + 7]]
    names = {m.group(1).lower() for line in header for m in [_HEADER_LINE.match(line)] if m}
    if not ("sent" in names or {"subject", "date"} <= names or "@" in text or re.search(r"\bsent\s*:", text, re.I)):
        return None, None
    sent = None
    for line in header:
        found = find_dates(line, day_first)
        if found and re.search(r"\b(?:sent|date)\s*:", line, re.I):
            sent = found[0].value
            break
    who = re.split(r"\bsent\s*:", re.sub(r"^\s*from\s*:", "", text, flags=re.I), flags=re.I)[0]
    return tidy_sender(who) or None, sent


_STAMP = re.compile(r"^(?:(?P<day>today|yesterday)|(?P<date>.{6,20}?\d{4})),?(?: at)? \d{1,2}:\d\d(?: ?[AP]M)?$", re.I)


def _comment_start(rows: list[Row], i: int, day_first: bool, today: date | None) -> tuple[str | None, date | None]:
    """Sender and date when a comment in a thread starts here: a name with a time stamp underneath."""
    name, stamp = rows[i].text, _STAMP.match(rows[i + 1].text) if i + 1 < len(rows) else None
    if not stamp or not re.fullmatch(r"[A-Z][\w.'\u2019-]*(?: [A-Z][\w.'\u2019-]*){0,3}", name):
        return None, None
    if stamp["date"]:
        found = find_dates(stamp["date"], day_first)
        return (name.title() if name.isupper() else name), found[0].value if found else None
    sent = today - timedelta(days=stamp["day"].lower() == "yesterday") if today else None
    return (name.title() if name.isupper() else name), sent


def tidy_sender(text: str) -> str:
    """The name out of "Renata Koslowe <rkoslowe@example.com>"."""
    return re.sub(r"\s*[<(\[].*$|\s*\S+@\S+", "", text).strip(" \"',:")


def _mark_primary(rows: list[Row], parts: list[Section]) -> None:
    """Pick the part that looks most like a finished change order."""
    subjects = [a for a, b in zip(parts, parts[1:]) if b.kind == "message" and a.end - a.start <= 4]  # the heading over a printed email
    forms = [p for p in parts if p.kind == "form" and p not in subjects or p.kind == "plain" and p.end - p.start > 15]

    def completeness(order: int, part: Section) -> float:
        lines = [fold(r.text).text for r in rows[part.start:part.end]]
        text = "\n".join(lines)
        titled = part.kind == "form"
        return sum(bool(p.search(text)) for p in _FORM_PARTS) + titled - 0.3 * order - 3 * bool(_ASIDE.search(" ".join(lines[:3])))

    ranked = sorted(((completeness(k, p), p) for k, p in enumerate(forms)), key=lambda pair: -pair[0])
    best = next((part for score, part in ranked if part.kind == "form" or score >= 6), None)
    if best:
        best.kind = "primary"


def row_weights(doc: Document, parts: list[Section]) -> list[float]:
    """A score adjustment for every row of the document."""
    weights = [0.0] * len(doc.rows)
    has_form = any(p.kind == "primary" for p in parts)
    for part in parts:
        if has_form or part.kind in ("message", "plain") or any(p.kind == "message" for p in parts):
            weights[part.start:part.end] = [WEIGHTS[part.kind]] * (part.end - part.start)
    return weights
