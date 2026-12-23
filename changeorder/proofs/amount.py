"""Whether quoted words prove the price of a change."""

from __future__ import annotations

import re

from ..parse import MONEY, NUMBER_WORDS, find_dates, find_money, find_spelled_sums, part_words, words_to_number
from ..quotes import PRICE_OF_IT, Spot
from ..readers import amount
from ..wording import any_of, fold, options, ticked
from .setting import is_about_several, is_another_option, lies_aside, speaks_of_another, was_settled, without_numbers

_SUM = r"(?:sum|price|amount|value|total|cost)"
_AGREEMENT = r"(?:contract|subcontract|agreement|commitment|purchase order|po)"
_ORDER = r"(?:change(?: orders?)?|changes|orders?|modifications?|requests?|amendments?|variations?|revisions?|extras?|credits?|cos?|cors?|pcos?|scos?)"

# "Change to the original contract sum" is what this change does and not what the contract is worth.
_TO_THE_CONTRACT = re.compile(
    rf"\b(?:add\w*|adjust\w*|changes?|increas\w*|decreas\w*|deduct\w*|credit\w*|reduc\w+|extra|effect|impact|difference)(?: amount)? (?:to|from|in|of|on) (?:the |your |our |this )?"
    rf"(?:(?:original|existing|current|present) )?{_AGREEMENT}(?: {_SUM})?\b(?! {_SUM}\b|,? (?:which|that|and it|it)\b)")
_THE_CONTRACT_OF = re.compile(rf"^(?!.*\b(?:this|changes?|orders?|adds?|extra|credit)\b).*\b{_AGREEMENT}\b[^.;]{{0,40}}\d,? (?:for|(?:the |its )?{_SUM} (?:is|was|of))$")  # "Our contract of March 3, 2025 for"
_THE_CONTRACT = re.compile(rf"\b{_AGREEMENT}(?: {_SUM})?(?:,? (?:is|was|of|at|now|stands|stood|stays|remains|current(?:ly)?|today|to|be|will|would|becomes|goes|comes|for|which|that|it|and))*\W*$")
_ANOTHER_SUM = any_of(
    rf"\b{_AGREEMENT}\b", rf"\b(?:before|prior to|after|with|including|incorporating|through) (?:this|the|all) (?:\w+ )?{_ORDER}\b", r"\b(?:to date|so far)\b",
    rf"\b(?:original(?:ly)?|previous(?:ly)?|prior|earlier|other|old|current|present|existing|new|revised|adjusted|amended|updated?|resulting|initial) (?:\w+ )?(?:{_SUM}|{_ORDER})\b(?! (?:for|of) (?:this|the)\b)")

_PART = r"(?:labou?r|materials?|equipment|overhead|profit|bond|tax(?:es)?|hst|gst|pst|vat|sub ?total|mark ?up|fee|rental|freight|delivery|shipping|direct cost)"
_A_PART = re.compile(rf"\b{_PART}(?: (?:costs?|price|total|only|alone))?(?: (?:is|are|was|comes? to|at|of|for))?(?:\W*\d[\d.]* ?%)?\W*$")
_WITH_ITS_PARTS = re.compile(rf"\b(?:total|price|cost|all|complete)\b(?! {_PART}).*\b{_PART}\b|\b(?:labou?r|materials?)\b.*(?:\band\b|&|\+|,|/).*\b(?:labou?r|materials?|equipment)\b")

_AND_WHAT_IS_IN_IT = re.compile(r"\W*\b(?:incl(?:ud(?:es|ing))?|excl(?:ud(?:es|ing))?|before|without)\b.*$")
_NOT_THE_PRICE = any_of(
    r"retain|retention|holdback|liquidated|penalt|insur|contingency|\b(?:fines?(?! with\b)|polic(?:y|ies)|deposits?|(?<!return of )allowances?(?! (?:is |was |to be )?returned)|budget\w*(?! (?:increase|decrease|change|adjustment|impact))|invoiced?|bills?(?! you)|paid|payments?|pay (?:app\w*|request)|balance|loan|funds?|funding|grant|"
    r"permits?|premium|rates?|suppliers?|vendors?)\b|\bwarrant|\bunit (?:price|cost)\b|\b(?:engineer|architect|owner)\S* estimated?\b|\blast (?:year|month|time)\b|\b(?:would|could|might|should) have\b|\b(?:to date|so far)\b|"
    r"\b(?:replac\w+|supersed\w+|instead of|not)(?: (?:the|our|my|that|an?|of|earlier|old))*\W*$|^no \d+$|\bpreviously (?:approved|authorized)\b|\b(?:over|above|under|more than|less than|exceed\w*|at least|between)\W*$|\bbidders?\b|\bopinion of\b|\bprobable cost\b|\brunning total\b|\bcumulative\b|"
    r"\b(?:other|another) (?:contractor|bidder|company|firm)\b|\b(?:first|old|early|earlier|initial|factory|list) (?:price|quote|offer|no|figure|proposal|request)\b|\bfirst said\b|\b(?:sub|subcontractor|installer|fabricator)'?s? (?:quote|price|bid|no|figure|estimate)\b",
    r"^(?:the |our )?(?:first|old|previous|last|other) \w+ (?:was|were|cost)$|\bbids received\b|\bprice per (?!(?:the|this|attached|your|our)\b)\w+$|\b(?:bond|appraised) (?:amount|value)\b|\bback ?change\b|\bbought\b|\b(?:rejected|refused|declined|withdrawn) (?:price|quote|offer|proposal|request)\b",
    r"\bquot(?:e|es|ation)\b.{0,12}\d|\bquot(?:e|ation)s? (?:of|from|by)\b|\bbids?(?: (?:price|amount|sum))?(?: (?:is|was|were|of|for))?\W*$|\balternates?\b|\b(?:cost|profit) (?:code|cent(?:er|re)|type)\b",
    r"^(?:to|or|and|thru|through)$|\bfrom$|\b(?:brings?|rais(?:es?|ed)|increas(?:es?|ed)|reduc(?:es?|ed)|lower(?:s|ed)?|chang(?:es?|ed)|goes)\b.* to$")
_SO_FAR = re.compile(r"\b(?:changes|change orders|cos|extras)\b.{0,60}\b(?:to date|so far)\b|\b(?:earlier|previous|prior) (?:changes|change orders|cos)\b[^.]{0,40}:")
_FIRST_ASKED = re.compile(r"\b(?:first|old|earlier|initial) (?:price|quote|offer|proposal|request|no|figure)\b(?!.*\b(?:now|new|revised|down|up)\b)")  # "number" is folded to "no"
_CAPPED = re.compile(r"\b(?:not (?:to )?exceed\w*|no more than|up to|at most|maximum of|do not go over|capp?(?:ed)? (?:of|at))\W*(?:\w+ ){0,3}\W*$")
_UNIT = (
    r"(?:units?|each|ea|(?:man )?(?:hours?|hrs?)|days?|weeks?|months?|years?|sf|lf|cf|cy|sy|(?:sq|square|lin|linear|cu|cubic)\b\.? ?\w+|yards?|yds?|foot|feet|ft|inch|tons?|tonnes?|gallons?|gal|pounds?|lbs?|bags?|loads?|"
    r"trips?|visits?|sheets?|rolls?|pieces?|pcs?|m[23]?|met(?:er|re)s?|miles?|fixtures?|doors?|windows?|outlets?|heads?|persons?|workers?)")
_ADDED_COST = re.compile(r"\b(?:added|additional|extra) (?:cost|price|charge|change|amount|fee)(?: of| is)?\W*$")
_NOT_THE_PRICE_BEHIND = any_of(
    rf"^[)\s]*(?:(?:per|an?|each|every|/|@) ?)+{_UNIT}\b", r"^\W*(?:each|ea)\b", rf"^\W*(?:for|of) (?:the )?(?:\w+ )?(?:{_PART}|\w+) (?:only|alone)\b",
    r"^\W*(?:but|which|and|\() ?.{0,40}\b(?:not want|declin|reject|turned down|not (?:accepted|approved|chosen|used|taken))", r"^\W*(?:is|was|seems|looks|sounds) (?:\w+ )?(?:more than|high|higher|steep|a lot|too)\b", r"^\W*(?:but (?:that|it|this) )?(?:was|were) (?:turned down|rejected|too (?:low|high)|not)\b")
_AN_ALTERNATIVE = re.compile(r"\bif (?!(?:this|it|the change|you (?:agree|approve|accept|want us to)|that (?:works|is (?:ok|fine|acceptable))|approved|accepted)\b)")


_MONEY_WORD = rf"(?:{_SUM}|changes?|add(?:ition)?|deduct\w*|credit\w*|extra|owes?|dollars|bucks|all in|lump|net|increase|decrease|savings?|quote|gets?|pay|for|(?:it|that|this)(?:'?s| is))"
_OF_IT = r"(?: (?:of|for|by) (?:(?:this|the) )?(?:change(?: orders?| request)?|order|work|co|cor|pco)(?: no)?(?: \w{1,5})?)?"
_MONEY_IN_FRONT = re.compile(rf"\b{_MONEY_WORD}{_OF_IT}(?: (?:is|was|of|to|by|be|will be|comes to|about|only|an? \w+|\w+ly))?\W*$")
_MONEY_BEHIND = re.compile(r"^\W*(?:dollars|bucks|all in|on top|in all|total|even|flat|net|lump|back|extra|more|less|credit|cr|ls|usd|cad|eur|gbp|euros?|pounds)\b")
_IS_THE_PRICE = re.compile(r"\b(?:price|cost|charge|total) (?:is|was|will be|comes to)\W*$")  # "The price is 1,250 installed."
_NO_SUM_BEHIND = re.compile(r"^ ?(?!(?:dollars|bucks|all|in|total|even|flat|net|lump|back|extra|more|less|credit|cr|ls|usd|cad|eur|gbp|euros?|for|plus|and|or|to|with|as|per|if|is|was|on|at|by|please|which|but|will|added|thanks?|this|it|we|you)\b)[a-z]{2,}")
_NO_SUM = re.compile(r"\b(?:no|nos|id|code|ref|page|item|items|phone|fax|account|acct|zip|suite|room|bay|floor|level|phase|sheet|detail|building|unit|lot|time|days?|weeks?|date|calendar|schedule|rfi|line|qty|quantity|terms|hours|hrs)(?: (?:is|was|are))?\W*$|^(?:change order|co|pco|cor)$")

_SUM_BEHIND = re.compile(rf"[\s:.=]*{MONEY.pattern}", re.X)


def proves_amount(value: float, spot: Spot) -> bool:
    """True when the quoted words give this sum as the price of the change, with the same sign."""
    if lies_aside(spot):
        return False
    for place in dict.fromkeys([spot, spot.with_more(_SUM_BEHIND)]):  # the quote can be only the label
        for text in map(part_words, place.texts()):
            for printed, start, end in _sums(text):
                if abs(printed) == abs(value) and not speaks_of_another(place, start, text) and not _adds_up(abs(value), place) and _is_money(text, start, end, place) and _is_the_price(abs(printed), text, start, end, place) and _fits(value, printed, text, start, end, place):
                    return True
    return value == 0 and not speaks_of_another(spot) and _says_free(spot)


def holds_amount(value: float, spot: Spot) -> bool:
    """True when the sum is in the quoted words, and neither they nor the lines around them give it to something else: "NET ADD = 3,942.40"."""
    if lies_aside(spot) or spot.paper.price_is_open:
        return False
    if not value:
        return not speaks_of_another(spot) and bool(_NOTHING.search(fold(without_numbers(spot.words)).text)) and not _OPEN.search(spot.sentence()) and not _is_about_time(spot)
    for text in map(part_words, spot.texts()):
        for printed, start, end in _sums(text):
            if abs(printed) == abs(value) and not speaks_of_another(spot, start, text) and not _is_another_sum(abs(printed), text, start, end, spot):
                way = _way(printed, text, start, end, spot)
                if way is not None and (way * value > 0 or not way and (value > 0 or _A_CREDIT.search(spot.paper.said))):
                    return True
    return False


def _is_another_sum(printed: float, text: str, start: int, end: int, spot: Spot) -> bool:
    """True for a part of the price, for what the contract is worth, and for a price that another line sets aside."""
    label = spot.named(start, text)
    called = _AND_WHAT_IS_IN_IT.sub("", label) or label  # "Total including bond and insurance"
    a_part = abs(abs(spot.paper.listed.get(spot.row, printed)) - printed) >= 0.005 or _A_PART.search(called) and not _WITH_ITS_PARTS.search(label)
    whole = spot.row is not None and spot.paper.adds_up_the_contract(spot.row) and not re.search(r"\b(?:net|this|change|add|deduct|increase|decrease)\b", label)
    return bool(
        a_part or whole or _is_the_contract(label, spot) or _THE_CONTRACT_OF.search(spot.front(start, text)) or _is_in_another_column(printed, spot.headings(start, text), spot) or _is_outdone(printed, label, spot.label(start, text), spot)
        or called != label and _is_the_contract(called, spot) or _NOT_THE_PRICE.search(called[-60:]) or _NOT_THE_PRICE_BEHIND.search(spot.rear(end, text)) or _AN_ALTERNATIVE.search(spot.front(start, text)))


def _sums(text: str) -> list[tuple[float, int, int]]:
    """Every sum in the words with its place, in figures or written out."""
    found = [(f.value, f.start, f.end) for f in [*find_money(text, need_symbol=False), *find_spelled_sums(text)]]
    return found + [(float(words_to_number(m[0]) or -1), m.start(), m.end()) for m in NUMBER_WORDS.finditer(text)]


_CONTRACT_WORDS = re.compile(r"\b(?:(?:sub)?contract|agreement|was|now|before|after|original|today|from|to date|current|revised|present|prior|previous|new (?:price|total|sum|amount))\b")  # "Add $1,250, the contract was 30,000 and is now 31,250"


def _adds_up(value: float, spot: Spot) -> bool:
    """True for a part of a sum in the same paragraph: "$900 for the pipe and $350 for the crew, $1,250 in all"."""
    if spot.row is not None and len(spot.paper.context.rows[spot.row].cells) > 1:
        return False  # a row of figures, where the headings decide
    text = f"{spot.before}{spot.words}{spot.behind}"
    found = sorted(set(_sums(text)), key=lambda found: found[1])[:40]
    printed = [abs(sum_) for sum_, _, _ in found]
    for i in range(len(printed) - 1):
        for k in range(i + 2, min(len(printed), i + 12) + 1):
            if value in printed[i:k] and round(sum(printed[i:k]), 2) in printed[:i] + printed[k:]:
                return all(re.match(r"\W*for\b", text[end:]) for _, _, end in found[i:k]) or not _CONTRACT_WORDS.search(fold(text).text)
    return False


def _is_money(text: str, start: int, end: int, spot: Spot) -> bool:
    """True for "$1,250" and "1250.00". A plain "1250" needs words beside it that speak of money, because it could be a number, a year or a count."""
    printed = text[start:end]
    if re.search(r"[$\u20ac\u00a3]|(?i:usd|cad|eur|gbp|dollars?)", printed):
        return True
    label, rear = spot.named(start, text), spot.rear(end, text)
    cells = len(spot.paper.context.rows[spot.row].cells) if spot.row is not None else 0
    if any(map(_NO_SUM.search, (label, spot.row_label(), spot.heading(start, text) if cells > 2 else ""))) or re.search(r"\bnet\W*$", label) and re.fullmatch(r"\W*(?:10|15|30|45|60|90)\W*", printed):
        return False
    if re.search(r"\d,\d{3}\b", printed) and not re.search(r"[a-z]", f"{spot.label(start, text)}{rear}"):
        return True  # "+ 12,650" on a line of its own
    if re.match(r"[-/]\d|[.)] ", text[end:]) or text[:start].endswith("-"):
        return False  # "3. Reason for the change" and "0575-0042"
    if re.search(r"[.,]\d\d\b(?![.,]\d)", printed) and (cells > 1 or re.search(r"\d{4}|\d[,. ']\d{3}", printed) or _MONEY_IN_FRONT.search(label) or _MONEY_BEHIND.match(rear)) or NUMBER_WORDS.fullmatch(printed.strip()) and re.match(r"\W*(?:and \d+/100 )?dollars", rear):
        return True
    if "$" in f"{spot.before}{text}{spot.behind}":
        return False  # "$1,860 in all, the mat is 640"
    if re.search(r"\d[/.-]$|[#\u00a9]\s?$", text[:start]) or any(d.start <= start < d.end for d in find_dates(text)):
        return False
    if re.fullmatch(r"\W*this (?:change )?(?:order|change|request|co)\W*", label) and re.search(r"\d{4}|\d,\d{3}", printed):
        return True  # "This order   4500" between the sums before and after it
    return not re.match(rf"\W*(?:\w+ ){{0,3}}?{_UNIT}\b", rear) and (_IS_THE_PRICE.search(label) or not _NO_SUM_BEHIND.match(rear)) and bool(_MONEY_IN_FRONT.search(label) or _MONEY_BEHIND.match(rear))


def _is_the_price(printed: float, text: str, start: int, end: int, spot: Spot) -> bool:
    """False when the words beside a sum say that it is something else."""
    label, rear = spot.named(start, text), spot.rear(end, text)
    if _is_a_part(printed, label, spot) or _is_in_another_column(printed, spot.headings(start, text), spot) or _is_outdone(printed, label, spot.label(start, text), spot):
        return False
    if _is_said_otherwise(f"{spot.before}{text[:start]}", text[start:end]):
        return False
    if not re.search(r"[a-z]{2}", f"{label}{rear}") and spot.row is not None and _UNDER_ANOTHER.search(_TO_THE_CONTRACT.sub("change", spot.paper.words_over(spot.row))):
        return False
    if is_about_several(label) or _SO_FAR.search(spot.front(start, text)) and not re.search(r"\bthis\b", label) or _is_the_contract(label, spot) or _THE_CONTRACT_OF.search(spot.front(start, text)) or _NOT_THE_PRICE_BEHIND.search(rear) or _AN_ALTERNATIVE.search(spot.front(start, text)):
        return False
    return bool(_CAPPED.search(label) or _ADDED_COST.search(label)) or not (_NOT_THE_PRICE.search(label[-60:]) or _FIRST_ASKED.search(spot.front(start, text)[-90:]) or amount.role_of(label, spot.paper.number) == "other")


def _is_a_part(printed: float, label: str, spot: Spot) -> bool:
    """True for the labor, for a line above its total, and for the total of a list that begins with the contract."""
    total = spot.paper.listed.get(spot.row)
    if total is not None and abs(abs(total) - printed) >= 0.005 or spot.row is not None and spot.paper.adds_up_the_contract(spot.row) or _is_one_of_two(label, spot):
        return True
    return any(_A_PART.search(words) and not _WITH_ITS_PARTS.search(words) and not _ADDED_COST.search(words) for words in (label, spot.row_label()))


_OF_ANOTHER_KIND = re.compile(rf"^\W*(?:(?:old|new|before|after|was|now|existing|present|current)(?: {_SUM})?|{_AGREEMENT}(?: {_SUM})?)\W*$")
_NOT_AGREED = re.compile(rf"^\W*(?:submitted|requested|proposed|quoted|asked(?: for)?|claimed)(?: {_SUM})?\W*$")


def _is_in_another_column(printed: float, headings: list[str], spot: Spot) -> bool:
    """True for "Original contract   This change   New contract" over a row of sums, unless the sum stands under "This change"."""
    if any(amount.role_of(h) in ("original", "previous", "prior", "new", "other") or _NOT_THE_PRICE.search(h) or _A_PART.search(h) or _OF_ANOTHER_KIND.search(h) for h in headings):
        return True
    if any(map(_NOT_AGREED.search, headings)) and re.search(r"\b(?:submitted|requested|proposed|quoted|asked(?: for)?|claimed)\W+(?:approved|agreed|accepted|allowed|granted)\b", spot.paper.said):
        return True  # "Submitted   Approved"
    ways = {amount.direction(heading) for _, heading in spot.columns()} if headings else set()
    return {1, -1} <= ways  # "Totals   $9,400.00   $1,150.00" under "Increase   Decrease"


def _is_outdone(printed: float, label: str, beside: str, spot: Spot) -> bool:
    """True when another line gives the price of the change, or says that it is not known yet."""
    priced = spot.paper.priced
    if priced and min(abs(price - printed) for price in priced) >= 0.005 and not PRICE_OF_IT.search(beside.strip(" .:$=")):
        return True
    if spot.paper.price_is_open:
        return True
    return was_settled(label, _SUM, r"[$€£] ?\d[\d,]*(?:\.\d+)?|\d[\d,]*\.\d\d\b", printed, spot) or _is_still_open(spot) or is_another_option(label, spot)


def _is_still_open(spot: Spot) -> bool:
    """True behind "The price is to follow." or "We do not know the cost yet."."""
    before = spot.sentence_before()
    return bool(_OPEN.search(before) and re.search(rf"\b{_SUM}\b", before))


_A_NEW_PRICE = re.compile(r"^(?:the |our |my |a )?(?:new|revised|updated?|corrected|adjusted) (?:price|amount|cost|quote|figure|number|total|proposal)\b(?!.*\b(?:contract|subcontract|agreement)\b)")
_AN_OLDER_SUM = re.compile(rf"\b{_AGREEMENT} {_SUM}\b|\b(?:original|previous|prior|current|existing) {_SUM}\b")
_UNDER_ANOTHER = re.compile(rf"\b{_AGREEMENT} {_SUM}\b|\b(?:original(?:ly)?|previous(?:ly)?|prior|new|revised|adjusted) (?:\w+ )?(?:{_SUM}|{_ORDER})\b")
_ONE_SIDE = re.compile(r"\b(?:(?P<up>add|extra|plus)|(?P<down>deduct|credit|less|minus))\W{0,4}(?=[\d,]*[1-9])\d[\d,]*\.\d\d\b")


def _is_said_otherwise(front: str, printed: str) -> bool:
    """True for the figure in "Eighteen Hundred Dollars ($8,100.00)"."""
    found, front = find_money(printed, need_symbol=False), re.sub(r"(?<=[a-z])-\s+(?=[a-z])", "", front)  # "six hun-" over "dred dollars"
    return bool(found) and any(re.fullmatch(r"\W*", front[words.end:]) and abs(found[0].value) != words.value for words in find_spelled_sums(front))


def _is_one_of_two(label: str, spot: Spot) -> bool:
    """True for "Add $800.00" in a change that also says "Deduct $5,150.00"."""
    return bool(re.fullmatch(r"\W*(?:add|extra|plus|deduct|credit|less|minus)\W*", label)) and len({m.lastgroup for m in _ONE_SIDE.finditer(spot.paper.said)}) == 2


def _is_the_contract(label: str, spot: Spot) -> bool:
    """True for "contract sum before this change order", but not for "change to the contract sum"."""
    label = _TO_THE_CONTRACT.sub("change", label)
    if _A_NEW_PRICE.search(label) and not _AN_OLDER_SUM.search(spot.paper.said):
        return False  # "The revised price is $4,250.00", which is what this change costs now
    return bool(_THE_CONTRACT.search(label)) or amount.role_of(label, spot.paper.number) in ("original", "previous", "prior", "new") and bool(_ANOTHER_SUM.search(label))


# The sign -----------------------------------------------------------------------

_DOWN_BEHIND = any_of(
    r"^\W*(?:back\b|credit\b(?! card)|less\b(?! than)|off\b|lower\b|cheaper\b|reduction\b|deduct|saving|refund|in (?:your|the owner's) favou?r\b)", r"^.{0,40}\b(?:will be|shall be|is|are|be) (?:deducted|credited|refunded|returned|taken off|subtracted)\b")
_DOWN_AROUND = any_of(
    r"\b(?:we|i) owe you\b", r"\b(?:giv(?:e|es|ing)|gets?|getting) .{0,25}\bback\b", r"\bworth\b.{0,30} to (?:you|the owner|the city|the client)\b", r"\bcom(?:e|es|ing) off\b", r"\btak(?:e|es|ing) .{0,25}\boff\b",
    r"\brefund", r"\bcredit(?:ed|ing|s)? (?:you|the owner|back)\b", r"\bsav(?:e|es|ing)(?: (?:you|the owner|the city|the client)\b|\W*$)", r"\breturn(?:s|ed|ing)?\b.{0,30} to (?:you|the (?:owner|city|client|district|county|town))\b",
    r"\b(?:drops?|dropped|goes down|went down|comes down|cut|lowered) (?:by|about)\b", r"\b(?:remov|tak|subtract|deduct)\w* .{0,30}\bfrom the (?:contract|agreement|price|sum|cost|total)\b")
_A_CREDIT = re.compile(r"\b(?:credit\w*|deduct\w*|less|minus|omi(?:t\w*|ssion)|delet\w+|remov\w+|reduc\w+|decreas\w+|refund\w*|sav(?:e|es|ings?)|off|left out|out of)\b")
_LEFT_OUT = re.compile(r"\b(?:delet\w+|omit\w*|omission|eliminat\w+|le(?:ft|ave|aving) out|tak(?:e|en|ing) .{0,40}\bout of|no longer (?:needed|required|wanted|part))\b")
_PUT_IN = re.compile(r"\b(?:add\w*|install\w*|furnish\w*|provid\w+|new|replac\w+|instead|extra)\b")


_NO_DIRECTION = re.compile(r"(?:\b(?:no|not|never|without)\b|n't\b)(?: \w+){0,3}? (?:credit|deduct\w*|reduction|decrease|savings?)\b|\bcredit (?:union|card|terms|application)\b|\( ?(?:show|use|enter|indicate|put|mark|check|circle|if|write|state|insert|give|in)\b[^)]*\)")  # "(show deductions in brackets)"
_ONE_WAY = r"(?:add|deduct|credit|increase|decrease|extra)\w*"
_WHICH_WAY = re.compile(rf"\W*(?:(?:type|kind|direction|nature)\b[^:]{{0,30}}|{_ONE_WAY}\W{{1,3}}(?:or )?{_ONE_WAY}[^:]{{0,20}}):\W*(?P<way>{_ONE_WAY})\W*")  # "Add/Deduct: DEDUCT"


def _way_near(spot: Spot) -> int:
    """What the lines around a sum say about its sign: a box that is ticked, or "Type of change: deduct"."""
    for line in [fold(ticked(row.text)).text for row in spot.near(3) if options(row.text)[1]] + [fold(row.text).text for row in spot.near(3)]:
        named = _WHICH_WAY.fullmatch(line) if len(line.split()) < 7 else None
        if named or re.fullmatch(rf"\W*{_ONE_WAY}\W*", line):
            return amount.direction(named["way"] if named else line)
    return 0


def _way_by_the_contract(printed: float, spot: Spot) -> int:
    """Minus 1 for $2,500.00 between "Contract sum before   $100,000.00" and "New contract sum   $97,500.00"."""
    sums = spot.paper.contract_sums[:20]
    moves = {round(after - before, 2) for i, before in enumerate(sums) for after in sums[i + 1:]}
    return (round(printed, 2) in moves) - (round(-printed, 2) in moves)


def _way_by_boxes(spot: Spot) -> int | None:
    """What the boxes on the line of a sum, or on the line above it, say about its sign. None when both ways are offered and none is ticked."""
    rows, row = spot.paper.context.rows, spot.row
    for i in (row, row - 1) if row is not None else ():
        if i < 0 or i < row and (rows[i].page != rows[row].page or find_money(rows[i].text) or re.search(r"\b(?:time|days|weeks)\b", fold(rows[i].text).text)):
            continue
        ways = [(mark, amount.direction(fold(words).text)) for mark, words in options(rows[i].text)[1]]
        if {1, -1} <= {way for _, way in ways}:
            chosen = {way for mark, way in ways if mark and way}
            return chosen.pop() if len(chosen) == 1 else None
    return 0


def _fits(value: float, printed: float, text: str, start: int, end: int, spot: Spot) -> bool:
    """True when the sign of a value is the one that the page gives to the printed sum."""
    way = _way(printed, text, start, end, spot) if value else 0
    return not value or way is not None and (way * value > 0 if way else value > 0)


def _way(printed: float, text: str, start: int, end: int, spot: Spot) -> int | None:
    """Plus or minus 1 for the sign that the page gives to a sum, 0 when it does not say, and None when both ways are offered and none is chosen."""
    if printed < 0 or text[start:end].lstrip().startswith("+"):
        return 1 if printed > 0 else -1
    label, rear = spot.named(start, text), spot.rear(end, text)
    sentence = f"{spot.front(start, text)} {rear}"
    quoted = fold(text).text if len(_sums(text)) == 1 else ""  # "Direction: deduct   Value: 4,250.00"
    label, quoted = (_NO_DIRECTION.sub(" ", words) for words in (label, quoted))
    boxes = _way_by_boxes(spot)
    if boxes is None:
        return None
    way = boxes or -1 if boxes or _DOWN_BEHIND.search(rear) or _DOWN_AROUND.search(sentence) else amount.direction(label) or amount.direction(quoted) or _way_near(spot) or amount.calls_the_change(spot.paper.context)
    if not way and any(_LEFT_OUT.search(words) and not _PUT_IN.search(words) for words in (sentence, spot.sentence_before())):
        way = -1  # "The gate valve is left out of the job. The price is $4,250.00."
    return way or _way_by_the_contract(abs(printed), spot)


# No change ----------------------------------------------------------------------

_MONEY = r"(?:price|cost|sum|amount|value|charge|money|dollars?|(?:sub)?contract(?! (?:time|duration|period|schedule|completion|days?))|agreement)"
_NO_CHANGE = r"(?:changes?|increase|decrease|adjustment|effect|impact|difference)"
_FREE = any_of(
    rf"\b(?:no|zero|nil|without(?: any)?|not any)\W(?:net |added |additional |extra |further )?(?:{_MONEY}\W)?{_NO_CHANGE}(?: or {_NO_CHANGE})?(?: is| was| will be)?(?: made)? (?:to|in|on|of) (?:the |your |our )?(?:\w+ ){{0,2}}{_MONEY}\b",
    rf"\b(?:no|zero|nil|without)\W(?:added |additional |extra |further )?(?:cost|charge|money|dollars?|price change)\b(?! (?:data|information|figures?|estimate|breakdown|yet|code|(?:is|was) (?:given|stated?|known|shown))\b)",
    rf"\b{_MONEY}\b[^.;?]{{0,40}}?(?:\bnot|\bnever|n't) (?:be )?(?:\w+ )?(?:chang|adjust|increas|decreas|affect|alter|modif|mov)", rf"\b{_MONEY}\b(?: \w+){{0,3}}? (?:remains?|stays?|(?:is |will be )?unchanged|the same)\b",
    rf"(?:\bnot|\bnever|n't) (?:chang\w*|affect|alter|touch|move) (?:the |your |our )?(?:\w+ )?{_MONEY}\b", r"\bcosts? (?:\w+ )?nothing\b|\bnothing extra\b|\beven swap\b|\bn ?/ ?c\b|\b(?:for|is) free\b(?! (?:of|from)\b)|\bfree of chan?rge\b|\b(?:cost|price|budget) neutral\b|(?:\bnot|\bnever|n't) (?:be )?cost (?:\w+ ){0,2}(?:anything|a \w+|extra|more)\b|\b(?:not|never|won't) (?:charge|change|bill) (?:\w+ ){0,2}(?:for|anything|extra)\b|\bsame (?:price|cost)\W*$", rf"\b{_MONEY}\b[^.;?\d]{{0,40}}[:=\s](?:none|nil|no (?:change|impact|effect)|unchanged|zero|no)\W*$")
_NO_CHARGE = re.compile(r"\b(?:no|without|free of)(?: (?:any|added|additional|extra))? charge\b(?! (?:order|card|yet))", re.I)  # read as printed, because folding takes "charge" for "change"
_NOTHING = re.compile(r"\b(?:no|none|nil|zero|without|nothing|free|even|same|unchanged|stays?|remains?|0(?:\.0+)?)\b|(?:\bnot|n't) (?:\w+ )?(?:chang|cost|charg|add|affect|adjust|increas|mov)")
_FOR_SOMETHING_ELSE = re.compile(r"\b(?:cost|charge|change) (?:to \w+(?: \w+)? )?for (?!(?:this|the change|the work|it|that|these)\b)")
_OPEN = re.compile(r"\b(?:tb[da]|to be (?:determined|advised|agreed|confirmed)|(?:to|will|shall) follows?|not (?:yet )?(?:priced?|figured|known)|yet|open|later|separately)\b")


def _is_about_time(spot: Spot) -> bool:
    """True for "No change to the finish date.", which says nothing about the price."""
    printed = " ".join(spot.lines)
    line = fold(printed).text
    return bool(re.search(r"\b(?:times?|schedule|days?|weeks?|date|completion|duration)\b", line)) and not re.search(rf"\b{_MONEY}\b", line) and not _NO_CHARGE.search(printed)


def _says_free(spot: Spot) -> bool:
    """True when the sentence, or a label and its answer, say that the price stays as it is."""
    said, here = f"{spot.named()} {spot.sentence()}", fold(without_numbers(" ".join(spot.lines))).text
    if _OPEN.search(said) or _FOR_SOMETHING_ELSE.search(said) or _is_about_time(spot) or not (_NOTHING.search(here) or _FREE.search(here)):
        return False  # "Total: $1,180.00" over "No change to the finish date."
    nothing = re.search(r"\W(?:nil|none|zero|no change)\W*$", spot.words, re.I)
    if nothing and any(find_money(cell) for cell in spot.over(nothing.start() + 1, spot.words)):
        return True  # "This notice   nil" in a column of sums
    return bool(_FREE.search(said) or _NO_CHARGE.search(re.sub(r"\s+", " ", spot.words))) or amount.says_no_change(said)
