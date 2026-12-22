"""Turn printed text into plain values: money, dates, day counts and numbers in words.

Only the way something is written matters here. Each function takes a piece of text
and returns every value it can see, with its position. Which of them is the amount
or the date of the change order is for the readers to decide.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Found:
    """A value and the slice of text it came from."""

    value: object
    start: int
    end: int


def _ahead(text: str, position: int) -> str:
    """The text just in front of a position, kept short so that very long lines stay fast."""
    return text[max(0, position - 200): position]


# Numbers written as words ---------------------------------------------------

UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
    "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11,
    "twelfth": 12, "thirteenth": 13, "fourteenth": 14, "fifteenth": 15,
    "sixteenth": 16, "seventeenth": 17, "eighteenth": 18, "nineteenth": 19,
    "twentieth": 20, "thirtieth": 30,
}

# A scan can lose the blanks between number words, as in "twenty fivethousand" and "fortyand no/100".
_NUMBER_WORD = "|".join(sorted([*UNITS, *TENS, *SCALES], key=len, reverse=True))  # "seventeen" before "seven"
_NUMBER = rf"(?:{_NUMBER_WORD})(?:(?:\s*and\s*|[\s-]*)(?:{_NUMBER_WORD}))*"
NUMBER_WORDS = re.compile(rf"\b{_NUMBER}\b", re.I)
_SINGLE_WORD = re.compile(rf"{_NUMBER_WORD}|and")


def words_to_number(text: str) -> int | None:
    """Read "twenty one" or "four thousand three hundred ten". None if it is not a number."""
    total = current = 0
    seen = False
    letters = re.findall(r"[a-z]+", text.lower())
    words = _SINGLE_WORD.findall(" ".join(letters))
    if "".join(words) != "".join(letters):
        return None
    for word in words:
        if word == "and" and seen:
            continue
        if word in UNITS:
            current += UNITS[word]
        elif word in TENS:
            current += TENS[word]
        elif word == "hundred":
            current = max(current, 1) * 100
        elif word in SCALES:
            total += max(current, 1) * SCALES[word]
            current = 0
        else:
            return None
        seen = True
    return total + current if seen else None


# Money ----------------------------------------------------------------------

CURRENCY = r"(?:(?:US|CA|CDN|AU|NZ|A|C)?\$|£|€|₹|\b(?:USD|CAD|GBP|EUR|AUD|NZD|INR)\b)"
_WHOLE = r"(?!\d|[.,]\d)"  # the number may not go on, so that no part of a longer one is taken for the whole
_GROUPED = rf"\d{{1,3}}(?:[,.'’ ]\s?\d{{3}})+(?:\s?[.,]\s?\d{{2}})?{_WHOLE}"
_LAKHS = rf"\d{{1,2}}(?:,\d{{2}})+,\d{{3}}(?:\.\d{{2}})?{_WHOLE}"
_PLAIN = rf"\d+(?:\s?\.\s?\d{{1,2}}|,\d{{2}})?{_WHOLE}"
MONEY = re.compile(
    rf"""
    (?P<open>[(<]\s*)?
    (?P<sign1>[-+\u2212\u2013\u2014]\s*)?
    (?P<cur1>{CURRENCY}\s*)?
    (?P<open2>\(\s*)?
    (?P<sign2>[-+\u2212\u2013]\s*)?
    (?P<cur2>{CURRENCY}\s*)?
    (?P<num>{_GROUPED}|{_LAKHS}|{_PLAIN})
    (?P<scale>(?:MM?|m)\b|\s?(?:[kK]|[mM]il(?:lion)?|[tT]housand)\b)?
    (?P<sign3>[-\u2212](?![\w-])|\s[-\u2212](?=\W*$))?
    (?P<close>\s*[)>])?
    (?P<cur3>\s?€|\s*(?:USD|CAD|GBP|EUR|AUD|NZD|INR|dollars|euros|pounds(?!\s+of\b))\b)?
    (?P<credit>\s*\(?(?:CR|Cr|cr)\b\)?)?
    """,
    re.X,
)


# "Two Hundred Dollars and No Cents ($200.00)" is not a negative, and neither is "Two HundredDollars ($200.00)".
_IN_WORDS = re.compile(
    rf"(?:(?:\b|\d|no|{_NUMBER_WORD})(?:dollars?|pounds|euros?|cents?|{_NUMBER_WORD})|\b(?:pence|exactly|only|even|sum of)|/\s?100)\s*$", re.I)
_TAKES_A_FIGURE = re.compile(r"(?:\b(?:of|by|is|was|to|at|for|from|be|totals?|equals?)|[:=,]|^)\s*$", re.I)


def _to_float(digits: str) -> float:
    """Read a printed number, working out which mark is the decimal point."""
    digits = re.sub(r"[\s'’]", "", digits)
    tail = re.search(r"[.,](\d{1,2})$", digits)
    if tail:
        whole = re.sub(r"[.,]", "", digits[: tail.start()])
        return float(f"{whole or 0}.{tail.group(1)}")
    return float(re.sub(r"[.,]", "", digits))


def find_money(text: str, need_symbol: bool = True) -> list[Found]:
    """Every sum of money in the text, negatives included.

    Set need_symbol to False when the place on the page already says that the
    number is money, for example in the total column of a table.
    """
    found = []
    text = text.replace("_", " ")  # forms print the amount on top of a ruled line
    for m in MONEY.finditer(text):
        before = text[m.start("num") - 1] if m.start("num") else " "
        if m.start() and before in "-+" and text[m.start() - 1].isalnum():
            before = "x"  # the "-118" in "WDT-118-23"
        after = text[m.end():m.end() + 1]
        scale = (m["scale"] or "").strip().lower()
        has_symbol = bool(m["cur1"] or m["cur2"] or m["cur3"])
        if not has_symbol and (need_symbol or before.isalnum() or after.isalpha() or after in "/%" and after or scale in ("m", "mm")):
            continue
        if re.search(r"\d[.,]$", _ahead(text, m.start("num"))):
            continue  # the tail of a longer number
        value = _to_float(m["num"]) * _SCALE.get(scale, 1)
        if _is_negative(m, text):
            value = -value
        found.append(Found(round(value, 2) + 0.0, m.start(), m.end()))
    return found


_HUNDREDTHS = r"(?:\d\d?|no|zero)(?=\s?/\s?100)"
_WHOLE_PART = re.compile(rf"\b(?:{_NUMBER_WORD})(?:(?:\s*and\s*|[\s-]*)(?:{_NUMBER_WORD})(?!\s?/))*", re.I)
_CURRENCY_AFTER = re.compile(  # but not "two hundred pounds of steel"
    rf"(?:\s*and\s*(?P<part>{_HUNDREDTHS})\s?/\s?100)?\s*(?:dollars?|pounds(?!\s+of\b)|euros?)(?:\b|(?=and))"
    rf"(?:,?\s*and\s*(?:(?P<rest>{_HUNDREDTHS})\s?/\s?100|(?P<cents>no|{_NUMBER})\s*cents?\b))?", re.I)


def part_words(text: str) -> str:
    """Put back the blanks that a scan loses in "FORTYAND NO/100" and "ANDNO/100"."""
    return re.sub(rf"(?i)\band(?=(?:no|\d\d)\s?/\s?100)", "and ", re.sub(rf"(?i)\b({_NUMBER_WORD})and\b", r"\1 and", text))


def find_spelled_sums(text: str) -> list[Found]:
    """Sums written out in words, such as "Eighty Dollars and Fifty Cents"."""
    found = []
    for words in _WHOLE_PART.finditer(text):
        m = _CURRENCY_AFTER.match(text, words.end())
        if not m:
            continue
        cents = m["part"] or m["rest"] or m["cents"] or "0"
        cents = int(cents) if cents.isdigit() else words_to_number(cents) or 0
        found.append(Found((words_to_number(words.group()) or 0) + cents / 100, words.start(), m.end()))
    return found


_SCALE = {"k": 1000, "thousand": 1000, "m": 1_000_000, "mm": 1_000_000, "mil": 1_000_000, "million": 1_000_000}


def _is_negative(m: re.Match, text: str) -> bool:
    """Whether the signs and brackets around a figure make it negative.

    In "This change - $2,385.00" the dash only stands between the label and the
    figure, and in "the added cost ($5,720.00) with the next bill" the brackets
    only hold a remark.
    """
    ahead, behind = _ahead(text, m.start()), text[m.end():]
    if m["credit"] or m["sign3"] or re.search(r"\b(?:CR|Cr)\b\W*$", ahead) or (m["sign2"] or "").strip() in ("-", "\u2212", "\u2013"):
        return True
    dash = m["sign1"] or ""
    if dash.strip() in ("-", "\u2212", "\u2013") and not (dash[-1:].isspace() and re.search(r"[\w)]\s*$", ahead)):
        return True
    if not (m["open"] or m["open2"]) or not m["close"] or _IN_WORDS.search(ahead):
        return False
    return not re.match(r",?\s*[a-z]{2}", behind) or bool(_TAKES_A_FIGURE.search(ahead))


# Dates ----------------------------------------------------------------------

MONTHS = {
    name[:3]: i
    for i, name in enumerate(
        "january february march april may june july august september october november december".split(), 1
    )
}
_MONTH = (
    r"(?P<mon>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_YEAR = r"(?P<y>\d{4}|[’']?\d{2})\b(?!:\d|\s?[ap]\.?m\b)"  # not the hour in "Apr 8, 10:32 AM"
_ORDINAL_DAY = "|".join(sorted(ORDINALS, key=len, reverse=True))
_YEAR_IN_WORDS = r"two\s+thousand(?:\s+and)?\s+(?P<yw>(?:ten|eleven|twelve|\w+teen|twenty|thirty)(?:[\s-]+(?:one|two|three|four|five|six|seven|eight|nine))?)\b"
DATE_PATTERNS = [
    re.compile(r"\b(?P<y>(?:19|20)\d{2})\s?(?P<sep>[-/.])\s?(?P<m>\d{1,2})\s?(?P=sep)\s?(?P<d>\d{1,2})\b"),
    re.compile(rf"\b{_MONTH}[\s,-]*(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s?[\s,.-]\s*{_YEAR}", re.I),
    re.compile(rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s*(?:day\s+of\s+|of\s+|[-/. ])?\s*{_MONTH}[\s,/-]*{_YEAR}", re.I),
    re.compile(
        rf"\b(?P<dw>(?:twenty|thirty)?[\s-]?(?:{_ORDINAL_DAY}))\s+(?:day\s+of\s+|of\s+)?{_MONTH}[\s,]*(?:{_YEAR}|{_YEAR_IN_WORDS})", re.I
    ),
    re.compile(r"(?<![\w.,-])(?P<y>20\d{2})(?P<m>0[1-9]|1[0-2])(?P<d>0[1-9]|[12]\d|3[01])(?![\w.,-])"),
    re.compile(r"(?<![\d.,/])(?P<a>\d{1,2})\s?(?P<sep>[-/.])\s?(?P<b>\d{1,2})\s?(?P=sep)\s?(?P<y>[12]\d{3}|\d{2})(?![\d/])"),
]
_NAMES_A_CODE = re.compile(r"(?:\b(?:no|number|code|section|sec|article|art|paragraph|para|clause|spec|drawing|dwg|sheet|detail|item|job|phone|fax|tel|version)\b\.?|#|§)[\s:.]*$", re.I)


def _day_from_words(text: str) -> int | None:
    parts = re.findall(r"[a-z]+", text.lower())
    if not parts or parts[-1] not in ORDINALS:
        return None
    return ORDINALS[parts[-1]] + (TENS.get(parts[0], 0) if len(parts) > 1 else 0)


def find_dates(text: str, day_first: bool = False) -> list[Found]:
    """Every full date in the text. Ambiguous ones follow day_first."""
    return _read_dates(text, day_first)[0]


def impossible_date(text: str) -> str | None:
    """The first thing that is written like a date but is not in the calendar, such as "February 30, 2025"."""
    return next(iter(_read_dates(text, False)[1]), None)


def _is_part_of_a_code(text: str, m: re.Match) -> bool:
    """True for the first digits of 3-19-0088-027-2024, for "v5.1.24" and for "Section 7.3.10"."""
    sep = m.groupdict().get("sep")
    if not sep or sep == "/":
        return False
    before, after = text[max(0, m.start() - 24): m.start()], text[m.end(): m.end() + 2]
    return bool(re.search(r"[A-Za-z]$|\w-$", before) or re.match(rf"[{sep}-]\w", after)) or len(m["y"]) == 2 and bool(_NAMES_A_CODE.search(before))


def _read_dates(text: str, day_first: bool) -> tuple[list[Found], list[str]]:
    """The dates in a text, and what is written like one but names a day that does not exist."""
    found: list[Found] = []
    unreal: list[str] = []
    for pattern in DATE_PATTERNS:
        for m in pattern.finditer(text):
            if any(f.start < m.end() and m.start() < f.end for f in found) or _is_part_of_a_code(text, m):
                continue
            g = m.groupdict()
            year = int(g["y"].lstrip("’'")) if g["y"] else 2000 + (words_to_number(g["yw"]) or 0)
            year += 2000 if year < 70 else 1900 if year < 100 else 0
            if not 1900 <= year < 2100:
                continue  # a misread or mistyped year, so not a date to rely on
            if g.get("mon"):
                month = MONTHS[g["mon"][:3].lower()]
                day = _day_from_words(g["dw"]) if g.get("dw") else int(g["d"])
            elif "a" in g:
                first, second = int(g["a"]), int(g["b"])
                if first > 12 or (day_first and second <= 12):
                    day, month = first, second
                else:
                    month, day = first, second
            else:
                month, day = int(g["m"]), int(g["d"])
            try:
                found.append(Found(date(year, month, day), m.start(), m.end()))
            except (TypeError, ValueError):
                unreal.append(m.group().strip())
    return sorted(found, key=lambda f: f.start), unreal


def writes_day_first(text: str) -> bool:
    """True when the document itself shows that 03/04/2025 means the third of April."""
    if re.search(r"\bdd\s?[-/.]\s?mm\b", text, re.I):
        return True
    if re.search(r"\bmm\s?[-/.]\s?dd\b", text, re.I):
        return False
    day = month = 0
    for m in DATE_PATTERNS[-1].finditer(text):
        day += int(m["a"]) > 12 >= int(m["b"])
        month += int(m["b"]) > 12 >= int(m["a"])
    if day or month:
        return day > month
    elsewhere = len(re.findall(r"£|€|₹|\b(?:AU?|NZ)\$|\b(?:GBP|EUR|AUD|NZD|INR|Pty)\b", text))
    return elsewhere > len(re.findall(r"(?<!A)(?<!AU)(?<!NZ)\$|\bUSD\b", text))  # one price in euros does not move the job to Europe


# Days -----------------------------------------------------------------------

# "one hundred and twenty days" is one number, "five and ten days" and "one hundred and two hundred days" are two.
_JOINED = r"(?<=hundred)\s*and\s*(?!\w+\s+hundred)|(?<=thousand)\s*and\s*|[\s-]*"
_COUNT = rf"(?:\d{{1,4}}(?:\.00?(?!\d))?|(?:{_NUMBER_WORD})(?:(?:{_JOINED})(?:{_NUMBER_WORD})){{0,8}})"
DAYS = re.compile(
    rf"""
    (?P<open>\(\s*)?
    (?P<sign>(?:[-+\u2212\u2013]|\bminus\b)\s?)?
    (?P<n>\b{_COUNT})
    (?:\s*\(\s*(?P<fig>[-+]?\d{{1,4}})\s*\))?
    (?:[\s_)]*|-)
    (?P<fewer>(?:fewer|less)\s+)?(?:(?:additional|extra|more|further|added|consecutive|full)\s+)?
    (?:(?:cal[ea]nd[ea]r|working|work|business|cal\.?|wkg\.?|weather)[\s/]+(?:or\s+working\s+)?)?
    (?P<unit>days?|jours?|weeks?|wks?|CDs?\b|WDs?\b)\b
    """,
    re.X | re.I,
)


_PART_OF_MORE = re.compile(  # "$4,275.00 Days added", "1.5 weeks", "5 to 7 days", "two or three weeks" and "between 5 and 10 days"
    rf"(?:\d[.,]|[$£€₹]\s?|\d\s?/\s?)$|\d\s*(?:-|\u2013|to|or)\s*$|\b(?:{_NUMBER_WORD})\s+(?:to|or)\s*$|\bbetween\s[^.;]{{1,40}}\sand\s*$", re.I)


def find_days(text: str) -> list[Found]:
    """Every length of time given in days or weeks. Weeks come back as days.

    A range or a fraction is not one whole number of days, so it is left out.
    """
    found = []
    text = text.replace("_", " ")
    for m in DAYS.finditer(text):
        count = int(m["fig"]) if m["fig"] else int(float(m["n"])) if m["n"][0].isdigit() else words_to_number(m["n"])
        if count is None or _PART_OF_MORE.search(_ahead(text, m.start("n"))):
            continue
        if m["unit"].lower().startswith("w") and "d" not in m["unit"].lower():
            count *= 7
        sign = (m["sign"] or "").lower()
        between = sign[-1:].isspace() and re.search(r"\w\s*$", _ahead(text, m.start("sign")))  # the dash in "Days added - 14 days"
        if m["fewer"] or sign.strip() == "minus" or sign.strip() in ("-", "\u2212", "\u2013") and not between:
            count = -abs(count)
        found.append(Found(count, m.start(), m.end()))
    return found


# Change order numbers -------------------------------------------------------

_ORDER_ID = re.compile(
    r"""(?<![\w.])(?P<id>
    (?:[A-Z]{1,6}[-\s.]?){0,2}\d{1,6}                                             # "4", "PCO 014", "HC-2023"
    (?:[-.]?(?:R|Rev\.?\s?)\d{1,3}|[-.]\d{1,6}|-[A-Z]{1,4}(?=-\d)|-[A-Z]{1,2}\d{0,3}|(?<=\d)[A-Z](?!\w))*   # "-17-CO-004", "R1", "-B", "A"
    )(?![\w/%,]|[.-]\d)""",
    re.I | re.X,
)


_REVISION = re.compile(r"[\s(-]+(?P<rev>(?:R|Rev\.?|Revision)\s?(?:no\.?\s?)?\d{1,2}|Rev(?:\.|ision)?\s?[A-Z])\b\)?", re.I)
_ENDS_THE_NUMBER = re.compile(r"\W*(?:$|[^\w\s]|\d|(?:dated?|for|to|is|of|on|at|and|by|was|with|has|the|which|adds?|rev\w*|r\d)\b)", re.I)  # "TWO" but not "TWO ADDITIONAL LIGHT POLES"
_OF_SOMETHING_ELSE = re.compile(r"(?:sheet|page|item|phase|section|drawing|exhibit|room|suite|lot)\b", re.I)  # "Sheet 1 of 2" under a title
_IN_FULL = re.compile(r"^(?:contract )?(?:change (?:order|request|notice)|amendment|modification|variation(?: order)?)\b[\s.:#]*(?=\w)", re.I)


def tidy_order_number(text: str) -> str | None:
    """Normalise a change order number: "02", "CO 2", "Amendment 2" and "TWO" all become "2"."""
    text = _IN_FULL.sub("", re.sub(r"[_\s#]+", " ", text).strip(" .:-"))
    text = re.sub(r"^(?:no|nr|nbr|num|number)\b[\s.:#]*(?=\w)", "", text, flags=re.I)
    word = NUMBER_WORDS.match(text) or NUMBER_WORDS.fullmatch(text.replace("0", "o"))
    if word and _ENDS_THE_NUMBER.match(text[word.end():]):
        value = words_to_number(word.group())
        return str(value) if value else None
    m = _ORDER_ID.match(text)
    if not m or _OF_SOMETHING_ELSE.match(text) or any(f.start == 0 and f.end == m.end() for f in find_dates(text)):
        return None
    number = re.sub(r"^(?:CO|C\.O\.|C/O)(?:\s*(?:NO|NUM)\.?)?[-\s.#]*(?=\d)", "", m["id"].strip(), flags=re.I)
    revision = _REVISION.match(text[m.end():])
    return re.sub(r"^0+(?=\d)", "", number) + (f" {revision['rev']}" if revision else "")
