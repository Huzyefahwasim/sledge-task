"""Money: which sums are the change, and which only surround it.

A change order prints the original contract sum, the earlier changes, the sum
before this change, the change itself and the sum after it. Each printed figure is
given one of those parts from the words next to it. The parts lead to the amount,
and they are also what the arithmetic checks work on.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import product, takewhile

from ..evidence import Candidate, Context, Reading, give_up_ranges, sentences, settle
from ..labels import answers_itself, began_above, below, heading_over, is_header, under_a_caption
from ..layout import Row
from ..parse import MONTHS, NUMBER_WORDS, Found, find_dates, find_days, find_money, find_spelled_sums, part_words
from ..wording import any_of, fold, ticked
from .order_number import about_another_order

_NOUN = r"(?:contract|subcontract|agreement|commit|work order|price|amount|sum|total|value)"
_CHANGE = r"(?:change(?: order)?|contract change|order|modification|extra|entry|revision|notice|request|item|action|amendment|variation|credit|deduct|co|cor|pco|sco)"
_AGREED = r"(?:contract|subcontract|agreement)(?: (?:price|sum|total|amount|value))?"
_SERIES = r"(?:changes?|orders?|co|cor|pco|sco|vo|vr|notices?|amendments?|modifications?|variations?)"


_GRANTED = r"(?:approved|agreed|accepted|granted|allowed|negotiated|settled|awarded)"


# Tried in this order, because "contract sum prior to this change order" also
# contains the words of the entries further down.
ROLES: list[tuple[str, re.Pattern]] = [
    ("other", any_of(
        r"liquidated|retain|retention|holdback|budget|contingency|balance|\bfunds?\b|\bloan\b|pay app|billed|invoice|\bpaid\b|permit|penalt",
        r"disincentive|insurance|placeholder|allowance in|per cent|participation|authority match|not committed|engineer.? estimate|\b(?:cost|profit) (?:code|cent(?:er|re)|type)",
        rf"^(?:{_CHANGE}s? )?(?:total|amount|sum|value|cost)s? to date\b",  # with or without this change, that is not said
        r"^(?:total|price|cost)\b.*\b(?:square|cubic|linear|feet|foot|metres?|meters?|yards?|units?|hours|quantity|area|length|weight|volume|pages|sheets|items|number|no)\b")),
    ("this", any_of(
        rf"\b(?:add|added|adjustment|deduct|deducted|credit|increase|decrease|addition|reduction) (?:to|from|in|of) (?:the )?(?:current|original|existing|present) {_NOUN}\b",
        rf"\b(?:revised|new|final|current|total) (?:price|amount|cost|total|value) (?:for|of) this {_CHANGE}\b", r"\bcurrent change order (?:amount|total|value)\b", r"\bnet adjustment\b", r"\bchange(?:s|\(s\))? (?:\w+ ){0,4}at this price$")),
    ("original", any_of(rf"^(?:the )?original (?:\w+ )?{_NOUN}\b(?!.*\b(?:prior|before)\b)")),
    ("previous", any_of(r"^(?:\w+ )?(?:changes|change orders|orders|cos?|variations?|amendments?|modifications?) (?:before|prior to|up to|preceding)\b")),
    ("prior", any_of(
        rf"\b(?:before|prior to|going into|preceding|ahead of)\b.*\b(?:this|{_CHANGE})\b", rf"\bprevious (?:contract|subcontract|agreement)(?: {_NOUN})?$", rf"\b(?:contract|subcontract|agreement)\b.*\bwith approved (?:changes|{_SERIES}) to date$",
        rf"\b{_NOUN}\b.*\bbefore(?: \w+)?$", r"\bbefore$", r"^before\b", rf"\b{_NOUN} was$")),
    ("new", any_of(
        r"\b(?:after|with|including|if) (?:this|the|contract change|change|accepted)\b",
        r"^(?:(?:the|new|total|adjusted) )*(?:contract|subcontract|agreement)\b.*\b(?:incorporating|resulting from|upon(?: (?:approval|execution) of)?) (?:this|the)\b", rf"\b(?:new|revised|adjusted|amended|updated|resulting)\b.*\b{_NOUN}\b",
        rf"\b{_NOUN}\b.*\b(?:after|if accepted|from now on|as amended|carried forward|revised|as adjusted)\b", r"^revised$|\bnew$", r"\b(?:becomes|is now|now)$",
        r"^total (?:contract|subcontract|agreement) (?:value|amount|sum|price)$")),
    ("previous", any_of(
        rf"\b(?:previous|previously|prior|earlier|other)\b.*\b{_SERIES}\b", rf"\bapproved (?:changes|{_SERIES}) to date\b",
        rf"\b{_SERIES}(?: (?:no )?|(?=\d))(?:\d\w*|{NUMBER_WORDS.pattern}) ?(?:[,&-]|\b(?:through|thru|to|and)\b)\s?.*\w", r"\bchanges? (?:to date|before)\b")),
    ("prior", any_of(rf"\b(?:current|present|existing)\b.*\b{_NOUN}\b", rf"\b{_NOUN}\b.*\b(?:today|up to now|now)$", rf"^old {_NOUN}\b")),
    ("original", any_of(r"\boriginal\b|\bas bid\b|\baward(?:ed)?\b|\bat signing\b|\b(?:as|when) signed\b|\bbase (?:bid|contract|value)\b|\binitial\b|\bas let\b")),
    ("this", any_of(
        rf"\bthis (?:\w+ )?{_CHANGE}\b", r"\bamount of (?:the )?(?:contract )?change\b",
        r"\b(?:change order|change|modification|amendment|co) (?:amount|total|sum|value|price|cost)\b", r"\bchange to (?:your|the|contract) price\b",
        rf"\b(?:reduction|increase|decrease|addition|deduction|change|adjustment|add|credit) (?:in|to|of) (?:the |your )?(?:owner|client|port|{_NOUN})\b", rf"\b(?:value|cost|price|amount) of (?:(?:this|the) )?{_CHANGE}\b",
        r"\b(?:cost|price) difference\b|\b(?:amount|price|sum) asked for\b|^value$|\bnet to (?:the )?(?:owner|client)\b|\badded or \(? ?reduced",
        r"\bnet (?:change|increase|decrease|deduction|savings?|extra|deduct|add|cost|amount|effect|addition|credit)\b", r"\btotal (?:add|added|deduct|credit|change|extra|increase|decrease)\b",
        r"\b(?:increased|decreased|goes up|goes down|reduced)\b.*\bby\b", r"\bcost (?:change|impact|of change)\b|\bprice impact\b",
        r"\bproposed (?:increase|decrease|amount|change|price)\b", r"\b(?:added|additional|extra) (?:cost|price|charge|change)\b", rf"\b(?:effect|impact) (?:on|to) (?:the )?{_NOUN}\b", r"\b(?:amount|total) (?:requested|of request)\b",
        r"^(?:[a-z]+ / )?(?:add|deduct|credit|increase|decrease|extra|price increase|price decrease)$", rf"^(?:add|deduct|credit)(?:ed|ion)? (?:to|from) (?:the )?{_NOUN}\b",
        rf"^(?:the )?(?:amount|cost|price|sum|value|total) (?:{_GRANTED}|proposed|claimed|submitted|quoted?)(?: (?:on|upon))?(?: (?:is|was|will be))?$",
        rf"^(?:the )?(?:{_GRANTED}|requested|claimed|submitted|quoted?|estimated|final|lump) (?:amount|cost|price|sum|value|total)(?: (?:is|was|will be))?$", r"^(?:the )?(?:amount|amt)$",
        r"^lump sum(?: price| amount| cost)?$", r"\b(?:contract|price) (?:increase|decrease|adjustment)\b")),
    ("part", any_of(r"\blabou?r\b|\bmaterials?\b|\bequipment\b|\boverhead\b|\bprofit\b|\bbond\b|\btax\b|\bsub ?total\b|\bmarkup\b|\bfee\b|\brental\b|\bfreight\b|\bdirect cost\b")),
    ("total", any_of(r"^(?:grand |our |net |sum )?(?:total|totals|price|cost|total cost)\b(?!.*(?:so far|to date))|^net$")),
]
_STRONG = any_of(
    rf"\bthis (?:\w+ )?{_CHANGE}\b", r"\bamount of\b", r"\bnet (?:change|increase|decrease|cost|extra|deduct)\b", r"\bchange order (?:amount|total)\b",
    r"\bcost change\b|\bproposed\b|\bby\b|\bco amount\b|\btotal (?:add|deduct|credit)\b")
_DOWN = re.compile(r"\b(?:deduct\w*|credit\w*|decreas(?:ed?|es)|lower(?:ed|s)|reduc(?:ed?|es|ing|tions?)|savings?|less|minus|refund\w*|rebates?|discounts?|omissions?|omit(?:ted)?|deletions?|goes down|give (?:you )?back|gets? .{0,12}back|"
    r"(?:amount|sum|price|cost|money|total) (?:(?:to|is|was|be|being) )*(?:taken (?:off|out)|removed|returned|given back|saved|cut|subtracted)|"
    r"(?:takes?|removes?|cuts?|trims?) (?:off|out of|from) (?:the |your |our )?(?:contract|subcontract|agreement|price|cost|sum|total))\b|\bsaves?(?: (?:you|us|the \w+))?\W*$")
_UP = re.compile(r"\b(?:add|adds|added|addition\w*|increas(?:ed?|es)|rais(?:ed|es)|extra|goes up)\b")

# In a sentence such a word only counts when it is said of the money. "The price for the
# six data drops" and "the reduced pressure valve" say nothing about the sign.
_MONEY_WORD = r"(?:price|cost|sum|amount|value|total|contract|subcontract|agreement|budget|bill|it|this|that)"
_BE = r"(?:(?:is|was|will|shall|be|been|has|to(?= be\b)|gets?|hereby|now|also|then) )*"  # but not "the cost to cut the opening"
_DOWN_SAID = any_of(
    r"\b(?:credit\w*|deduct\w*|refund\w*|rebate|omission|decreas(?:ed?|es)|lowers|reductions?)\b", r"\bsav(?:es?|ings?)(?: (?:you|us|the \w+|of|is|to|comes))*\W*$", r"\b(?:less|minus)\W*$",
    rf"\breduc(?:e|es|ing) (?:the |your |our |this )?(?:\w+ )?{_MONEY_WORD}\b", rf"\b{_MONEY_WORD} {_BE}(?:reduced|lowered|cut|drops?|dropped|goes down|comes down)\b",
    r"\b(?:give|gives|get|gets) .{0,12}back\b")
_WORK = r"(?:pressure|noise|sound|speed|odou?r|vibration|glare|heat|flow|voltage|dust|draft|friction)"
LESS_OF_IT = re.compile(rf"\b{_WORK}\W+(?:reduc|deduct|decreas)\w+|\b(?:reduc|decreas|lower)\w*\W+(?:the )?{_WORK}\b")  # "noise reduction panels" are no credit
_OFF = r"(?:credits?|deduct\w*|savings?|salvage|reductions?|discounts?|refunds?|omissions?|deletions?)"
_LEFT = re.compile(  # "Total less credit", "Net change, credits included" and "the price after deductions"
    r"(\b(?:totals?|price|cost|amount|sum|value|net)\b(?:\W+(?!(?:is|are|was|were|will|comes?|came|has|have|gives?|gets?|goes|by)\b)\w+){0,8}?)"
    rf"\W+(?:(?:less|minus|after|with|including|net of) (?:\w+ )?{_OFF}|{_OFF}(?: \w+){{0,4}}? (?:applied|included|deducted|taken (?:off|out))|(?:less|minus)(?= (?!by\b|than\b)[a-z]))\b")
_FREE = re.compile(r"\b(?:money|swap|free|charge|n ?/ ?c)\b")
_INSTRUCTION = re.compile(r"\( ?(?:show|use|enter|indicate|put|mark|check|circle|if|write|state|insert|give|in)\b[^)]*\)")  # "(show deductions in brackets)"
_NOT_MONEY = re.compile(r"\b(?:times?|days?|duration|completion|schedule|programme|calendar|weeks?)\b")
_MONEY = re.compile(r"\b(?:price|cost|sum|amount|value|total|credit|deduct|charge|dollars|materials?|extra|contract \w+ \$)\b")
_NO_CHANGE = r"no change(?! (?:orders?|requests?|no)\b)"  # but not "CONTRACT NO.   CHANGE ORDER NO."
_NOTHING = re.compile(rf"\b(?:none|{_NO_CHANGE}|no cost|unchanged|nil|even swap|zero|(?:stays?|remains?) the same|no money|no charge)\b")
_OPEN = re.compile(  # on folded text, where "follow" has become "follows" and "priced" has become "price"
    r"\b(?:tbd|to be determined|(?:to|will|shall) follows?|not (?:yet )?(?:priced?|figured|known)|needs? pricing|"
    r"(?:price|cost|amount|pricing|credit|extra|status)\W+(?:(?:is|remains?|still|left|stays?) ){0,2}open\b(?! (?:up|the)\b)|will send (?:the|a) (?:cost|price)|not without a price|"
    r"leave the amount blank|will price it)\b")


@dataclass
class Figure:
    """One printed sum and the part it plays."""

    role: str
    value: float
    signed: bool    # the page itself says which way the change goes
    score: float    # how plainly the label names the change
    row: int


@dataclass
class Sums:
    """The contract sums as printed on the change order."""

    original: float | None = None
    previous: float | None = None
    prior: float | None = None
    new: float | None = None


_UP_TO = re.compile(rf"\b(?:with|after|including|through|thru)\b.{{0,20}}?\b{_SERIES} ?(?:no )?\W?(?:\d{{1,4}} ?(?:to|thru|through|and|-) ?(?:{_SERIES} ?)?\W?)?0*(?P<last>\d{{1,4}})$")


_ITEM_CODE = re.compile(rf"\b{_SERIES}(\d{{1,4}})-(\d{{1,4}})\b")  # "CO5-1" is a line of change order 5, while "CO1-4" is four change orders


def _of_the_sum(words: str) -> str:
    """Folded words without the credits and deductions that are in the sum already. "Total less credit" is what is left, "with a credit of" is the credit itself."""
    words = re.sub(rf"\bless than\W*$|, less than\b|\bmore or less\b|\bno (?:\w+ )?{_OFF}\b", "", LESS_OF_IT.sub("work", words))
    return words if re.search(r"\bof\W*$", words) else _LEFT.sub(r"\1", words)


def role_of(label: str, own_number: str | None = None) -> str | None:
    """The part a figure plays, judged from the folded words beside it."""
    label = _INSTRUCTION.sub("", re.sub(r"\s*[-+(<$.,:=]+$", "", label)).strip(" .:$=")
    if not re.search(rf"\b{_AGREED}\b", label):
        label = _of_the_sum(label).strip(" ,()")
    if _NOT_MONEY.search(label) and not re.search(r"\b(?:price|cost|sum|amount|value|materials?|credit)\b", label):
        return None  # "contract time before this change order"
    counted = _UP_TO.search(label) if re.search(rf"\b{_NOUN}\b", label) else None
    if own_number and counted and own_number.isdigit():
        return "new" if counted["last"] == own_number else "prior"  # "price with change orders 1 to 4"
    if own_number and re.search(rf"\b{_SERIES} (?:no )?0*{re.escape(own_number.lower())}$", label) and not re.search(r"\b(?:before|after|with|through|to|and)\b", label):
        return "this"
    label = _ITEM_CODE.sub(lambda m: "item" if int(m[1]) >= int(m[2]) or m[1].lstrip("0") == own_number else m[0], label)
    role = next((role for role, pattern in ROLES if pattern.search(label)), None)
    return None if role == "this" and about_another_order(label, own_number) else role


def direction(words: str) -> int:
    """Which way folded words say that the price goes: 1 up, minus 1 down, 0 when they do not say."""
    words = _of_the_sum(words)
    if len(words.split()) > 7:  # a sentence, where "the reduced pressure valve" says nothing about the price
        return -1 if _DOWN_SAID.search(words[-100:]) else 0
    return bool(_UP.search(words)) - bool(_DOWN.search(words))


_CALLED = re.compile(
    r"\bthis (?:(?:is|(?:\w+ ){1,3}?(?:is|represents|gives|results in|will be|shall be))) (?:an? )?(?:net )?(?:(?P<down>credit|deduct\w*|reduction|decrease|saving)|(?P<up>extra|addition|increase|additional cost))\b")


def calls_the_change(context: Context) -> int:
    """What a sentence such as "This is a credit to the owner" says about the change: 1 an extra, minus 1 a credit, 0 nothing."""
    said = [m for part in context.paragraphs if context.weight[part.first] >= 0 for m in _CALLED.finditer(fold(part.text).text)]
    down, up = sum(bool(m["down"]) for m in said), sum(bool(m["up"]) for m in said)
    return (up > 0) - (down > 0)


def says_no_change(words: str) -> bool:
    """True when folded words say that the price stays as it is."""
    return not _OPEN.search(words) and bool(_NO_MONEY.search(words) or _NOTHING.search(words) and (_MONEY.search(words) or _FREE.search(words)))


_UNIT = r"(?:s\.?f|l\.?f|s\.?y|c\.?y|sq|cu|lin|square|cubic|linear|feet|foot|ft|yards?|tons?|lbs?|pounds of|kg|m[23\u00b2\u00b3]|gallons?|hours?|hrs?|ea)\b"
_QUANTITY = re.compile(rf"^ ?{_UNIT}", re.I)  # behind the number in "1,250 SF"


def _mostly_number(text: str) -> bool:
    return len(re.findall(r"[A-Za-z]", re.sub(r"\b(?:CR|USD|CAD|EUR|GBP|AUD)\b", "", text))) <= 4


def _sums(text: str) -> list[Found]:
    """Sums of money in a cell. A bare "3" is a quantity or a form number, so it is skipped."""
    bare = _mostly_number(text)
    taken = find_dates(text) + find_days(text)
    found = [f for f in find_money(text, need_symbol=not bare) if not _QUANTITY.match(text[f.end:]) and not any(d.start < f.end and f.start < d.end for d in taken)]
    if not found and re.search(r":\s*[-($]*\d", text):
        found = [f for f in find_money(text, need_symbol=False) if re.search(r"\.\d\d\b", text[f.start:f.end])][:1]
    return [f for f in found if not _is_plain(text[f.start:f.end]) or (bare and abs(f.value) >= 100)]


def _marked_as_money(text: str) -> list[Found]:
    return [m for m in find_money(text, need_symbol=False) if not _is_plain(text[m.start: m.end])]


def _is_plain(printed: str) -> bool:
    """True for a number that nothing marks as money: no currency, no cents, no thousands."""
    return not re.search(r"[$£€₹]|\d[.,]\d\d\b|\d[,.' ]\d{3}\b|[A-Za-z]|(?<![\d.,])0[.0]*$", printed)


# Figures in forms and tables --------------------------------------------------

def read_figures(context: Context, own_number: str | None = None) -> list[Figure]:
    """Every sum on the page whose part can be told from its label."""
    figures: list[Figure] = []
    for i, row in enumerate(context.rows):
        figures += _from_row(context.rows, i, own_number)
        figures += _under_captions(context.rows, i, own_number)
        if len(row.cells) >= 3 and (is_header(row) or len(row.cells) >= 4):
            figures += _from_table(context.rows, i, own_number)
    return figures + _contract_in_sentences(context)


_CONTRACT_WAS = re.compile(rf"\b{_AGREED} (?:is|was|stands|stood)(?: current(?:ly)?| now)?(?: at)?\W*$")
_CONTRACT_IS = re.compile(rf"\bnew {_AGREED} (?:is|of|will be)\W*$|\b{_AGREED} (?:becomes|is now|will be|goes to)\W*$|\bbrings the {_AGREED} to\W*$")


def _contract_in_sentences(context: Context) -> list[Figure]:
    """"The subcontract is at $148,900 today", and further on "the new total is $143,685"."""
    found = []
    for part in context.paragraphs:
        if part.first == part.last and len(context.rows[part.first].cells) > 1:
            continue
        printed = find_money(part.text)
        for first, second in zip(printed, printed[1:]):
            before = fold(part.text[max(0, first.start - 80): first.start]).text
            if fold(part.text[first.end: second.start]).text.strip() == "to" and re.search(rf"\b{_AGREED}\b.{{0,40}}\bfrom\W*$", before):
                found += [Figure("prior", first.value, True, 0, part.first), Figure("new", second.value, True, 0, part.first)]
        for money in printed:
            before = fold(part.text[max(0, money.start - 80): money.start]).text
            role = "new" if _CONTRACT_IS.search(before) else "prior" if _CONTRACT_WAS.search(before) else None
            if role and money.value > 0:
                found.append(Figure(role, money.value, True, 0, part.first))
    return found


_PLAIN_SUM = r"(?:amount|cost|price|sum|value|total)"
_EARLIER_FIGURE = re.compile(rf"(?:the )?(?:(?:quoted?|estimated?) {_PLAIN_SUM}|{_PLAIN_SUM} (?:quoted?|estimated?))\W*$")  # a plain "Amount" beside it counts for more
_ASKED_FIGURE = re.compile(rf"(?:the )?(?:(?:requested|claimed) {_PLAIN_SUM}|{_PLAIN_SUM} (?:requested|claimed))\W*$")  # and here a person has to look


def _figure(role: str, value: float, words: str, row: int) -> Figure:
    words = _of_the_sum(_INSTRUCTION.sub("", words))
    signed = value < 0 or role != "this"
    if role in ("this", "total") and value > 0:
        down, up = bool(_DOWN.search(words)), bool(_UP.search(words))
        if down != up:
            value, signed = (-value if down else value), True
    score = 1.7 if role == "total" else 1.6 if _EARLIER_FIGURE.match(words) else 1.9 if _ASKED_FIGURE.match(words) else 3.0 if _STRONG.search(words) else 2.1 if re.match(r"(?:the )?(?:amount|value)\W*$", words) else 2.6
    return Figure(role, value, signed, score + 0.5 * bool(re.search(rf"\b{_GRANTED}\b", words)), row)


_CALCULATION = re.compile(  # all but the result of "Net change: 9,900.00 - 1,300.00 = 8,600.00"
    rf"[-($£€]{{0,3}}\d[^:=A-Za-z]{{0,40}}(?:(?:(?:x|less|plus|minus|and|at)\b|{_UNIT})[^:=A-Za-z]{{0,40}}){{0,5}}=\s*(?=[-($£€]{{0,3}}\s?\d)", re.I)


def _from_row(rows: list[Row], i: int, own_number: str | None) -> list[Figure]:
    row, words, above = rows[i], "", ""
    alone = [_labelled(cell, own_number, i) for cell in row.cells]
    if sum(f is not None for f in alone) >= 2:
        return [f for f in alone if f]  # "Agreement was $1,081,250   Credit ($13,800)   Agreement is now $1,067,450"
    if _UNCHANGED.match(fold(ticked(row.text)).text):
        return [Figure("this", 0.0, True, 3.0, i)]
    if re.fullmatch(rf"{_SERIES} (?:no )?0*{re.escape((own_number or '-').lower())}", fold(row.cells[0].text).text) and len(row.cells) >= 3 and _sums(row.cells[-1].text):
        return [Figure("this", _sums(row.cells[-1].text)[0].value, True, 2.6, i)]  # our own line in a list of changes
    for k, cell in enumerate(row.cells):
        text = re.sub(r"^\W*\d{1,2}[.)]\s+(?=[A-Za-z])", "", ticked(cell.text))  # "10. Total cost" is item 10 of a list
        text = _CALCULATION.sub("", text) if "=" in text else text
        above = above if words else fold(began_above(rows, i, cell)).text
        sums = _sums(text)
        if not sums:
            words = f"{words} {fold(text).text}".strip()
            continue
        if any(_OPEN.search(fold(said).text) for said in sentences(text[: sums[0].start])[:-1]):
            return []  # "The price is not known yet. An early quote was $8,250.00."
        own = fold(text[: sums[0].start]).text
        if direction(words) * direction(own) < 0:
            words = (_UP if direction(words) > 0 else _DOWN).sub("", words).strip()  # "Increase: ______   Decrease: $8,600.00"
        label = f"{words} {own}".strip()
        if len(label.split()) > 14 or _NO_MONEY.search(label):
            return []  # a sentence, not a label
        if words and answers_itself(text) and re.search(r"\b(?:contract|subcontract|agreement)\b", fold(text.partition(":")[0]).text):
            return []  # "Amount of this change:          Contract price: $450,000.00"
        label = f"{above} {label}".strip()
        role = role_of(label, own_number)
        if role is None and words and answers_itself(text) and re.search(r"\b(?:price|cost|sum|increase|decrease)\b", words):
            role = role_of(own, own_number)  # "Contract price   [X] Increase   Amount: $64,900.00"
        if role in ("prior", "new") and not re.search(rf"\b{_NOUN}\b", label) and _is_about_a_fund(rows, i):
            return []
        if role and re.search(r"[a-z]{2}", label):
            if _is_plain(text[sums[0].start: sums[0].end]) and abs(sums[0].value) < 1000 and not _MONEY.search(label):
                return []  # "Before this order   240" counts days or feet
            under_this = _under_this(rows, i)
            sums = under_this or sums
            if role in ("original", "prior", "new") and (sums[0].value < 0 or re.match(r"(?:less|credit|deduct|add|minus|plus)\b", label)):
                return []  # "Less laminate top in the original price   -$1,050.00"
            values = role in ("this", "total") and not under_this and _across_the_columns(rows, i, k) or [sums[0].value]
            return [_figure(role, value, f"{label} {fold(text[sums[-1].end:]).text}", i) for value in values]
        words = ""
    role = role_of(words, own_number)
    if role in (None, "part", "other") or role_of(f"{above} {words}".strip(), own_number) != role or find_dates(row.text) or len(words.split()) > 14:
        return []
    if _NOTHING.search(words) and (role == "this" or re.search(r"\b(?:none|nil|zero)$", words)):
        return [Figure(role, 0.0, True, 3.0, i)]
    alone = len(row.cells) == 1 and i + 1 < len(rows) and len(rows[i + 1].cells) == 1  # and no line of a table
    if role == "this" and alone and _NOTHING.fullmatch(fold(below(rows, i, 0)).text.strip(" .")):
        return [Figure(role, 0.0, True, 3.0, i + 1)]
    if i + 1 < len(rows) and not is_header(row) and re.search(r"[A-Za-z]{3}", rows[i + 1].cells[0].text):
        return []  # the next line has a label of its own, so the figure on it is not ours
    if len(row.cells) > 2 and is_header(row) and role_of(fold(row.cells[-1].text).text, own_number) != role:
        return []  # the figure under the last heading does not belong to the first one
    under = below(rows, i, len(row.cells) - 1)
    sums = _sums(under)
    return [_figure(role, sums[0].value, words, i + 1)] if sums and _mostly_number(under) else []


def _under_captions(rows: list[Row], i: int, own_number: str | None) -> list[Figure]:
    """Figures on the line below "Increase of this Change Order:", when another caption stands beside it."""
    row, found = rows[i], []
    for k, cell in enumerate(row.cells if len(row.cells) > 1 or not is_header(row) else []):
        words = fold(ticked(cell.text)).text.strip()
        role = role_of(words, own_number) if cell.text.rstrip().endswith(":") and len(words.split()) < 14 and not _sums(cell.text) else None
        if role not in ("this", "original", "previous", "prior", "new") or not heading_over(rows, i, cell) or _NOT_MONEY.search(heading_over(rows, i, cell)):
            continue
        for j, text in under_a_caption(rows, i, k):
            sums = _sums(text)
            if sums and _mostly_number(text):
                found.append(_figure(role, sums[-1].value, words, j))
            if sums or text.rstrip().endswith(":"):
                break
    return found


_ONE_WORD = re.compile(r"(?:add|deduct|credit|extra|increase|decrease)s?")
_NOT_LISTED = re.compile(r"\b(?:contract|subcontract|agreement|bid|price|sum|value|original|previous|prior|before|old|current|existing|present|to date|so far|budget|balance)\b")


def _line(row: Row) -> tuple[str, float]:
    """The folded label and the sum of a line such as "2. Labor   $1,300.00", or 0 when there is no single sum at its end."""
    end = ticked(row.cells[-1].text)
    sums = _sums(end)
    label = fold(" ".join([*(ticked(c.text) for c in row.cells[:-1]), end[: sums[0].start] if sums else ""])).text.strip(" .:-$(")
    value = sums[0].value if len(sums) == 1 else 0
    return re.sub(r"^\d{1,2}[.)]? ", "", label), -value if value > 0 and direction(label) < 0 else value


def _single_items(rows: list[Row], figures: list[Figure]) -> set[int]:
    """The rows such as "Credit   $1,300.00" that are one line of a list with a total under it, and not the whole change.

    That is certain when the lines add up to the sum below them. If they do not, the total is as good an answer.
    """
    found = set()
    for figure in figures:
        page, i = rows[figure.row].page, figure.row
        if figure.role != "this" or not _ONE_WORD.fullmatch(_line(rows[i])[0]):
            continue
        above: list[float] = []  # the lines from this one up
        for row in reversed(rows[max(0, i - 20): i + 1]):
            label, value = _line(row)
            if row.page != page or _NOT_LISTED.search(label):
                break
            above += [value] if value else []
        under: list[float] = []
        for j in range(i + 1, min(i + 12, len(rows))):
            label, value = _line(rows[j])
            total = next((f for f in figures if f.row == j and f.role in ("this", "total") and not _ONE_WORD.fullmatch(label)), None)
            if rows[j].page != page or not total and _NOT_LISTED.search(label):
                break
            last = total or value and (j + 1 == len(rows) or not _line(rows[j + 1])[1])
            if last and any(_equal(abs(sum(under) + sum(above[:n])), abs(value)) for n in range(1, len(above) + 1) if n + len(under) > 1):
                figure.role = "item"
                found.add(i)
            elif total and len(above) + len(under) > 1 and not _equal(abs(total.value), abs(figure.value)):
                figure.score = min(figure.score, total.score)
                found.add(i)
            if last:
                break
            under += [value] if value else []
    return found


def _is_about_a_fund(rows: list[Row], i: int) -> bool:
    """True under a heading such as "Allowance for unforeseen conditions"."""
    heading = next((r for r in reversed(rows[max(0, i - 4): i]) if r.page == rows[i].page and not _sums(r.text)), None)
    return bool(heading and re.search(r"\b(?:allowance|contingency|budget|funds?|loan|purchase order|holdback|retainage)\b", fold(heading.text).text))


def _under_this(rows: list[Row], i: int) -> list[Found]:
    """The sum under a heading such as "9A (this one)" when a row holds several sums."""
    if sum(bool(_sums(c.text)) for c in rows[i].cells) < 2:
        return []
    for row in reversed(rows[max(0, i - 8): i]):
        for heading in row.cells:
            if row.page == rows[i].page and re.search(r"\bthis\b", fold(heading.text).text) and len(row.cells) >= 2 and not _sums(heading.text):
                return next((_sums(c.text) for c in rows[i].cells if c.x1 > heading.x0 - 2 and c.x0 < heading.x1 + 2 and _sums(c.text)), [])
    return []


_COLUMN_OF_THE_TOTAL = re.compile(  # but not the contract sum that runs along beside it
    r"^(?!.*\b(?:contract|subcontract|agreement|new|revised|running|date|balance|paid|billed|previous|prior|original|unit)\b).*\b(?:total|amount|extended|extension|net|change|difference|increase|decrease|approved)\b")


def _across_the_columns(rows: list[Row], i: int, k: int) -> list[float]:
    """What counts in a row with a figure in every column, from cell k on: the one under "Total", and not the one under "Labor".

    Without such a heading the last figure counts when the others add up to it. If they
    do not, the first and the last are both returned, and a person has to choose.
    """
    found = [(cell, _sums(cell.text)[0]) for cell in takewhile(lambda c: _mostly_number(c.text), rows[i].cells[k:]) if _sums(cell.text)]
    found = [(cell, money) for cell, money in found if not _is_plain(cell.text[money.start: money.end])] or found  # "120" may count hours
    values = [money.value for _, money in found]
    if len(set(values)) < 2:
        return values[:1]
    headings = [_heading_of(rows, i, cell) for cell, _ in found]
    ways = [direction(words) for words in headings]
    if {1, -1} <= set(ways):  # "Increase" and "Decrease"
        return [round(sum(way * abs(value) for way, value in zip(ways, values)), 2)]
    counting = [value for words, value in zip(headings, values) if _COLUMN_OF_THE_TOTAL.search(words)]
    if counting or _equal(sum(values[:-1]), values[-1]):
        return (counting or values)[-1:]
    return [values[0], values[-1]]


def _heading_of(rows: list[Row], i: int, cell) -> str:
    """The folded heading of the column that a cell stands in."""
    for row in takewhile(lambda r: r.page == rows[i].page, reversed(rows[:i])):
        for over in row.cells if len(row.cells) > 1 else []:
            if over.x1 > cell.x0 - 2 and over.x0 < cell.x1 + 2 and re.search(r"[A-Za-z]{2}", over.text) and not _sums(over.text):
                return fold(over.text).text
    return ""


_UNCHANGED = re.compile(rf"^(?:(?:contract )?{_NOUN}|cost|cost difference|price)\W+(?:none|{_NO_CHANGE}|unchanged|nil|not? changed|stays the same)\b")


def _labelled(cell, own_number: str | None, row: int) -> Figure | None:
    """The figure in a cell that carries its own label."""
    text = ticked(cell.text)
    sums = _sums(text)
    label = fold(text[: sums[0].start]).text if sums else ""
    if not re.search(r"[a-z]{3}", label) or len(label.split()) > 7:
        return None
    role = role_of(label, own_number)
    return _figure(role, sums[0].value, label, row) if role and role not in ("part", "other") else None


def _from_table(rows: list[Row], i: int, own_number: str | None) -> list[Figure]:
    """Read a table whose headings give the parts and whose last full row holds the totals."""
    columns = table_columns(rows, i, own_number)
    if _counts_items(rows, i):
        columns = [(role, k) for role, k in columns if role == "this"]  # "new" is the new cost of an item there, and no contract sum
    both_ways = {1, -1} <= {direction(fold(rows[i].cells[k].text).text) for role, k in columns if role == "this"}  # "Increase" and "Decrease"
    if len(columns) < 2:
        return []
    best: list[Figure] = []
    for j in range(i + 1, min(i + 12, len(rows))):
        if rows[j].page != rows[i].page:
            break
        line = []
        for role, k in columns:
            text = column_text(rows, i, k, j)
            sums = _sums(text) if _mostly_number(text) and not find_days(text) else []
            if sums:
                figure = _figure(role, sums[-1].value, fold(rows[i].cells[k].text).text, j)
                line.append(Figure(role, figure.value, True, 3.0, j))
        label = fold(rows[j].cells[0].text).text
        if both_ways and re.search(r"\b(?:totals?|net)\b", label) and line:
            columns_of_this = [f.value for f in line if f.role == "this"][-2:]
            best = [*(f for f in line if f.role != "this"), Figure("this", round(sum(columns_of_this), 2), True, 3.0, j)]
        elif not both_ways and len(line) >= 2 and "day" not in label and (not best or re.search(r"\btotals?\b|\bamount\b", label)):
            best = line
    return best


def _counts_items(rows: list[Row], i: int) -> bool:
    """True for the headings of a table with quantities and unit prices."""
    return any(re.search(r"\b(?:qty|quantity|unit)\b", fold(c.text).text) for row in rows[max(0, i - 1): i + 1] if row.page == rows[i].page for c in row.cells)


def table_columns(rows: list[Row], i: int, own_number: str | None = None) -> list[tuple[str, int]]:
    """Which columns of a heading row hold which part, as (part, column) pairs."""
    if any(_sums(c.text) for c in rows[i].cells):
        return []
    headings = [fold(c.text).text for c in rows[i].cells]
    roles = [(role_of(words, own_number), k) for k, words in enumerate(headings) if words not in ("amount", "price", "cost", "total")]
    return [(role, k) for role, k in roles if role in ("this", "new", "prior", "original", "previous")]


def column_text(rows: list[Row], heading: int, k: int, j: int) -> str:
    """The text of row j that sits under heading cell k."""
    cells = rows[heading].cells
    left = cells[k - 1].x1 if k else float("-inf")
    right = cells[k + 1].x0 if k + 1 < len(cells) else float("inf")
    for other in rows[j].cells:
        if other.x1 > left and other.x0 < right and other.x1 >= cells[k].x0 - 2 and other.x0 <= cells[k].x1 + 12:
            return other.text
    return ""


# Figures in sentences ---------------------------------------------------------

_SAID = [
    (2.7, re.compile(r"(?:not to exceed|do not go over|up to a maximum of|capped at|cap of|limit of)\W*(?:\w+ ){0,2}\W*$")),
    (2.6, re.compile(r"\b(?:increas(?:ed?|es)|decreas(?:ed?|es)|reduc(?:ed|es)|lower(?:ed|s)|rais(?:ed|es)|goes (?:up|down)|extra|credit|deduct|add|adds|added|adding)\b(?: \w+){0,4}? (?:by|of|is)\b[^.]*$")),
    (2.6, re.compile(r"\b(?:adds?|deducts?|credit|extra|(?:added|additional|extra) (?:cost|price|charge|amount))\W*$")),
    (2.2, re.compile(r"\bapproved as (?:you )?(?:sent|submitted|priced|quoted|proposed)(?: it)?\W*$")),
    (2.6, re.compile(rf"\b{_GRANTED}(?: (?:it|this|that))? (?:at|for|on|in the amount of)\W*$|\bin the (?:net )?amount of\W*$")),
    (2.5, re.compile(r"\b(?:it|that|this|which|work|change|total|price|cost|all) (?:all )?(?:comes|came|adds up|works out|prices? out|amounts) to\W*$")),
    (2.5, re.compile(r"\b(?:this|the|all) (?:\w+ )?(?:work|change|job|extra) costs\W*$|\bdo (?:it|this|that|the work|this work) for\W*$")),
    (2.4, re.compile(r"\b(?:give|gives|get|gets|credits?|refund)(?: (?:you|back|him|her|them|the \w+))*\W*$")),
    (2.3, re.compile(r"\b(?:ask|asking|asks|asked) for\W*$|\brequest(?:s|ing)?(?: for)?\W*$")),
    (2.3, re.compile(
        r"\b(?:\w+'s|our|my|his|her|their|the|total|proposed)(?: (?:revised|additional|extra|added|agreed|final|quoted|total|net))? (?:price|cost|total|figure|charge|proposal)\b(?: \w+){0,12}? "
        r"(?:is|was|of|at|totals)\W*$")),
]
_ROUGH = re.compile(r"\b(?:guess\w*|rough(?:ly)?|ballpark|order of magnitude|budget (?:line|figure|number|purposes)|somewhere (?:between|around))\b")
_TO_ANOTHER = re.compile(r"^\s*(?:to|or|-|\u2013)\s*[$£€]?\s?\d[^=]*$")
_WRITTEN_OUT = re.compile(rf"\b(?:{NUMBER_WORDS.pattern}|dollars?|pounds|euros?|cents?|and|no|\d\d ?/ ?100|no/100)\W*$")
_SAID_AFTER = re.compile(r"^\W*(?:back\b(?! out)|all in\b|credit\b|extra\b|more\b)")
_THINGS = re.compile(  # "1,250 tiles" and "250 more tiles" count something, "450 more for the larger drains" is a price
    r"^(?: ?|\W*(?:more|extra) )(?!(?:more|extra|back|credit|off|all|each|for|than|then|to|from|on|in|at|by|per|with|without|and|or|but|if|when|once|after|before|over|under|above|below|as|so|because|due|"
    r"is|was|are|were|be|will|would|can|has|have|had|not|no|thats?|this|these|which|its?|we|i|you|he|she|they|the|an?|our|your|their|his|her|my|please|thanks?|now|today|"
    r"net|total|even|flat|lump|only|just|max\w*|tops|plus|less|minus|includ\w+|installed|complete|labou?r|materials?|worth|dollars|bucks|tax|approved|accepted|agreed|works|fine|ok|okay|good)\b)[a-z]{2,}")
_A_YEAR = re.compile(rf"(?:[/.-]|\b(?:in|since|\d\d?,?|(?:{'|'.join(MONTHS)})[a-z]*\.?(?: of)?) )(?:19|20)\d\d$", re.I)  # "On June 3, 2025 more rock was found"
_SETTLED_AFTER = re.compile(r"^\W*(?:works|is (?:fine|ok|okay|good|approved|accepted|agreed)|approved|accepted)\b")  # "$7,900 works. Go ahead."
_NOT_IT = re.compile(
    r"\b(?:(?:contract|subcontract|agreement|work order|original|new) (?:sum|price|amount|value|total)|revised (?:contract|sum|amount|value|total))\b(?! (?:is )?(?:in|de)creased| goes)|\b(?:contract|subcontract) (?:is|was|stays|to)\b|"
    r"allowance|retain|budget|\bfunds?\b|contingency|pay(?:ment)? app|pay request|\bper\b|warrant|permit|\bfee\b|\bline\b|\bleft\b|already has|\bfor (?:labor|material)|deposit|"
    r"\bitems? \d|\bbid\b|\balternate\b|\bquote\b|\beach\b|estimated?|\bwas\b.*\bbid\b|late charge|bills?\b|change orders? \w+ (?:through|to|and)|changes to\b|electrician|supplier|sub'?s price|which is\b")
_ABOUT_BILLS = re.compile(r"\b(?:bills?|invoices?|warrants?|payroll|vouchers?|payments?|bonds?|checks?|cheques?)\b[^.]{0,20}\bin the amount of\W*$")
_NOT_AFTER = re.compile(rf"^\W*(?:a|per|each|/) ?(?:month\b|day\b|week\b|{_UNIT})|^ ?{_UNIT}|^\W*for (?:labor|material|the \w+ line)|^\W*(?:change|charge) on\b")
_NO_MONEY = any_of(
    r"\bno (?:added |additional |extra )?(?:change|cost|money|charge)\b(?! (?:orders?|requests?|no)\b)[^.]{0,40}\b(?:price|cost|money|contract(?! (?:time|schedule|duration|completion|period|milestones?))|sum|amount|change|owner)\b",
    r"\b(?:price|cost|amount)\b[^.]{0,20}\?\W*(?:stays the same|no|none)\b", r"\bno (?:added|additional|extra) (?:cost|charge)\b", r"\b(?<!unit )(?:contract )?(?:price|cost|sum|amount) (?:will be |is |remains |stays |does )?(?:unchanged|not change|the same|where (?:it|they) (?:is|was|are))\b",
    r"\b(?:effect|change) (?:on|in|to) (?:the )?(?:contract )?(?:price|sum|amount|cost) (?:is )?(?:none|zero|nil)\b", r"\btime only\b", r"\bat no (?:additional )?cost\b")


def _from_sentences(context: Context, items: set[int], own_number: str | None) -> list[Candidate]:
    found: list[Candidate] = []
    for part in context.paragraphs:
        if part.first == part.last and (part.first in items or sum(_mostly_number(c.text) and bool(_sums(c.text)) for c in context.rows[part.first].cells) >= 2):
            continue  # a line of a table, which _from_row has read already
        for sentence in sentences(part.text):
            words = fold(sentence).text
            if re.match(r"if\b", words):
                continue
            if _NO_MONEY.search(words) and not re.search(r"\bpay\b|\bfilled\b|\bholds?\b", words):
                found.append(context.candidate(0.0, 2.4, "wording", part.first, sentence))
            elif _OPEN.search(words) and re.search(r"\b(?:price|cost|amount|credit|extra|pricing)\b", words):
                found.append(context.candidate(None, 2.7, "open", part.first, sentence))
            if _ROUGH.search(words):
                continue  # "My rough guess is 85,000 to 110,000 all in"
            end = 0
            sums = find_money(sentence, need_symbol=False)
            if not find_money(sentence):
                sentence = part_words(sentence)
                sums = find_spelled_sums(sentence) or find_money(sentence, need_symbol=False)
            for money in sums:
                printed, after = sentence[money.start:money.end], fold(sentence[money.end:money.end + 40]).text
                plain = not re.search(r"[$£€]|[A-Z]{3}|(?i:dollar|pound|euro)|\.\d\d\b", printed)
                counts = _THINGS.match(after) or _A_YEAR.search(sentence[:money.end])
                if plain and (counts or not (re.search(r"\d,\d{3}", printed) or abs(money.value) >= 100 and _SAID_AFTER.match(after))):
                    continue
                before = _of_the_sum(_without_the_words(fold(sentence[max(end, money.start - 400):money.start]).text))
                if _TO_ANOTHER.match(sentence[money.end:]) and not re.search(r"\bfrom\W*$", before):
                    break  # a range is not a price
                end = money.end
                settled = _SETTLED_AFTER.match(after) and role_of(before[-80:]) in (None, "this", "total")
                score = 2.9 if settled else next((score for score, pattern in _SAID if pattern.search(before)), 2.2 if _SAID_AFTER.match(after) else 0)
                if not score or about_another_order(before, own_number, after) or _NOT_AFTER.match(after) or _ABOUT_BILLS.search(before) or (_NOT_IT.search(before) and score < 2.55):
                    continue
                value = money.value
                rising = re.search(r"\bincreas\w+|\badd|\bextra\b", before[-60:])
                if value > 0 and (_DOWN_SAID.search(before[-100:]) or re.match(r"\W*(?:back|credit)\b(?! out)|\s*(?:less|cheaper|lower)(?: than\b|\W*$)", after)) and not rising:
                    value = -value
                found.append(context.candidate(value, score, "wording", part.first, sentence))
    return found


# The answer -------------------------------------------------------------------

def contract_sums(context: Context, figures: list[Figure]) -> Sums:
    """The contract sums before and after, from the change order itself and not from a page behind it.

    A packet can print several figures that would do for a part. The set that adds
    up is used if there is one, so that only a real mismatch reaches the checks.
    """
    def options(role: str) -> list[float]:
        found = sorted((f for f in figures if f.role == role), key=lambda f: -context.weight[f.row])
        return list(dict.fromkeys(f.value for f in found))[:4]

    this, previous = options("this"), options("previous")
    if len(previous) > 1:
        previous.append(round(sum(previous), 2))  # earlier changes listed one by one
    best, most = Sums(), None
    for original, earlier, prior, new in product(*(o or [None] for o in (options("original"), previous, options("prior"), options("new")))):
        before = prior if prior is not None else _total(original, earlier)
        agreed = 0
        if None not in (original, earlier, prior):
            agreed += 1 if _equal(original + earlier, prior) else -1
        if None not in (before, new) and this:
            agreed += 1 if any(_equal(before + t, new) for t in this) else -1
        if new is None and None not in (original, earlier, prior) and any(_equal(original + earlier + t, prior) for t in this):
            prior, new, agreed = None, prior, 1  # "current value" with this change already in it
        if most is None or agreed > most:
            best, most = Sums(original, earlier, prior, new), agreed
    return best


def _total(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else round(a + b, 2)


def _equal(a: float, b: float) -> bool:
    return abs(a - b) < 0.011


def read_amount(context: Context, figures: list[Figure], sums: Sums, own_number: str | None = None) -> Reading:
    """The signed amount of the change."""
    difference = round(sums.new - sums.prior, 2) if sums.new is not None and sums.prior is not None else None
    items = _single_items(context.rows, figures)
    direction = _direction(context, items)
    candidates = _from_sentences(context, items, own_number)
    for figure in figures:
        if figure.role not in ("this", "total"):
            continue
        value = figure.value
        if not figure.signed:
            if difference and abs(abs(difference) - abs(value)) < 0.01:
                value = difference
            elif direction < 0:
                value = -value
        candidates.append(context.candidate(value, figure.score, "label", figure.row))
    give_up_ranges(candidates, _marked_as_money)
    if difference is not None and not any(c.value is not None and abs(c.value + difference) < 0.01 and difference for c in candidates):
        printed = any(abs(abs(m.value) - abs(difference)) < 0.01 for r in context.rows for m in find_money(r.text, need_symbol=False))
        row = next(f.row for f in figures if f.role == "new")
        if printed or not candidates:
            candidates.append(context.candidate(difference, 2.4 if printed else 1.8, "label" if printed else "worked out", row))
        for c in candidates:
            if c.value is not None and abs(c.value - difference) < 0.01:
                c.score += 0.8
    reading = settle(context, candidates, lambda a, b: abs(a - b) < 0.01)
    if difference is not None and reading.value is not None and abs(reading.value - difference) < 0.01 and reading.evidence != "worked out":
        reading.evidence = "confirmed"
    return reading


def _without_the_words(text: str) -> str:
    """"the sum of six thousand five hundred dollars" is "the sum of" when the figure stands right behind."""
    while written := _WRITTEN_OUT.search(text):
        text = text[: written.start()]
    return text


_THE_SUM = rf"(?: (?:in|to|from))?(?: the)?(?: {_NOUN})+"
_EITHER_WAY = r"(?:(?:add|addition|increase|credit|extra|deduct|deduction|decrease) ?(?:/|or) ?(?:add|addition|increase|credit|extra|deduct|deduction|decrease): )?"  # "Add/Deduct: DEDUCT"


def _direction(context: Context, items: set[int]) -> int:
    """Which way the change goes when the figure itself does not say: 1, minus 1 or 0."""
    down = up = 0
    for i, row in enumerate(context.rows):
        if context.weight[i] < -0.5 or i in items:
            continue
        for cell in row.cells:
            words = fold(ticked(cell.text)).text.strip(" :.")
            down += bool(re.fullmatch(rf"{_EITHER_WAY}(?:\w+ )?(?:type: |kind: )?(?:deduct(?:ion)?|credit|decreased?|deductive|reduced?)(?:{_THE_SUM}| change order)?", words))
            up += bool(re.fullmatch(rf"{_EITHER_WAY}(?:\w+ )?(?:type: |kind: )?(?:add|increased?|addition|additive)(?:{_THE_SUM}| change order)?", words))
    return (up > 0) - (down > 0) or calls_the_change(context)
