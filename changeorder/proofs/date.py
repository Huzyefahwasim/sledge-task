"""Whether quoted words prove the date of a change order."""

from __future__ import annotations

import re

from ..labels import is_about_another as is_a_decoy, is_label, is_label_of
from ..parse import find_dates, find_money
from ..quotes import Spot
from ..wording import any_of, fold
from .setting import is_about_another, lies_aside

_IN_FRONT = re.compile(r"(?i)\W*(?:\b(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?\b|\b(?:is|was|the)\b|\([^)]*\))\W*$")  # "Date (MM/DD/YYYY)", "dated the", "Sent: Wednesday"
_ITS_OWN = re.compile(
    r"\b(?:change (?:orders?|requests?|notice|slip|directive|proposal)|contract change|cos?|cors?|pcos?|scos?|modification|amendment|variation|(?:this|the) (?:order|request)|(?:this|supplemental) agreement|extra|directive)\b")
_ANOTHER_DATE = any_of(
    r"\b(?:(?:sub)?contracts?|agreement|bids?|tender|award\w*|proceed|complet\w+|finish\w*|due|quot\w+|invoiced?|drawings?|plans?|sheets?|sketch|specifications?|report|letter|e?mail|visit\w*|inspect\w+|meetings?|signed|received|executed|accepted|notice (?:of|no|to)|"
    r"approved|approval|rejected|voided|start\w*|expir\w+|deliver\w*|ship\w*|minutes|permits?|rfi|asi|bulletin|submittals?|revis\w+|warrant\w*|insurance|printed|hearing|valid|until|before|after|since|by|from|begin\w*|began|poured|last|photo\w*|birth)\b")
_OF_AN_EVENT = re.compile(r"\bon$|\b(?:export|file|data)\b")  # "The header was found cracked on"
_NEVER = re.compile(r"\b(?:completion|letting|proceed|expir\w+|warranty)\b")
_EARLIER = re.compile(r"\b(?:last|latest|previous|prior|earlier|original|next|other) (?:\w+ )?(?:change|order|request|modification|amendment|cos?|cor)\b")
_WRITTEN = r"(?:issued|(?<!bids )(?<!were )opened|sent|written(?: up)?|made|prepared|submitted|raised|filled out|filed|entered|added|created|logged|drafted|requested|ordered|initiated|proposed)"
_DATED = re.compile(rf"\b(?:effective|(?:^|effective |{_WRITTEN} )as of|day of|{_WRITTEN}(?: on)?)\W*$")
_BY_SOMEBODY = re.compile(rf"\b{_WRITTEN}(?: by)?\W+(?P<name>(?:[\w.'&-]+\W+){{0,5}}[\w.'&-]+)\W*$")  # "Requested by: Dana Whitlock, March 12, 2025"
_A_DATE = re.compile(r"\b(?:dated?|dtd|dt|datum|day)\b")
_SAYS_NO_MORE = re.compile(  # a label that says no more than that this is the date of the paper
    rf"(?:\b(?:dated?|dtd|dt|datum|day|month|year|time|{_WRITTEN}|issu(?:e|ance)|preparation|submission|creation|entry|initiation|request|req|proposal|change|order|form|document|ticket|notice|memo|recap|record|effective|this|the|our|it|it'?s|today|today's|of|on|and|is|was|as|dd|mm|yy|yyyy|\d+(?:st|nd|rd|th))\b|[\W_])*")
_HAS_NO_DATE = re.compile(r"(?im)^\W*date(?: \w+){0,3}\s*:[\s_.]*$")
_A_TOWN = re.compile(r"[a-z][a-z .'-]{2,30},")  # "Harlow, March 12, 2025"
_A_STAMP = re.compile(r"\b(?:draft|copy|original)\b")
_PRINTED_THEN = re.compile(r"\W*\d{1,2}:\d\d.*\bpage\b")  # "03/12/2025 8:14 AM   Page 1"
_NOT_THE_DATE = re.compile(r"(?i)\b(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?\b|\d{1,2}:\d\d(?::\d\d)?|\b[AP]M\b|[\W_]")


def proves_date(value: str, spot: Spot) -> bool:
    """True when the quoted words give this day as the date of the change order."""
    if lies_aside(spot):
        return False
    day_first = spot.paper.context.day_first
    texts = [re.sub(r"(?<=\d)T(?=\d\d:?\d\d)", " ", text) for text in spot.readings()]  # "2025-03-12T08:14"
    found = [(text, d) for text in texts for d in find_dates(text, day_first)]
    return any(d.value.isoformat() == value and _is_its_date(text, d.start, d.end, spot) for text, d in found)


def holds_date(value: str, spot: Spot) -> bool:
    """True when the day is in the quoted words and they do not call it the date of something else: "written up 1-9-24"."""
    if lies_aside(spot):
        return False
    found = [(text, d) for text in spot.readings() for d in find_dates(text, spot.paper.context.day_first) if d.value.isoformat() == value]
    return any(not _is_another_date(spot.named(d.start, text), spot) and not _is_beside_a_signature(spot, d.start, text) for text, d in found)


def _is_another_date(label: str, spot: Spot) -> bool:
    label = re.sub(r"^\W*revision ", "", label)  # "Revision dated", on a change order that is one
    return bool(_OF_AN_EVENT.search(label) or is_a_decoy("date", label) or is_about_another(label, spot) or _EARLIER.search(label) or _NEVER.search(label) or _ANOTHER_DATE.search(label))


def _is_its_date(text: str, start: int, end: int, spot: Spot) -> bool:
    """True when the words beside a date say that it is the date of the change order."""
    rear = fold(text[end:]).text
    if re.match(r"-\w", text[end:]) or re.search(r"\w-$", text[:start]) or _PRINTED_THEN.match(rear):
        return False  # "Project 3-19-0088-027"
    cell = re.split(r"\s{3,}|\n", text[:start])[-1]
    start -= len(cell) - len(_IN_FRONT.sub("", cell))
    beside = spot.names_in_front(start, text)
    label = re.sub(r"^\d{1,2}[a-z]? |\([^)]*\)$" if beside else r"^\d{1,2}[a-z]? |\([^)]*\)?$", "", _A_STAMP.sub("", spot.named(start, text))).strip(" .:")
    if not beside and not is_label(label) and (len(label.split()) > 5 or not (_ITS_OWN.search(label) or _ANOTHER_DATE.search(label) or _A_DATE.search(label))):
        label = ""  # what stands in the next column
    if is_a_decoy("date", label) or is_about_another(label, spot) or _EARLIER.search(label) or _NEVER.search(label) or _is_a_later_one(label, spot):
        return False
    somebody = _BY_SOMEBODY.search(label)
    if somebody and not _ANOTHER_DATE.search(somebody["name"]) and not _A_DATE.search(somebody["name"]):
        return True
    ours = [m.end() for m in _ITS_OWN.finditer(label)]
    if _ANOTHER_DATE.search(label[max(ours, default=0):]):
        return False  # "Change Order No. 4 was approved on"
    if ours:
        return True
    if _A_TOWN.fullmatch(label) and _HAS_NO_DATE.search(spot.paper.text):
        return False  # "Mill Street Garage, June 9, 2025" on a form whose "Date: ____" is empty
    if label in ("", "date", "dated") or _A_TOWN.fullmatch(label):
        return not _is_beside_a_signature(spot, start, text) and (label != "" or _stands_alone(spot) or _is_sent_then(spot))
    if _A_DATE.search(label):
        return bool(_SAYS_NO_MORE.fullmatch(label))
    if label == "on" and beside and ":" not in text[max(0, start - 3): start]:
        return _is_sent_then(spot)  # "On March 12, 2025 the crew found"
    return label == "on" or is_label_of("date", label) or bool(_DATED.search(label))


def _is_a_later_one(label: str, spot: Spot) -> bool:
    """True for "Effective date" on a form that also has a "Date issued"."""
    return "effective" in label and bool(re.search(r"\bdate (?:issued|prepared|of issu\w+)\b|\bissu(?:e|ance) date\b", spot.paper.said))


def _stands_alone(spot: Spot) -> bool:
    """True for a date that fills its cell near the top of a page, as in a letter."""
    context, row = spot.paper.context, spot.row
    if row is None:
        return False
    top = row - next(i for i, r in enumerate(context.rows) if r.page == context.rows[row].page)
    return top < 20 and any(find_dates(c.text) and len(_NOT_THE_DATE.sub("", c.text)) <= 17 for c in context.rows[row].cells)


def _is_sent_then(spot: Spot) -> bool:
    """True for the head of an email or a comment."""
    part = spot.paper.context.part_of(spot.row) if spot.row is not None else None
    return part is not None and part.sent is not None and spot.row - part.start < 4


# Beside a signature --------------------------------------------------------------

_SIGNING = any_of(r"/ ?s ?/", r"\bsign(?:ed|ature|atures)?\b", r"\b(?:approved|accepted|authorized|recommended|executed|attest)\b", r"(?<!requested)(?<!submitted)(?<!prepared)(?<!initiated)(?<!issued)(?<!proposed)(?<!ordered)(?:^|\s)by\s?:")
_PARTY = r"(?:owner|client|customer|contractor|subcontractor|builder|architect|engineer|inspector|consultant|city|county|town|district|agency|surety)"
_A_SIGNER = re.compile(rf"\b(?:{_PARTY}|signature|name|title|p\.? ?e|president|manager|director|superintendent|officer|clerk|mayor|principal|chair\w*|partner)\b")

_A_PERSON = re.compile(r"\W*(?:[A-Z][\w'\u2019-]*\.? ){1,3}[A-Z][\w'\u2019-]+\W*")
_WITH_A_TITLE = re.compile(r"[a-z.], (?:p\.? ?e|(?:\w+ ){0,2}(?:president|manager|director|superintendent|officer|clerk|mayor|principal|partner))\b")  # "Dana Whitlock, P.E."


def _is_beside_a_signature(spot: Spot, start: int, text: str) -> bool:
    """True when the line, or one right above it, is there to be signed, and for a date with a party in front or a signer's name under it."""
    row, rows = spot.row, spot.paper.context.rows
    if row is None:
        return False
    if any(_SIGNING.search(fold(r.text).text) for r in rows[max(0, row - 2): row + 1]):
        return True
    if any("dated" in fold(c.text).text for r in rows[max(0, row - 2): row + 1] for c in r.cells if re.search(r"\bcontract\b", fold(r.text).text) and len(r.cells) > 1):
        return True  # "Modification of contract no.   Dated"
    if len(re.findall(r"\bdated?\b", fold(rows[row].text).text)) > 1:  # several dates side by side
        return not any(_ITS_OWN.search(heading) for heading in spot.over(start, text))
    cells = [fold(c.text).text for c in rows[row].cells]
    named = next((k for k, cell in enumerate(cells) if _A_DATE.search(cell)), None)
    alone = next((k for k, c in enumerate(rows[row].cells) if find_dates(c.text)), 0) if named is None else 0  # a date without the word "date"
    front = cells[(named or alone) - 1] if named or alone else ""
    under_the_price = any(find_money(r.text) for r in rows[max(0, row - 40): row] if r.page == rows[row].page)
    if alone and under_the_price and (_A_SIGNER.search(front) or _A_PERSON.fullmatch(rows[row].cells[alone - 1].text)):
        return True  # "Owner: Ann Lee, City of Harlow   3/14/2025"
    if ":" not in front and _WITH_A_TITLE.search(front) or under_the_price and _A_SIGNER.search(front) and (":" not in front or re.fullmatch(rf"\W*(?:the )?{_PARTY}\W*", front)):
        return True  # "The Contractor   Date 3/14/2025"
    above = fold(rows[row - 1].text).text if row and rows[row - 1].page == rows[row].page else ""
    if under_the_price and (re.match(r"\W*x [a-z]", front) or _WITH_A_TITLE.search(above) or re.match(r"\W*(?:name|title)\b", above)):
        return True  # "X Dana Whitlock   Date 3/14/2025", and a date under "Title: Mayor"
    below = [fold(c.text).text for c in rows[row + 1].cells] if row + 1 < len(rows) and rows[row + 1].page == rows[row].page else []
    return any(re.fullmatch(r"\W*date\W*", cell) for cell in below) and any(_A_SIGNER.search(cell) for cell in below)
