"""Which change order a piece of the document is about."""

from __future__ import annotations

import re

from ..parse import ORDINALS, TENS, UNITS, find_money
from ..quotes import Spot, order_key
from ..wording import fold

_ORDER = r"(?:change (?:orders?|requests?|proposals?|notices?)|modifications?|amendments?|variations?|cos?|cors?|pcos?|scos?|ccos?|rcos?|vos?)"
_NUMBER = r"[a-z]{0,3}-?\d[\w-]*"
_JOINED = r" ?(?:,|-|&|\b(?:to|thru|through|and)\b) ?(?:no )?"
_NAMED = re.compile(rf"\b{_ORDER}(?: no)?[^\w$\u20ac\u00a3]{{0,3}}(?P<numbers>{_NUMBER}(?:{_JOINED}{_NUMBER})*)(?![.,]\d)")
_IN_WORDS = re.compile(rf"\b{_ORDER}(?: no)? (?P<word>{'|'.join([*UNITS, *TENS])})\b|\b(?P<nth>{'|'.join(ORDINALS)}|\d+(?:st|nd|rd|th)) (?:change (?:order|request)|modification|amendment|variation)\b")
_THIS_ONE = re.compile(r"\bthis (?:\w+ )?(?:change|order|request|modification|amendment|variation|co|cor|pco|revision|proposal)\b")
_LISTED = re.compile(r"\W*(?:[A-Za-z]{2,3}[- ]?)?0*(?P<number>\d{1,3})\W*")
_DECIDED = re.compile(r"\b(?:approved|rejected|denied|pending|void(?:ed)?|executed|open|closed|withdrawn|cancell?ed)\W*$")
_SEVERAL = re.compile(rf"\b(?:{_ORDER}|changes|(?:work )?orders|requests)(?: no)?\W{{0,3}}{_NUMBER}{_JOINED}{_NUMBER}")


def named_orders(words: str) -> set[str]:
    """The numbers of all change orders that folded words speak of: "change orders 1 and 2", "our third change order"."""
    found = {order_key(number) for m in _NAMED.finditer(words) for number in re.findall(_NUMBER, m["numbers"])}
    for m in _IN_WORDS.finditer(words):
        found.add(str((UNITS | TENS).get(m["word"]) or ORDINALS.get(m["nth"]) or re.sub(r"\D", "", m["nth"] or "0")))
    return found


def is_about_another(words: str, spot: Spot) -> bool:
    """True when folded words name change orders by their numbers, and this one is not among them."""
    named = named_orders(words)
    return bool(named) and named.isdisjoint(spot.paper.own)


_IN_BRACKETS = re.compile(r"\([^)]*\)?")  # "Add $1,150.00 (change order 1 was $480.00)"


def speaks_of_another(spot: Spot, at: int | None = None, text: str = "") -> bool:
    """True when the sentence around the words is about another change order: "Change Order No. 3 added ten days".

    For a value in a row of cells only its label and the first cell of the row count.
    """
    if at is not None and spot.row is not None and len(spot.paper.context.rows[spot.row].cells) > 1:
        near = f"{spot.row_label()} {spot.named(at, text)}"
    else:
        front, rear = spot.front(), spot.rear(len(spot.words), spot.words)[: spot.left_on_the_line()]
        near = f"{_IN_BRACKETS.sub(' ', front)[-90:]} {fold(spot.words).text} {_IN_BRACKETS.sub(' ', rear)[:60]}"
    return is_about_another(near, spot) and not _THIS_ONE.search(fold(" ".join(spot.lines)).text)


_A_NUMBER = re.compile(r"(?i)#|\bnum(?:ber)?s?\b|\bnos?\b(?=\W{0,3}[\w-]*\d|\.? ?[|:])")


def without_numbers(words: str) -> str:
    """The words without the "No." of "Contract No.: HC-2023-17", which is not the answer no."""
    return _A_NUMBER.sub(" ", " ".join(words.split()))


def is_about_several(words: str) -> bool:
    """True for "changes 1 thru 3"."""
    return bool(_SEVERAL.search(words))


def lies_aside(spot: Spot) -> bool:
    """True for words in a log, in a supplier's quote, or in a form or an email about another change order."""
    row, own = spot.row, spot.paper.own
    if row is None:
        return False
    if stands_apart(spot):
        return True
    context = spot.paper.context
    page = spot.paper.orders_by_page.get(context.rows[row].page)
    if page and page not in own and own & set(spot.paper.orders_by_page.values()):
        return True  # a second form in the same file
    return context.part_of(row).kind != "primary" and len(context.parts) > 1 and bool(own) and is_about_another(spot.paper.part_text(row), spot)


def stands_apart(spot: Spot) -> bool:
    """True for a supplier's quote and for the lines of a log that list other change orders, when there is a form or a message besides."""
    context, row = spot.paper.context, spot.row
    if row is None:
        return False
    on_the_form, cells = context.part_of(row).kind == "primary", context.rows[row].cells
    listed = _LISTED.fullmatch(cells[0].text) if len(cells) > 3 else None  # "4   2/3/2025   Hose bibs   $1,840.00   Approved"
    if listed and (not on_the_form or find_money(context.rows[row].text) and _DECIDED.search(fold(context.rows[row].text).text)):
        return listed["number"] not in spot.paper.own
    return not on_the_form and context.weight[row] <= -1


_ASKED_FOR = re.compile(r"\b(?:requested|proposed|claimed|quoted?|asked|submitted|original(?:ly)?)\b")
_OPTION = r"\b(?:option|alternate|scheme|alternative) (?:no )?([a-z]|\d{1,2})\b"


def was_settled(label: str, kind: str, figure: str, printed: float, spot: Spot) -> bool:
    """True for "Amount requested" on a page with an "Amount approved", or with a sentence such as "We agreed on $8,600.00", and another figure."""
    asked = _ASKED_FOR.search(label)
    if not asked and not re.fullmatch(rf"\W*(?:{kind})\W*", label):
        return False
    agreed = r"(?:approved|agreed|accepted|granted|negotiated|awarded|allowed)"
    called = rf"\b(?:(?:{kind}) {agreed}|{agreed} (?:{kind}))\b"
    said = re.findall(rf"{called}\W*(\d[\d,]*(?:\.\d+)?)|\b{agreed}(?: \w+)? (?:for|at|on|to) ({figure})", spot.paper.said)
    others = {abs(float(re.sub(r"[^\d.]", "", "".join(pair)).strip(".") or 0)) for pair in said}
    return any(abs(other - abs(printed)) >= 0.005 for other in others) or bool(asked and not others and re.search(called, spot.paper.said))


def is_another_option(label: str, spot: Spot) -> bool:
    """True for the price of "Option A" when there is an option B, unless the page says that A was chosen."""
    named = re.search(_OPTION, label)
    if not named or len(set(re.findall(_OPTION, spot.paper.said))) < 2:
        return False
    this, chosen = rf"\boption {named[1]}\b", r"(?:select|cho[os]|accept|approv|tak|used|prefer|want|go(?:ing)? with|went with)"
    return not re.search(rf"{this}(?: \w+){{0,3}} {chosen}|{chosen}\w*(?: \w+){{0,2}} {this}", spot.paper.said)


def is_titled(pattern: re.Pattern, spot: Spot) -> bool:
    """True when something near the words says it: their line, the two lines above, or the title when they stand in the head of a form."""
    if pattern.search(f"{spot.around()} {fold(' '.join(spot.lines)).text}"):
        return True
    context, row = spot.paper.context, spot.row
    start = context.part_of(row).start if row is not None else 0
    return row is not None and row - start < 12 and bool(pattern.search(fold(" ".join(r.text for r in context.rows[start: row + 6])).text))
