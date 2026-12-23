"""Whether quoted words prove how many days a change adds to the contract."""

from __future__ import annotations

import re

from ..parse import NUMBER_WORDS, find_days, find_money, words_to_number
from ..quotes import Spot
from ..readers import days
from ..wording import any_of, fold, ticked
from .setting import is_about_several, lies_aside, speaks_of_another, was_settled, without_numbers

_TIME = r"(?:contract times?|times?|schedule|completion|finish|duration|programme|program|handover|turnover|extension|contract period|calendar days|working days|days|weeks)"
_ABOUT_TIME = re.compile(r"\b(?:times?|schedule|completion|finish(?:es|ed)?|duration|programme|program|handover|turnover|extension|extend\w*|contract period|calendar|days? (?:added|change|requested|granted|allowed)|(?:added|additional|extra|contract|working) days?|(?:number|no|#) of days|eot|behind)\b|^\W*(?:of )?(?:days|weeks)\b(?! of\b)", re.M)

# Right beside the count these words leave no doubt that the contract time moves.
_MOVED_BY = any_of(
    rf"\b(?:{_TIME}|(?:end|finish|completion) date) (?:\w+ ){{0,4}}?(?:increased|decreased|extended|changed|reduced|adjusted|shortened|lengthened|moved|moves|goes|slips)(?: \w+){{0,4}}\W*$", r"\bextension of(?: \w+){0,2}$",
    r"\b(?:adds?|adding|another|additional|extra|plus|minus)\W*(?:of )?$", rf"\bextend\w* .{{0,40}}\bby\W*(?:\w+ )?$", r"\b(?:los(?:e|es|ing)|costs? us|puts? us|(?:puts?|sets?|push(?:es)?|knocks?)(?: (?:us|it|things|everything|(?:the|our) \w+))? back(?: by)?)\W*$",
    r"\b(?:holds?|holding) (?:us|it|things|everything|(?:the|our) \w+) up(?: by| for)?$|\b(?:we|it|(?:the|our) (?:job|work|project|schedule)) (?:was|were|is|are|been|got) held up(?: by| for)?$")
_BESIDE_A_PRICE = re.compile(r"[$\u20ac\u00a3]\s?[\d,]+(?:\.\d\d)?\W*(?:and|plus|with)?\W*$")  # "$1,250.00 and 3 days"
_DENIED = re.compile(r"\bin\W*$|(?:\b(?:not|never|without)\b|n't\b)(?: \w+){0,3}\W*$|\bif (?!(?:this|it|the change|you (?:agree|approve|accept|want)|approved|accepted)\b)")
_NOT_CLAIMED = re.compile(r"^.{0,90}(?:\b(?:not|never)\b|n't\b)(?: \w+){0,2} (?:claim|ask|request|count|charg|need|want)\w*\b")  # "Two days were lost to rain and we are not claiming them."
_A_MILESTONE = re.compile(r"\W*(?:substantial completion|(?:ready for )?final (?:payment|completion)|completion|milestones?)\W*")
_RUNS_LATE = re.compile(r"\b(?:is|are|was|were|running|runs?|now) (?:\w+ ){0,2}?(?:days?|weeks?) (?:behind|late)\b(?!.*\b(?:because|due to|change|extra)\b)")  # "The crew is two days behind." tells about the job
_ARE_ADDED = re.compile(r"^\W*(?:(?:calendar |working |business )?(?:days?|weeks?)\W*)?(?:(?:is|are|was|were|will be|shall be|have been|has been|hereby) )*(?:granted|added|allowed|approved|extra|more|longer|later|late(?! before)|behind|early|earlier|sooner|shorter)\b")
_COUNTED_FROM = re.compile(r"^\W*(?:after|before|prior to|following|from (?:receipt|today|approval|notice|the (?:date|day|start)))\b")  # "14 days after approval"
_GAINED = re.compile(r"\bsav(?:es?|ed|ings?)\b|\b(?:is|are|be|was|days|time) (?:cut|taken off|shaved)\b|^\W*(?:(?:calendar |working )?(?:days?|weeks?)\W*)?(?:early|sooner)\b")
_FOR_SOMETHING_ELSE = any_of(
    r"\b(?:good for|valid|firm|held|holds?|payments?|paid|payable|due(?! to\b)|net \d+|invoiced?|warrant\w*|guarantee\w*|deliver\w*|ships?|shipped|shipping|lead time|fabricat\w*|cur(?:e|es|ing)|crews?|men|laborers|workers|shifts?|ago|repl(?:y|ies)|"
    r"respon\w+|answers?|notices?|within|receipt|receiv\w+|per day|a day|rentals?|rent|insurance|maint\w+|liquidated|inspection|look ahead|lasts?|old|meeting|agenda|minutes|so far|to date|per week|quot\w+|takes?(?! off)|took|last)\b",
    r"\bduration of (?:the |this )?(?:work|job|task|installation|construction)\b|\b(?:work|job|task|installation|construction) duration\b|\btime to (?:do|finish|perform|install|build|make)\b|\b(?:install\w*|drying|holding|setting|set ?up|travel|repair|waiting|cooling|testing|flushing) time\b",
    r"\b(?:float|shutdown|outage|closure|(?:review|appeal|comment|waiting|grace) period)\b")
_THE_REASON = re.compile(r"\b(?:because|due to|on account of|owing to|as (?:stated|agreed|noted)|see)\b|\(")
_ANOTHER_TIME = any_of(
    r"\b(?:prior|previous\w*|earlier|other|original\w*|at (?:award|signing)|existing|current|present|new|revised|adjusted|amended|resulting|to date|so far|start|remaining|(?:days|time|weeks) (?:used|elapsed|spent|left))\b",
    r"\b(?:before|after|with|including|incorporating|through) (?:this|the|all)\b", r"^(?:before|after|was|now|new|total contract)\b")
_ASKED = re.compile(r"^\W*(?:submitted|requested|proposed|quoted|asked(?: for)?|claimed)(?: (?:days|time))?\W*$")
_ASKED_AND_GRANTED = re.compile(r"\b(?:submitted|requested|proposed|quoted|asked(?: for)?|claimed)\W+(?:approved|agreed|accepted|allowed|granted)\b")
_CONTRACT_RUNS = re.compile(r"\b(?:contract (?:time|duration|period)|duration|time (?:of|for) (?:completion|performance)|agreement|contract)\b(?: \w+)?(?: (?:is|was|runs?|are|will be|stays|remains|allows?|gives?|at|for|now|current(?:ly)?))+\W*$")

_BARE = re.compile(r"(?<![\w.,/$])(?:(?<=[^\w\s])|(?<![\w)] ))?(?P<sign>[-+\u2212(]?) ?(?P<count>\d{1,3})(?:\.0+)?(?![\w/%]|[.,-]\d| ?(?:months?|hours?|hrs?|years?|minutes?|percent)\b)")
_ONE = re.compile(r"\b(?:an?|one more|another) (?:\w+ )?(day|week)\b", re.I)
_LABEL_BELOW = re.compile(r"\n[ \t]*(?=[A-Z][^\n]*(?::|\s{3,}|\|)[^\n]*\d)")  # "Days requested:   6" over "Days approved:   4", where the 6 is no count of "Days approved"
_WORD_BEHIND = re.compile(r"[^\S\n]*(?:\n(?![^\n]{0,60}(?::|\s{3,}|\||\d[ \t]*$)))?[^\S\n]*(?:[a-z]+[^\S\n]+)?(?:days?|weeks?|wks?)\b", re.I | re.M)  # on the next line only when that is no label, such as "Days approved:"


def proves_days(value: int, spot: Spot) -> bool:
    """True when the quoted words say that the contract time changes by this many days."""
    if lies_aside(spot):
        return False
    whole = spot.with_more(_WORD_BEHIND)  # a quote may stop in front of the word "days"
    for text in whole.texts():
        for printed, start, end in _counts(text, whole):
            if abs(printed) == abs(value) and not speaks_of_another(whole, start, text) and _moves_the_contract(value, printed, text, start, end, whole):
                return True
    return value == 0 and not speaks_of_another(spot) and _says_unchanged(spot)


def holds_days(value: int, spot: Spot) -> bool:
    """True when the count is in the quoted words and they do not give it to something else: "The job will need 6 rnore days."."""
    if lies_aside(spot) or speaks_of_another(spot):
        return False
    if not value:
        about = f"{spot.named()}\n{spot.heading()}\n{spot.sentence()}"
        return bool(_NOTHING.search(fold(without_numbers(spot.words)).text)) and not _OPEN.search(about) and bool(_ABOUT_TIME.search(about) or not _ABOUT_MONEY.search(about))
    whole = spot.with_more(_WORD_BEHIND)
    counts = [(text, *count) for text in whole.texts() for count in _counts(text, whole)]
    if not counts:  # the word "days" itself can be misread, or the one in front of it
        return any(int(m[1]) == abs(value) for text in whole.texts() for m in _DAYS_NEAR.finditer(text))
    return any(abs(printed) == abs(value) and not _is_another_time(value, printed, text, start, end, whole) for text, printed, start, end in counts)


def _is_another_time(value: int, printed: int, text: str, start: int, end: int, spot: Spot) -> bool:
    """True for the length of the contract, a time to pay or to answer, days that nobody grants, and a count with the other sign."""
    label, front, rear = spot.named(start, text) or spot.label(start, text), spot.front(start, text), spot.rear(end, text)
    near = f"{label[-70:]} {fold(text[start:end]).text} {rear[:45]}"
    way = -1 if printed < 0 else days.direction(near)
    settled = was_settled(label, r"(?:calendar |working )?(?:days|time|extension)", r"\d+(?= (?:\w+ )?days?\b)", value, spot)
    return bool(
        way * value < 0 or settled or is_about_several(label) or _is_in_another_column(start, text, spot) or _is_an_item(text, start, spot) or _DENIED.search(front) or _NOT_CLAIMED.search(rear) or _COUNTED_FROM.match(rear) or _RUNS_LATE.search(f"{front} {near}")
        or _FOR_SOMETHING_ELSE.search(f"{front[-60:]} {label[-70:]} {fold(text[start:end]).text} {_THE_REASON.split(rear[:45])[0]}") or any(pattern.search(label) for pattern in (_ANOTHER_TIME, _CONTRACT_RUNS)) or not way and abs(value) >= days.LONG_FOR_A_CHANGE)


def _is_in_another_column(start: int, text: str, spot: Spot) -> bool:
    """True for the 9 in "Days   9   6" under "Asked for   Granted", and for the 50 in "Contract days   50   4   54" under "Original   This change   Revised"."""
    if spot.row is None or len(spot.paper.context.rows[spot.row].cells) < 3:
        return False
    over = spot.heading(start, text)
    return bool(_ASKED.search(over) and _ASKED_AND_GRANTED.search(spot.paper.said) or len(over.split()) < 5 and _ANOTHER_TIME.search(over))


def _counts(text: str, spot: Spot) -> list[tuple[int, int, int]]:
    """Every count of days in the words with its place. A bare number is one when the words around it are about time."""
    found = [(f.value, f.start, f.end) for f in find_days(_LABEL_BELOW.sub(lambda m: ";" * len(m[0]), text)) if not re.search(r"\d[.,]\d\d", text[f.start:f.end])]
    if not found:
        for m in [*_BARE.finditer(text), *NUMBER_WORDS.finditer(text)]:
            called = f"{spot.named(m.start(), text)}\n{spot.heading(m.start(), text)}"
            if _ABOUT_TIME.search(f"{called}\n{spot.around()}") or re.search(r"\b(?:days?|weeks?)\b", called):
                count = words_to_number(m[0]) if m.re is NUMBER_WORDS else int(m["count"])
                between = re.search(r"\badded\s*-\s+\d{1,3}$", text[: m.end()], re.I)  # "Days added - 4"
                back = m.re is _BARE and m["sign"] in ("-", "\u2212", "(") and not between
                found.append((count * (-1 if back else 1) * (7 if re.search(r"\bweeks?\b", called) and not re.search(r"\bdays?\b", called) else 1), m.start("count") if between else m.start(), m.end()))
    return found + [(7 if m[1].lower() == "week" else 1, m.start(), m.end()) for m in _ONE.finditer(text)]


def _moves_the_contract(value: int, printed: int, text: str, start: int, end: int, spot: Spot) -> bool:
    """True when the words beside a count say that so many days are added or given back, with the sign of the value."""
    label, front, rear = spot.label(start, text), spot.front(start, text), spot.rear(end, text)
    label = spot.named(start, text) or label
    if _A_MILESTONE.fullmatch(label):
        label = f"{spot.heading_of_the_label(start, text)} {label}"  # "Increase from previous change orders:" over "Substantial completion:   0 days"
    counted = fold(text[start:end]).text
    near = f"{label[-70:]} {counted} {rear[:45]}"
    if value and (_is_in_another_column(start, text, spot) or _DENIED.search(front) or _NOT_CLAIMED.search(rear) or _is_an_item(text, start, spot) or _RUNS_LATE.search(f"{front} {counted} {rear}")):
        return False
    way = -1 if printed < 0 or re.search(r"\bminus\W*$", front) or _GAINED.search(label) or _GAINED.search(rear) else days.direction(near) or (days.direction(front[-60:]) if _MOVED_BY.search(front) else 0)
    plain = bool("+" in text[max(0, start - 1): start + 2] or _BESIDE_A_PRICE.search(text[:start]) or _MOVED_BY.search(front) or _ARE_ADDED.match(rear) or re.search(r"\b(?:extra|additional|more|fewer|less)\b", counted))
    if not plain:
        changes = way or re.search(r"\b(?:chang\w*|adjust\w*|impact|effect|granted|requested|allowed|approved|delay\w*|(?:days?|time|weeks?) lost|lost\b.{0,60}\b(?:ask|request|claim|want|need)|this (?:change|order|co))\b", near)
        if is_about_several(label) or was_settled(label, r"(?:calendar |working )?(?:days|time|extension)", r"\d+(?= (?:\w+ )?days?\b)", value, spot) or _FOR_SOMETHING_ELSE.search(f"{label[-60:]} {rear[:40]}") or _ANOTHER_TIME.search(label):
            return False
        if not changes and (_CONTRACT_RUNS.search(label) or abs(value) >= days.LONG_FOR_A_CHANGE):
            return False  # "The contract time is 240 days."
        if _COUNTED_FROM.match(rear) and not (changes and _ABOUT_TIME.search(label)) or not changes and (not _ABOUT_TIME.search(f"{label}\n{spot.heading(start, text)}\n{spot.around()}")):
            return False
    if not value:
        return True
    if text[start:end].lstrip(" (")[:1] in ("-", "\u2212") or re.match(r"\W*\(\d+(?:\.0+)?\s*$", text[max(0, start - 1): end]):
        return value < 0
    return way * value > 0 if way else value > 0


def _is_an_item(text: str, start: int, spot: Spot) -> bool:
    """True for "Crane, 1 extra day   1,490.00", which is a line of the price."""
    in_front = re.split(r"\s{3,}|\n", text[:start])[-1]
    if not re.search(r"[A-Za-z]{3}", in_front) or _ABOUT_TIME.search(fold(in_front).text) or re.search(r"(?i)\b(?:add|adds|extend|increase|decrease|deduct|change|co|cor|pco|this|net|total)\b", in_front):
        return False
    beside = spot.paper.context.rows[spot.row].cells if spot.row is not None else []
    return len(beside) > 1 and any(find_money(cell.text, need_symbol=not re.search(r"[.,]\d\d\W*$", cell.text)) for cell in beside[1:])


# No change ----------------------------------------------------------------------

_SAME = any_of(
    rf"\b(?:no|zero|nil|without(?: any)?|not any)\W(?:\w+\W){{0,2}}?(?:changes?(?! (?:orders?|requests?|no)\b)|increase|decrease|adjustment|effect|impact|extension|delay)\b(?:(?: is| was| will be)? (?:to|in|on|of) (?:the )?(?:\w+ ){{0,3}}{_TIME}\b)?",
    rf"\bno (?!rain |weather |work )(?:\w+ )?(?:time|days|weeks|extension|delay)\b(?! (?:yet|costs?|claims?|damages|(?:is|was|are) (?:known|given|stated?|shown))\b)",
    rf"\b{_TIME}\b[^.;?]{{0,40}}?(?:\bnot|\bnever|n't) (?:be )?(?:\w+ )?(?:chang|adjust|increas|decreas|affect|alter|extend|impact|mov|delay)",
    r"(?:\bnot|\bnever|n't) (?:\w+ )?(?:delay|extend|affect|impact|change|move) (?:the |our |your )?(?:\w+ )?(?:project|schedule|completion|time|job|finish|work|contract time)\b",
    r"(?:\bnot|n't|\bwithout)(?: \w+){0,2} (?:any|more|extra|added|additional) (?:\w+ )?(?:days?|time|weeks)\b", r"(?:\bnot|n't) add (?:time|days|weeks)\b", r"\bwithin the (?:\w+ )?(?:schedule|contract time)\b", r"\bsame (?:completion|end|finish) date\b|\bfits? (?:\w+ )?in(?:to)? (?:the|our|your) (?:\w+ )?schedule\b",
    rf"\b{_TIME}\b[^.;]{{0,40}}\?\W*(?:no|none)\b", rf"\b{_TIME}\b(?: \w+){{0,3}}? (?:remains?|stays?|(?:is |will be )?unchanged|the same|still)\b", rf"\b{_TIME}\b[^.;?\d]{{0,40}}[:=\s](?:none|nil|no change|unchanged|zero|no|n ?/ ?a|not applicable|(?:none|not) (?:requested|needed|required))\W*$")
_NOTHING = re.compile(r"\b(?:no|none|not|nil|zero|without|never|same|unchanged|stays?|remains?|holds?|0)\b|n't\b")
_ABOUT_MONEY = re.compile(r"\b(?:price|cost|sum|amount|charge|money|dollars?)\b")
_DAYS_NEAR = re.compile(r"(?<![\w.,$/-])(\d{1,3})(?![.,/-]?\d) (?:[^\W\d]+ )?(?:days|day)\b(?! of\b)", re.I)  # "6 rnore days", as a scanner reads it
_LEAVES_IT = re.compile(r"\b(?:not|never|doesn't|won't|don't) (?:change|affect|move|touch) (?:it|that|this)\b")
_OPEN = re.compile(r"\b(?:tb[da]|to be (?:determined|advised|agreed|confirmed|worked out)|(?:to|will|shall) follows?|not (?:yet )?known|open|later|separately|pending)\b")


def _says_unchanged(spot: Spot) -> bool:
    """True when the sentence, or a label and its answer, say that the contract time stays as it is."""
    said = f"{spot.named()} {spot.sentence()}"
    if _OPEN.search(said):
        return False
    if _LEAVES_IT.search(said) and _ABOUT_TIME.search(spot.sentence_before()):
        return True  # "Turnover is still in May. This does not change it."
    offered = fold(spot.words).text if spot.words != ticked(spot.words) else ""  # "[X] none  [ ] add ___ days"
    return bool(re.search(rf"\b(?:{_TIME}|project|job|delay\w*)\b", f"{said} {offered}") and _SAME.search(said)) or days.says_no_change(said)
