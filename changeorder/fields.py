"""The nine fields: what the published schema allows for each, and when two values are the same."""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = Path(__file__).resolve().parent.parent / "schema" / "change_order.schema.json"
FIELDS = (
    "project_name", "contract_number", "change_order_number", "date", "requested_by",
    "description", "amount", "schedule_impact_days", "approval_status",
)
STATUSES = ("approved", "pending", "rejected", "void")

# What stands behind a name and is no part of it: "City Engineer", "P.E.", "Director of Facilities", "Owner's Representative".
JOB_TITLE = re.compile(
    r"(?:the )?(?:[\w'’&./-]+ ){0,4}(?:architect|engineer|designer|owner|homeowner|contractor|subcontractor|client|customer|consultant|tenant|developer|builder|manager|director|inspector|foreman"
    r"|super(?:intendent|visor)?|principal|president|chief|chair(?:man|woman|person)?|coordinator|administrator|estimator|clerk|mayor|secretary|treasurer|trustee|commissioner|officer|official|marshal"
    r"|representative|rep|agent|partner|member|dean|head|lead|librarian|p\.?e|pm|ra|aia|c[efo]o|vp)\.?(?: (?:of|for|at) .*)?", re.I)
_SURNAME = re.compile(r"(?:(?:de|la|van|von|der|den|del|di|da) ){0,2}\S+", re.I)
_BELONGS_TO_A_NAME = re.compile(r"(?:inc|llc|ltd|co|corp|company|pllc|llp|lp|pc|pty|jr|sr|ii+)\b.*", re.I)
_DIRECTIONS = {"n": "north", "s": "south", "e": "east", "w": "west"} | {w: w for w in ("north", "south", "east", "west", "upper", "lower")}
_ROMAN = {"i", "ii", "iii", "iv", "v", "vi", "vii", "viii"}
SAME_WORDS = 0.7   # how much two descriptions need in common
_FILLER = {
    "the", "a", "an", "and", "of", "to", "in", "on", "at", "for", "is", "was", "it", "by", "with", "from", "as",
    "that", "this", "be", "are", "we",
}


def tidy(value: object) -> object:
    """Whole sums without a trailing .0, and text on one line."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else value


def allowed(name: str, value: object) -> bool:
    """True when the published schema accepts this value for the field."""
    return _rule(name).is_valid(value)


@lru_cache(maxsize=None)
def _rule(name: str) -> Draft202012Validator:
    field = json.loads(SCHEMA.read_text(encoding="utf-8"))["properties"][name]
    return Draft202012Validator(field["properties"]["value"], format_checker=Draft202012Validator.FORMAT_CHECKER)


def same(name: str, a: object, b: object) -> bool:
    """Whether two values say the same thing.

    Numbers, dates and the status have to be equal. Names may differ in a letter or
    two, in punctuation, in a job title behind the name and in the order of "Whitlock,
    Dana", but not in a number or a direction: Phase 2 is not Phase 3. Descriptions have
    to share most of their words.
    """
    if a is None or b is None:
        return a is None and b is None
    if name in ("amount", "schedule_impact_days"):
        return abs(float(a) - float(b)) < 0.005
    if name in ("date", "approval_status"):
        return a == b
    if name == "change_order_number":
        a, b = (re.sub(r"REV(?:ISION)?", "R", _letters(v)).lstrip("0") for v in (a, b))
        return a == b  # "4 Rev 1" and "4R1"
    if name == "contract_number":
        return _letters(a) == _letters(b)
    if name == "description":
        return _shared_words(a, b) >= SAME_WORDS
    if name == "requested_by":
        a, b = _without_title(str(a)), _without_title(str(b))
        apart = [_which_one(re.sub(r"\b[A-Za-z]\b", "", v)) for v in (a, b)]  # the N in "J. N. Boone" is not a direction
    else:
        apart = [_which_one(a), _which_one(b)]
    return apart[0] == apart[1] and _same_letters(a, b) >= 0.85


def _without_title(name: str) -> str:
    """ "Dana Whitlock" for "Dana Whitlock, City Engineer" and for "Whitlock, Dana". What else follows a comma stays."""
    first, *others = (part.strip() for part in re.split(r"[,()]", name))
    others = [part for part in others if part and not JOB_TITLE.fullmatch(part)]
    turned = len(others) == 1 and _SURNAME.fullmatch(first) and re.fullmatch(r"[^\W\d]+\.?(?: \w\.?)?", others[0]) and not _BELONGS_TO_A_NAME.fullmatch(others[0])
    return f"{others[0]} {first}" if turned else " ".join([first, *others])


def _which_one(name: str) -> list[str]:
    """The parts of a name that tell two similar ones apart: numbers and directions."""
    words = (_DIRECTIONS.get(w, w) for w in re.findall(r"[a-z0-9]+", re.sub(r"['’]s?\b", "", str(name).lower())))
    return sorted(w.lstrip("0") for w in words if re.fullmatch(r"\d+[a-z]?", w) or w in _DIRECTIONS.values() or w in _ROMAN)


def _letters(text: object) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(text).upper())


def _same_letters(a: str, b: str) -> float:
    return SequenceMatcher(None, _letters(a), _letters(b), autojunk=False).ratio()


def _shared_words(a: str, b: str) -> float:
    """How much two descriptions have in common, from 0 to 1.

    This is the F1 score of the words that carry meaning, so text that is left out
    and text that does not belong there both cost something. A scan with a slip in
    every other word is compared letter by letter.
    """
    first, second = (set(re.findall(r"[a-z0-9]+", t.lower())) - _FILLER for t in (a, b))
    words = 2 * len(first & second) / (len(first) + len(second)) if first and second else 0.0
    return max(words, _same_letters(a, b))
