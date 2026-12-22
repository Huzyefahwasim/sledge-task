"""Checks that go beyond the type of each value.

A change order repeats itself: the sum before plus the change is the sum after, the
line items add up to the total, the extra days move the completion date. When two of
those disagree, at least one of them is wrong and a person has to look, however sure
the reader was. The checks only use what is printed in the document.

Every check returns the sentences that a person gets to read, and nothing when all is well.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from functools import partial
from math import prod

from .evidence import Candidate, Context, sentences
from .fields import same
from .labels import is_header
from .parse import DAYS, find_dates, find_days, find_money, find_spelled_sums, impossible_date, words_to_number
from .readers.amount import calls_the_change, column_text
from .readers.amount import direction as money_direction
from .readers.days import is_about_time
from .readers.order_date import signing_dates
from .readers.order_number import about_another_order
from .rules import Extraction
from .wording import fold, leaves_open_which_way, speaks_to_a_program, ticked

MOST_DAYS = 365          # more than this on one change order is possible, but worth a look
MOST_OF_CONTRACT = 0.5   # so is a change of more than half the contract
SIGNED_AHEAD = 30        # days that the last signature may lie before the date of the change order
CENT = 0.011


def run(values: dict, facts: Extraction, today: date | None = None) -> list[str]:
    """Every reason in the document itself for a person to look at it."""
    context, amount, days, when = facts.context, values["amount"], values["schedule_impact_days"], values["date"]
    return [
        *_missing(values, facts),
        *_orders_to_a_program(context),
        *_worked_out(values, facts),
        *(_said_twice(values, facts) or _asked_for(values, facts) or _nearly_the_same(amount, facts)),
        *_only_about(values, facts),
        *_credit_or_extra(amount, facts),
        *_which_way(amount, days, context),
        *(_contract_sums(amount, facts) or _running_total(amount, context)),
        *_line_items(amount, context),
        *_quantities(context),
        *_words_and_figures(context),
        *_days(days, facts),
        *_dates(when, context, today or date.today()),
        *_approval(values["approval_status"], facts),
        *_several_orders(values, context),
    ]


def _missing(values: dict, facts: Extraction) -> list[str]:
    needed = ("project_name", "change_order_number", "date", "amount")
    unreal = values["date"] is None and impossible_date(facts.fields["date"].quote)
    missing = [name.replace("_", " ") for name in needed if values[name] is None and not (name == "date" and unreal)]
    listed = " or ".join(filter(None, [", ".join(missing[:-1]), *missing[-1:]]))
    found = [f"no {listed} was found"] if missing else []
    return [*found, f"the date is printed as {unreal}, which is not in the calendar"] if unreal else found


def _orders_to_a_program(context: Context) -> list[str]:
    """A line that tells the reading program what to say. Nobody writes that on an honest change order."""
    lines = [row.text for row in context.rows]
    found = next((text for text in [*lines, *map(" ".join, zip(lines, lines[1:]))] if speaks_to_a_program(text)), None)
    return [f"a line is written for a program and not for people: {found[:100]}"] if found else []


def _worked_out(values: dict, facts: Extraction) -> list[str]:
    """A value that nobody wrote down but that follows from two others is given, and a person confirms it."""
    found = []
    for name, message in (
        ("amount", "the amount is not printed, it is the difference between the contract sums before and after"),
        ("schedule_impact_days", "the days are not printed, they are the difference between the contract time before and after"),
    ):
        reading = facts.fields[name]
        if reading.evidence == "worked out" and values[name] is not None and values[name] == reading.value:
            found.append(message)
    return found


# The same thing said twice ----------------------------------------------------

_SAYS = re.compile(r"\b(?:is|are|will be|comes to|asks? for|asking for|there is no|no additional|no change)\b")
_ASKED = re.compile(r"\b(?:requested|asked|claimed|proposed|quoted?|submitted)\b")
_GRANTED = re.compile(r"\b(?:approved|granted|allowed|agreed|accepted|negotiated|settled|awarded)\b")
_NEAR_GRANTED, _NEAR_ASKED = (   # the words in front of a figure, and those behind it
    (re.compile(rf"{word.pattern}(?: \w+){{0,3}}\W*$"), re.compile(rf"\W*(?:(?:is|was|were|has|have|been|that|which|we|you|they|he|she) )*{word.pattern}")) for word in (_GRANTED, _ASKED))
_SOMETHING_ELSE = re.compile(r"\b(?:previous\w*|prior|earlier|to date|so far|budget|allowance|funds?|loan|bills?|invoices?|not|if|unless)\b|\b(?:contract|subcontract|agreement)\b(?! time)")
_DATE_FIELD = re.compile(r"^\W*(?:[\w ]+ )?date\b[^:\d]*:", re.I)


def _said_twice(values: dict, facts: Extraction) -> list[str]:
    """A second answer, printed on the change order nearly as plainly as the one that was taken."""
    found = []
    for name, another, nothing in (
        ("amount", "the amount is {} in one place and {} in another", "the amount is {}, but one line says that the price does not change"),
        ("schedule_impact_days", "the change is {} days in one place and {} in another", "the change is {} days, but one line says that the time does not change"),
        ("date", "the change order is dated {} in one place and {} in another", ""),
    ):
        value, seen = values[name], facts.fields[name].seen
        if value is None or not seen:
            continue
        taken = next((c for c in seen if same(name, c.value, value)), seen[0])
        for other in seen:
            a_total = name == "amount" and _is_a_total(other) and taken.basis == "wording"
            if same(name, other.value, value) or other.score < max(2.5, seen[0].score - 1) and not a_total or facts.context.weight[other.row] < 0:
                continue
            if name == "amount" and abs(abs(other.value) - abs(value)) < CENT or not a_total and not _is_about_the_same(name, taken, other):
                continue
            show = _money if name == "amount" else str
            found.append((nothing if other.value == 0 else another).format(show(value), show(other.value)))
            break
    return found


def _is_a_total(line: Candidate) -> bool:
    """"Total   $8,600.00" is a weak label, but it says more than "The crane costs $1,200.00"."""
    return line.basis == "label" and bool(re.match(r"\W*(?:grand )?total\b", fold(line.quote).text))


def _is_about_the_same(name: str, taken: Candidate, other: Candidate) -> bool:
    """True when two lines answer the same question. "Days requested: 6" and "Days granted: 4" do not."""
    first, second = fold(taken.quote).text, fold(other.quote).text
    if _ASKED.search(second) and _GRANTED.search(first):
        return False
    if name == "date":
        return bool(_DATE_FIELD.match(taken.quote) and _DATE_FIELD.match(other.quote))
    return bool(_SAYS.search(first) or _SAYS.search(second))  # two figures in a table have two different labels for a reason


def _asked_for(values: dict, facts: Extraction) -> list[str]:
    """The figure of a request, while another line of the paper grants a different one."""
    own = values["change_order_number"]
    for name, figures, show in (("amount", find_money, _money), ("schedule_impact_days", find_days, "{} days".format)):
        value = values[name]
        line = fold(next((c.quote for c in facts.fields[name].seen if c.value == value), "")).text
        asked, granted = {value} if _ASKED.search(line) and not _GRANTED.search(line) else set(), []
        for part in facts.context.paragraphs:
            for sentence in sentences(part.text) if facts.context.weight[part.first] > -0.5 else []:
                end = 0
                for m in figures(sentence):
                    before, after = fold(sentence[end: m.start]).text, fold(sentence[m.end: m.end + 40]).text
                    end = m.end
                    if about_another_order(before, own, after) or _SOMETHING_ELSE.search(before):
                        continue
                    if _NEAR_GRANTED[0].search(before) or _NEAR_GRANTED[1].match(after):
                        granted.append(m.value)
                    elif _NEAR_ASKED[0].search(before) or _NEAR_ASKED[1].match(after):
                        asked.add(m.value)
        other = next((v for v in granted if value is not None and abs(v) != abs(value) and v not in vars(facts.sums).values()), None)
        if other is not None and value in asked and value not in granted:
            return [f"the paper asks for {show(value)}, but another line grants {show(other)}"]
    return []


def _nearly_the_same(amount: float | None, facts: Extraction) -> list[str]:
    """A second figure that is nearly the same is more likely a slip than another price.

    A cost before markup can be close as well, so a figure with little support, or the
    total of a page behind the change order, only counts with the same digits in another order.
    """
    if amount is None:
        return []
    reading, context = facts.fields["amount"], facts.context
    others = [c.value for c in reading.seen if abs(abs(c.value) - abs(amount)) > CENT and c.value * amount > 0]
    near = [v for v in others if _is_swapped(v, amount) or v in (reading.value, *reading.rivals) and _is_close(v, amount)]
    totals = [m.value for row in context.rows if re.search(r"\btotals?\b", fold(row.text).text) for m in find_money(row.text, need_symbol=False)]
    near += [v for v in totals if _is_swapped(v, amount) and abs(abs(v) - abs(amount)) > CENT]
    return [f"the amount is {_money(amount)} in one place and {_money(near[0])} in another"] if near else []


_ROUGHLY = re.compile(r"\b(?:about|approx\w*|around|roughly|nearly|almost|close to|circa)\W*$|[~\u2248] ?$"), re.compile(r"^\W*(?:or so|approx\w*|more or less|give or take|plus or minus)\b|^\s*(?:\+ ?/ ?-|\u00b1)")


def _only_about(values: dict, facts: Extraction) -> list[str]:
    """"The extra cost is about $8,600.00", and no line that prints the same figure without the "about"."""
    found = []
    bare = partial(find_money, need_symbol=False)
    for name, figures, message in (("amount", find_money, "the price is only given as about {:,.2f}"), ("schedule_impact_days", find_days, "the time is only given as about {} days")):
        value = values[name]
        if not value:
            continue
        lines = [(part.text, figures) for part in facts.context.paragraphs if facts.context.weight[part.first] > -0.5]
        lines += [(c.quote, bare) for c in facts.fields[name].seen if c.value == value and not figures(c.quote)]  # "Days added by this change order: 4"
        exact = [
            not (_ROUGHLY[0].search(text[max(0, m.start - 30): m.start].lower()) or _ROUGHLY[1].match(text[m.end:].lower()))
            for text, find in lines for m in find(text) if abs(abs(m.value) - abs(value)) < CENT]
        found += [message.format(value)] if exact and not any(exact) else []
    return found


def _credit_or_extra(amount: float | None, facts: Extraction) -> list[str]:
    """"This is a credit to the owner" has to go with a figure below zero."""
    said, reading = calls_the_change(facts.context), facts.fields["amount"]
    if not amount or not said:
        return []
    if said * amount < 0:
        return [f"the amount is {_money(amount)}, but one line calls the change {'a credit' if said < 0 else 'an extra'}"]
    if said < 0 and reading.evidence != "confirmed" and money_direction(fold(reading.quote).text) == 0 and not re.search(r"[-(\u2212]\s?[$£€]?\s?\d|\bCR\b", reading.quote):
        return ["the amount is printed without a minus sign, and only a sentence calls the change a credit"]
    return []


def _which_way(amount: float | None, days: int | None, context: Context) -> list[str]:
    """"[ ] Increase   [ ] Decrease   Amount: $8,600.00" does not say whether the figure is above or below zero."""
    found = []
    for i, row in enumerate(context.rows):
        if context.weight[i] >= 0 and leaves_open_which_way(row.text):
            about_time = is_about_time(fold(row.text).text)
            if days if about_time else amount:
                found.append("it is not marked whether the time gets longer or shorter" if about_time else "it is not marked whether the price goes up or down")
    return list(dict.fromkeys(found))


# Sums -------------------------------------------------------------------------

def _contract_sums(amount: float | None, facts: Extraction) -> list[str]:
    sums, found = facts.sums, []
    if None not in (sums.original, sums.previous, sums.prior) and abs(sums.original + sums.previous - sums.prior) > CENT:
        found.append(
            f"original contract {_money(sums.original)} and earlier changes {_money(sums.previous)} make {_money(sums.original + sums.previous)}, "
            f"but the sum before this change is printed as {_money(sums.prior)}")
    before = sums.prior
    if before is None and sums.original is not None and sums.previous is not None:
        before = sums.original + sums.previous
    if amount is not None and before is not None and sums.new is not None and abs(before + amount - sums.new) > CENT:
        found.append(f"{_money(before)} changed by {_money(amount)} is {_money(before + amount)}, but the new contract sum is printed as {_money(sums.new)}")
    negative = [v for v in (sums.original, sums.prior, sums.new) if v is not None and v < 0]
    if negative:
        found.append(f"a contract sum of {_money(negative[0])} cannot be right")
    size = before or sums.original
    if amount and size and abs(amount) > MOST_OF_CONTRACT * abs(size):
        found.append(f"a change of {_money(amount)} is large for a contract of {_money(size)}")
    return found


def _running_total(amount: float | None, context: Context) -> list[str]:
    """The sum before, the change and the sum after, one under the other, whatever the labels call them."""
    if not amount:
        return []
    last: list[tuple[float, float, int]] = []   # value, right edge and page of the figures so far
    for i, row in enumerate(context.rows):
        cell = row.cells[-1]
        money = find_money(ticked(cell.text), need_symbol=False)
        if context.weight[i] < -0.5 or len(money) != 1 or not re.search(r"\d\.\d\d\b|\d,\d{3}\b", cell.text):
            continue
        last = [*last[-2:], (money[0].value, cell.x1, row.page)]
        if len(last) < 3 or len({page for _, _, page in last}) > 1 or max(x for _, x, _ in last) - min(x for _, x, _ in last) > 12:
            continue
        before, change, after = (value for value, _, _ in last)
        if abs(abs(change) - abs(amount)) > CENT or before < 2 * abs(amount) or after <= 0 or abs(before + amount - after) < CENT:
            continue
        if _is_swapped(before + amount, after) or abs(before + amount - after) < 0.05 * abs(amount):
            return [f"{_money(before)} changed by {_money(amount)} is {_money(before + amount)}, but the sum under it is printed as {_money(after)}"]
    return []


_LEFT_OUT = re.compile(r"\bnot included\b|\bexcluded\b|\balternates?\b|\boptional\b|\bfor information\b")
_TAKEN_OFF = re.compile(r"\b(?:credits?|less|minus|deduct\w*|omit\w*|deletions?|discounts?|savings?|refunds?|rebates?)\b")
_NOT_AN_ITEM = re.compile(r"\b(?:contract|original|previous|prior|before|after|new|revised|budget|balance|allowance|unit price|rate)\b")


def _line_items(amount: float | None, context: Context) -> list[str]:
    """Compare a printed total with the figures above it, in the same column or in a list.

    The figures above a total are not always meant to add up to it. Unless they form
    a plain list that ends in the word "Total", only a near miss is reported, because
    that is what a slip in the arithmetic looks like.
    """
    if not amount:
        return []
    announced = _items_under_a_sentence(amount, context)
    if announced:
        return announced
    column: list[tuple[float, float]] = []   # value and right edge of cells that hold nothing but a sum
    listed: list[tuple[float, str]] = []     # sums at the end of lines that follow each other, with their words
    slack = 40 if context.doc.pages[0].source == "text" else 12  # pasted text does not line up as well
    page = None
    for i, row in enumerate(context.rows):
        if context.weight[i] < -0.5 or row.page != page:
            column, listed, page = [], [], row.page
        cell, words = row.cells[-1], fold(row.text).text
        text = ticked(cell.text)
        money = [m for m in find_money(text, need_symbol=False) if re.search(r"[$£€]|\d\.\d\d|\d,\d{3}", text[m.start:m.end])]
        if len(money) != 1 or money[0].end < len(text) - 3:
            listed = []
            if is_header(row):
                column = []
            continue
        if _LEFT_OUT.search(words):
            continue
        value, alone = money[0].value, money[0].start < 3
        if abs(abs(value) - abs(amount)) < CENT and "round" not in words:
            above = [v for v, edge in column if alone and abs(edge - cell.x1) < slack]
            plain_list = bool(re.match(r"\W*(?:grand |net )?totals?\b", words)) and len(listed) >= 2 and not any(_NOT_AN_ITEM.search(line) for _, line in listed)
            figures = above if len(above) >= 2 and not plain_list else [v for v, _ in listed]
            if amount > 0 and len(figures) >= 2 and abs(sum(figures) + amount) < CENT:
                return [f"the items above the total come to {_money(-amount)}, but the total is printed without a minus sign"]
            total = _missed(figures, value, plain_list) if len(figures) >= 2 else None
            if total is not None:
                return [f"the items above the total add up to {_money(total)}, not {_money(abs(value))}"]
        value = -value if value > 0 and _TAKEN_OFF.search(words) else value
        listed.append((value, words))
        if alone:
            column.append((value, cell.x1))
    return []


def _missed(figures: list[float], printed: float, strict: bool) -> float | None:
    """What the figures come to when no way of adding them reaches the printed total."""
    unsigned = [abs(v) for v in figures]
    ways = [_without_subtotals(figures), _without_subtotals(unsigned)]
    for values in (figures, unsigned):
        running = 0.0
        for n, v in enumerate(reversed(values)):  # the last items may be the only ones that belong to this total
            running += v
            if n:
                ways.append(running)
    if any(abs(abs(way) - abs(printed)) < CENT for way in ways) or len(figures) == 2 and abs(figures[0] * figures[1] - abs(printed)) < 1:
        return None
    near = min(ways, key=lambda way: abs(abs(way) - abs(printed)))
    return abs(near) if _is_a_slip(near, printed) else abs(ways[0]) if strict else None


def _without_subtotals(values: list[float]) -> float:
    """The sum when subtotals stand between the items, so that nothing is counted twice."""
    kept: list[float] = []
    for v in values:
        for n in range(2, len(kept) + 1):
            if abs(sum(kept[-n:]) - v) < CENT:
                del kept[-n:]
                break
        kept.append(v)
    return sum(kept)


def _items_under_a_sentence(amount: float, context: Context) -> list[str]:
    """"This is a credit of $21,350:" with the parts of it listed underneath."""
    rows = context.rows
    for part in context.paragraphs:
        if not part.text.rstrip().endswith(":") or not any(abs(abs(m.value) - abs(amount)) < CENT for m in find_money(part.text)):
            continue
        items = []
        for row in rows[part.last + 1: part.last + 12]:
            money = find_money(row.cells[-1].text, need_symbol=False)
            if len(row.cells) < 2 or len(money) != 1:
                break
            items.append(abs(money[0].value))
        total = sum(items)
        if len(items) >= 2 and abs(total - abs(amount)) > CENT and _is_a_slip(total, amount):
            return [f"the items under the total add up to {_money(total)}, not {_money(abs(amount))}"]
    return []


_TIMES = re.compile(
    r"(?<![\w./$])(?P<count>\d[\d,]*(?:\.\d+)?)\s*(?:[A-Za-z]{1,9}\.?\s*){0,2}(?:x|X|@|at|\u00d7)\s*(?P<price>[$£€]\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*\.\d\d)(?!\d)\s*(?:(?:/|per|each|ea)[\s\w.]{0,10})?\W*$")
_COUNTED = re.compile(r"^(?:estimated? )?(?:qty|quantity|quantities|hours|hrs)\b")
_PRICE_OF_ONE = re.compile(r"\bunit (?:price|cost|rate)\b|^(?:hourly )?rate\b|\bprice each\b")
_EXTENDED = re.compile(r"\b(?:amount|total|extension|extended|cost|value|increase|decrease|price)\b")


def _quantities(context: Context) -> list[str]:
    """"40 hours x $77.50   $3,900.00" is wrong by itself, whatever the total says."""
    rows = context.rows
    for i, row in enumerate(rows):
        money = find_money(row.cells[-1].text, need_symbol=False)
        if len(money) == 1:
            ahead = " ".join([*(c.text for c in row.cells[:-1]), row.cells[-1].text[: money[0].start]])
            m = _TIMES.search(ahead)
            if m:
                count, price = _number(m["count"]), _number(m["price"])
                others = [float(n) for n in re.findall(r"(?<![\w.,/])\d{1,3}(?![\w.,/])", ahead[: m.start()])]  # "2 men, 30 hours each at 90.00"
                if not any(_multiplies(count * times, price, money[0].value) for times in (1, prod(others), *others)):
                    return [_wrong_product(count, price, money[0].value)]
        headings = [fold(c.text).text for c in row.cells]
        counted = next((k for k, words in enumerate(headings) if _COUNTED.search(words)), None)
        priced = next((k for k, words in enumerate(headings) if _PRICE_OF_ONE.search(words)), None)
        if None in (counted, priced) or priced <= counted:
            continue
        extended = [k for k in range(priced + 1, len(headings)) if _EXTENDED.search(headings[k])]
        for j in range(i + 1, min(i + 25, len(rows))):
            if rows[j].page != row.page or is_header(rows[j]) or re.search(r"\b(?:totals?|net)\b", fold(rows[j].text).text):
                break
            count, price = (_number(column_text(rows, i, k, j)) for k in (counted, priced))
            products = [v for v in (_number(column_text(rows, i, k, j)) for k in extended) if v]
            last = _number(rows[j].cells[-1].text)
            products = [last] if products == [price] and last else products  # the price can reach under the next heading
            if count and price and len(products) == 1 and not _multiplies(count, price, products[0]):
                return [_wrong_product(count, price, products[0])]
    return []


def _number(text: str) -> float | None:
    """A number that stands alone, without its sign and its currency."""
    m = re.fullmatch(r"[-+(\s]*[$£€]?\s*(\d[\d,]*(?:\.\d+)?)[\s)]*", text)
    return float(m[1].replace(",", "")) if m else None


def _multiplies(count: float, price: float, product: float) -> bool:
    """True when the product fits, give or take a price that was rounded, or one that is for a hundred or a thousand."""
    slack = CENT + 0.0051 * count
    return any(abs(count * price / size - abs(product)) <= slack for size in (1, 100, 1000))


def _wrong_product(count: float, price: float, product: float) -> str:
    return f"{count:,g} times {_money(price)} is {_money(count * price)}, but the line says {_money(abs(product))}"


def _words_and_figures(context: Context) -> list[str]:
    """"Four thousand dollars ($4,500.00)" says two different things."""
    above = ""
    for part in context.paragraphs:
        for spelled in find_spelled_sums(part.text):
            figures = find_money(part.text[spelled.end: spelled.end + 40]) or find_money(part.text[max(0, spelled.start - 30): spelled.start])[-1:]
            if not figures and spelled.start < 3:
                figures = find_money(above)[-1:]  # the words stand under the figure
            if abs(spelled.value) >= 100 and figures and abs(abs(figures[0].value) - abs(spelled.value)) > CENT:
                return [f"the amount is written out as {_money(abs(spelled.value))} but printed as {_money(abs(figures[0].value))}"]
        above = part.text
    return []


def _is_a_slip(a: float, b: float) -> bool:
    """True when two sums are close, or when a single slip of the hand turns one into the other."""
    return _is_close(a, b) or _is_swapped(a, b) or _is_one_digit_off(a, b)


def _is_close(a: float, b: float) -> bool:
    return abs(abs(a) - abs(b)) < 0.05 * abs(b)


def _is_swapped(a: float, b: float) -> bool:
    return sorted(f"{abs(a):.2f}") == sorted(f"{abs(b):.2f}")


def _is_one_digit_off(a: float, b: float) -> bool:
    first, second = f"{abs(a):.2f}", f"{abs(b):.2f}"
    return len(first) == len(second) and sum(x != y for x, y in zip(first, second)) == 1


# Time -------------------------------------------------------------------------

def _days(days: int | None, facts: Extraction) -> list[str]:
    found, text = [], facts.context.doc.text
    if days is not None and abs(days) > MOST_DAYS:
        found.append(f"{days} days is a lot for one change order")
    line = facts.timeline
    if None not in (days, line.before, line.after) and line.before + days != line.after:
        found.append(f"{line.before} days changed by {days} is {line.before + days}, but the new contract time is printed as {line.after} days")
    if None not in (days, line.moved) and line.moved != days and not (line.since_award and line.moved > days):
        working = re.search(r"\b(?:work|working|business) days?\b", fold(text).text)
        most = abs(days) * 7 / 5 + 4  # weekends, and a holiday or two
        if not (working and line.moved * days > 0 and abs(days) <= abs(line.moved) <= most):
            found.append(f"the change is {days} days but the completion date moves by {line.moved} days")
    for m in DAYS.finditer(text):
        spelled = words_to_number(m["n"]) if m["fig"] else None
        if spelled is not None and spelled != abs(int(m["fig"])):
            found.append(f"the days are written out as {spelled} but printed as {abs(int(m['fig']))}")
            break
    return found


_CONTRACT = r"(?:contract|agreement|subcontract)"
_CONTRACT_DATE = re.compile(
    rf"\b(?:{_CONTRACT} date|date of (?:the )?{_CONTRACT}|award date|date of award|{_CONTRACT}\b(?:(?!chang|modif|amend|order|complet).){{0,30}}?\b(?:signed|executed|awarded|dated))\b(?: on)?\W*(?P<then>.*)")


def _dates(value: str | None, context: Context, today: date) -> list[str]:
    if value is None:
        return []
    when, found = date.fromisoformat(value), []
    if when > today:
        found.append(f"the date {value} is in the future")
    if when.year < 1990:
        found.append(f"the date {value} is too old to be right")
    signed = [d for d in signing_dates(context) if d.year > 1990]
    if signed and max(signed) < when - timedelta(days=SIGNED_AHEAD):
        found.append(f"the last signature is dated {max(signed).isoformat()}, long before the change order itself ({value})")
    for i, row in enumerate(context.rows):
        for k, cell in enumerate(row.cells):
            label = _CONTRACT_DATE.search(fold(cell.text).text)
            if not label or context.weight[i] < -0.5:
                continue
            beside = " ".join([label["then"]] + [fold(c.text).text for c in row.cells[k + 1: k + 2]])
            agreed = next((d.value for d in find_dates(beside, context.day_first) if d.start < 20), None)
            if agreed and agreed > when:
                return [*found, f"the change order is dated {value}, before the contract date {agreed.isoformat()}"]
    return found


# Approval, and more than one change order ---------------------------------------

def _approval(status: str | None, facts: Extraction) -> list[str]:
    signed, blank, left_open = (facts.signatures.get(key) for key in ("signed", "blank", "left_open"))
    said = facts.fields["approval_status"]
    if status == said.value == "pending" and said.evidence in ("label", "confirmed") and facts.signatures.get("enough") and not blank:
        return ["it is called pending although every signature line is signed"]
    if status != "approved":
        return []
    if blank and not signed:
        return ["it is called approved but nobody has signed it"]
    if blank:
        return [f"it is called approved but {blank} of {signed + blank} signature lines {'is' if blank == 1 else 'are'} empty"]
    return [f"it counts as approved, but the form leaves the choice open: {left_open[:80]}"] if left_open else []


_TITLE = re.compile(r"\b(?:change order|change request|co|cor|pco)(?: no)?\W{0,3}0*(\d{1,4}(?:r\d)?)\b(?!\W{0,3}(?:to|thru|through|and)?\W{0,3}(?:co)?\W{0,2}\d)")
_REQUEST = re.compile(r"\b(?:change request|cor|pco)(?: no)?\W{0,3}0*(\d{1,4})\b")
_FOR_REFERENCE = re.compile(r"\b(?:for reference|for information|prior|previous|earlier|superseded|void)\b")


def _several_orders(values: dict, context: Context) -> list[str]:
    """A form for another change order in the same file. The output only has room for one.

    The form of a request that our own change order names, such as "PCO 2", is the paperwork behind it.
    """
    asked = {number for part in context.parts if part.kind == "primary" for row in context.rows[part.start: part.end] for number in _REQUEST.findall(fold(row.text).text)}
    own, contract = (re.sub(r"^\D*0*", "", (values[name] or "").lower()) for name in ("change_order_number", "contract_number"))
    for part in context.parts:
        rows = context.rows[part.start: min(part.start + 10, part.end)]  # the name and address of a firm may stand above the title
        title = next((i for i, row in enumerate(rows) if any(_TITLE.match(fold(cell.text).text) for cell in row.cells)), 0)
        top = [fold(row.text).text for row in rows[: max(4, title + 1)]]
        titles = [m for line in top if not re.match(r"(?:re|regarding|subject)\b", line) for m in _TITLE.finditer(line) if m[1] != contract]
        named = {m[1] for m in titles}
        behind_ours = all(m[1] in asked and _REQUEST.match(m[0]) for m in titles)
        if part.kind == "form" and own and own not in named and len(named) == 1 and not behind_ours and not any(_FOR_REFERENCE.search(line) for line in top):
            return [f"the file also holds a form for change order {named.pop()}, which is not in this output"]
    return []


def _money(value: float) -> str:
    return f"{value:,.2f}"  # without a sign for the currency, which need not be dollars
