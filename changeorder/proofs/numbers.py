"""Whether quoted words prove the number of the contract or of the change order.

Every number on a form has a noun in front of it, or a heading over it: "Contract No.",
"RFI No.", "Bid #". The last noun decides what the number belongs to.
"""

from __future__ import annotations

import re

from ..fields import same
from ..parse import ORDINALS, tidy_order_number
from ..quotes import Spot, bare, order_key
from ..readers.order_number import names_an_order
from ..wording import fold
from .setting import is_titled, stands_apart

_GENERIC = re.compile(
    r"(?:[^a-z0-9]|\b(?:nos?|id|code|ref|reference|number(?:ed)?|identifi(?:er|cation)|seq(?:uence)?|serial|is|was|the|our|your|this|new|of|being|modified|now|called|and date|date)\b|\((?:owner|contractor|contract|if any|optional)\))+$")
_A_CONTRACT = re.compile(r"\b(?:contracts?|subcontracts?|agreements?)(?:(?: no)?\W+(?:purchase order|p\.?o|order|agreement|and|or))*$|\bcontract ?/ ?(?:project|job)$")
_CONTRACT_FOR = re.compile(r"^\W*(?:sub)?contract for\b(?!.*\b(?:project|job|bid|po|order)\W*no).*\bno\W*$")  # "Contract for: pump station work, No. SC-118"
_AN_AMOUNT_OF = re.compile(r"^\W*(?:calendar |working |business )?(?:days?|weeks?|months?|years?|percent|%|dollars?)\b")

_KIND = r"(?:change|variation|modification|supplement(?:al|ary)|extra|field|construction|order|revision)"
_AN_ORDER = re.compile(
    rf"\b(?:changes?|cos?|cors?|pcos?|pcor|sco|cco|rco|vo|vr|fd|ccd|ewo|fwo|mod|modifications?|amendments?|variations?|extras?|supplements?|requests?|{_KIND}\W+(?:work )?(?:orders?|agreement|sheet|form|slip|notice|directive|proposal|memo|record|ticket|claim|entry|event|item)|"
    r"(?<!purchase )(?<!work )(?<!delivery )(?<!task )(?<!service )(?<!sales )(?<!job )(?<!shop )orders?)$")
_SHORT_FOR_IT = re.compile(r"(?:^|/ ?)(?:notice|directive|order|request|proposal)?$")  # under the title "Change Notice"
_WORK_ORDER = re.compile(r"\W*(?:\w+ )?work order\W*")  # a number of its own, except under the title "Extra Work Order"
_A_COUNT = re.compile(r"\b(?:orders|changes|modifications|amendments|variations|cos|(?:total|number of|count of) (?:\w+ ){0,2}\w+)$")  # "Previous change orders: 4"
_ANOTHER_ONE = re.compile(
    r"\b(?:original|previous|prior|earlier|last|replac\w+(?: by)?|t(?:akes|ook) the place of|supersed\w+(?: by)?|separate from|instead of|combined with|went into|see(?: also)?|includ\w+|related(?: to)?|before|after|since)\W*(?:\w+ ){0,2}\W*$")
_TOLD_OF = re.compile(r"^\W*(?:was|were|has|had|is (?:already |now )?(?:closed|paid|done|finished|approved)|already|added|covered|gave|for the first)\b")
_COUNTS_THINGS = re.compile(r"^\s*(?!(?:r(?:ev\w*)?|dated?|for|to|on|of|at|in|by|and|page|pg|sheet|(?:change )?(?:order|request|notice) no)\b)[a-z]{3,}")  # "4 doors"
_ORDER_WORD = re.compile(r"\b(?:change|co|cor|pco|sco|cco|rco|vo|vr|fd|modification|amendment|variation|supplement\w*|extra)\b")
_PREFIX = re.compile(r"(?:PCO|COR|SCO|CCO|RCO|PCOR|CCD|EWO|FWO|VO|VR|CN|FD)$")  # these belong to the number, CO does not
_COUNTED = re.compile(rf"\b(?:(\d{{1,3}})(?:st|nd|rd|th)|({'|'.join(ORDINALS)})) (?:change (?:order|request)|modification|amendment|variation)\b", re.I)
_ROMAN = {"II": "2", "III": "3", "IV": "4", "VI": "6", "VII": "7", "VIII": "8", "IX": "9", "XI": "11", "XII": "12"}


def _noun(label: str) -> str:
    """A label without the "No." at its end."""
    return _GENERIC.sub("", label)


def proves_contract_number(value: str, spot: Spot) -> str | None:
    """The contract number as it is printed, when the quoted words call it the number of a contract, a subcontract or an agreement."""
    for text in spot.readings():
        for code, start, end, _ in _codes(text):
            if bare(code) != bare(value) or not re.search(r"\d", code) or _AN_AMOUNT_OF.match(spot.rear(end, text)):
                continue
            noun = _noun(spot.named(start, text))
            if _A_CONTRACT.search(noun) or _CONTRACT_FOR.match(spot.named(start, text)) or not noun and re.search(r"\b(?:contract|agreement)\b", spot.front(start, text)):
                return _with_its_dashes(code, value)  # "Contract No. SC-118" and "the agreement made on 3 March, reference SC-118"
    return None


def _with_its_dashes(code: str, value: str) -> str:
    """The number in the spelling of the document, except where a scanner mixed up a letter or left a gap."""
    first, second = (re.sub(r"[\W_]", "", text).upper() for text in (code, value))
    return code if first == second and " " not in code else value


def proves_order_number(value: str, spot: Spot) -> str | None:
    """The change order number as it is printed, when the quoted words give this one. A prefix that was left out is put back."""
    if stands_apart(spot):
        return None
    for text in spot.readings():
        for m in _COUNTED.finditer(text):  # "our 4th change order"
            if str(ORDINALS.get((m[2] or "").lower()) or m[1]) == value and not _is_another_one(value, m.start(), m.end(), text, spot):
                return value
        for code, start, end, before in _codes(text):
            printed = _as_printed(code, before, spot.label(start, text), value)
            if printed and _is_of_an_order(code, start, end, text, spot) and not _is_another_one(code, start, end, text, spot):
                return printed
    return None


def _as_printed(code: str, before: str, label: str, value: str) -> str | None:
    """The number with its prefix, when it is the wanted one: "PCO 014" for the "014" behind "PCO No."."""
    name, own = "change_order_number", tidy_order_number(code)
    if own and " " in code and tidy_order_number(code.rpartition(" ")[0]) == own:
        return None  # "4 was approved", where only the 4 is the number
    tail = re.search(r"\bCO[-\s.#]*0*(\d+\w*)$", code)  # the end of "HC-2023-17-CO-004"
    found = [str(o) for o in (own, tail and tail[1], ORDINALS.get(code.lower()), _ROMAN.get(code)) if o]
    prefix = _PREFIX.search(before.upper()) or re.search(r"\b(pcor?|cor|rco|vo|vr|fd|ewo|fwo|ccd)\)?(?: no)?$", label)
    if prefix and code[:1].isdigit():
        longer = f"{prefix[0].split()[0].upper()} {code}"
        return longer if any(same(name, o, value) for o in (longer, *found)) else None
    if any(same(name, o, value) or bare(o) == bare(value) for o in found):
        return value
    short = re.fullmatch(r"[A-Z]{2,4}[-. ]?0*(\d+\w*)", own or "")
    return own if short and short[1].upper() == value.upper() else None  # "22" for the printed "COR 022"


def _is_of_an_order(code: str, start: int, end: int, text: str, spot: Spot) -> bool:
    """True when the number itself, its noun, or the title over a bare "No." say that it is a change order."""
    noun = _noun(spot.named(start, text))
    if not spot.names_in_front(start, text) and _COUNTS_THINGS.match(spot.beside(end, text)):
        return False
    if _AN_ORDER.search(noun) or names_an_order(fold(code).text) and not _A_CONTRACT.search(noun):
        return True
    if noun.endswith("work order"):
        return any(_WORK_ORDER.fullmatch(fold(row.text).text) for row in spot.paper.context.rows[:8])
    return bool(_SHORT_FOR_IT.search(noun)) and is_titled(_ORDER_WORD, spot)


def _is_another_one(code: str, start: int, end: int, text: str, spot: Spot) -> bool:
    """True for "Previous change orders: 4", for "this replaces change order 4", and for a mention of 4 in a form that says at the top that it is 5."""
    noun = _noun(spot.named(start, text))
    front = _AN_ORDER.sub("", _GENERIC.sub("", spot.front(start, text)))
    if _A_COUNT.search(noun) or _ANOTHER_ONE.search(front) or _ANOTHER_ONE.search(_AN_ORDER.sub("", noun)):
        return True
    shown = {number for number in spot.paper.orders_by_page.values() if number}
    return bool(shown) and order_key(tidy_order_number(code) or code) not in shown and bool(_TOLD_OF.match(spot.rear(end, text)))


def _codes(text: str) -> list[tuple[str, int, int, str]]:
    """Every run of up to four words that could be a number, with its place and the word before: "CO-3", "PCO 014", "4 Rev 1"."""
    words = [(m[0].strip(".,;()\"'*"), m.start(), m.end()) for m in re.finditer(r"[^\s|:#]+", text)]
    words = [w for w in words if w[0]]
    return [(" ".join(w[0] for w in words[i: i + n]), words[i][1], words[i + n - 1][2], words[i - 1][0] if i else "") for n in range(1, 5) for i in range(len(words) - n + 1)][:400]
