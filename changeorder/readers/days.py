"""Time: how many days the change adds to the contract or gives back.

Change orders mention days for many reasons. A price is good for 30 days, a crew
needs five days, an invoice is due in 45, and the contract itself runs for 240. Only
days that move the contract time count, so a figure is taken when its label or the
words around it say that something changes. The contract time before and after is
kept as well, because the checks can use it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from ..evidence import Candidate, Context, Paragraph, Reading, give_up_ranges, sentences, settle
from ..labels import answers_itself, began_above, below, clean, heading_over, under_a_caption
from ..layout import Row
from ..parse import MONTHS, find_dates, find_days, find_money
from ..wording import any_of, fold, options, ticked
from .amount import LESS_OF_IT, column_text, table_columns
from .order_number import about_another_order

_TIME = re.compile(
    r"\b(?:contract time|contract duration|time for completion|time|completion|complete by|schedule|finish(?:es)?|duration|extension|extended|prolongation|days added|"
    r"calendar days?|working days?|job|end date|programme|program|handover|turnover)\b")
_LONGER = re.compile(r"\b(?:increas\w+|extend\w*|extension|extra|add|adds|added|additional|more|later|goes out|moves? out|stretch\w*|longer|pushe?[sd]?|needs? (?:another|an extra)|\+)\b|\+ ?\d")
_SHORTER = re.compile(
    r"\b(?:decreas\w+|reduc\w+|shorten\w*|shorter|fewer|less|sooner|earlier(?= than\b| ?[,;)]| \d|\W*$)|saves?|off the|deduct\w*|gives? back|given back|days? back|brought forward|mov(?:es?|ed|ing) up|"
    r"pull(?:s|ed|ing)? in|ahead of|credit|accelerat\w+)\b"
    r"|\b(?:days?|weeks?|time|schedule) (?:(?:to|will|shall|is|are|was|were|be|been|has|have|hereby) )*(?:taken (?:off|out)|removed|deleted|subtracted|saved|cut|dropped|credited)\b"
    r"|\b(?:takes?|cuts?|removes?|drops?|trims?) \d+ (?:\w+ )?(?:days?|weeks?) (?:out of|off|from) (?:the |our |your )?(?:contract|schedule|completion|project|job|programme|time)\b")
_NOT_CONTRACT = re.compile(
    r"\b(?:good for|good until|holds?|valid|firm|within|net \d+|notice|per day|per week|ago|ahead|respon\w+|answer|quote\w*|price is (?:good|firm|held)|ships?|shipped|shipping|deliver\w*|"
    r"lead time|took|rental|rent|look ahead|warranty|hours|invoice|payment|paid|injur\w+|so far|to date|previous(?:ly)?|prior changes|copies|receipt|after receiving|of the date|"
    r"crew|men|finishers|laborers|shift|lost days ran|insurance)\b")
_SAME = any_of(
    r"\bno (?:change(?! (?:orders?|requests?|no)\b)|added|additional|extra|impact|effect)\b(?:(?: \w+){0,3} (?:time|days?|schedule|completion|duration))?", r"\bunchanged\b", r"\b(?:not|nt|n't) (?:change|move|affect\w*|moved|changed|impact\w*)\b",
    r"\bnot be (?:granted|allowed|given|due) any (?:additional |extra |more |added )?(?:contract )?(?:time|days)\b", r"\bcompletion date (?:remains|stays|is still)\b",
    r"\bno (?:days|(?:time |schedule )?(?:extensions?|impact|effect|delay)|more time|time added)\b(?! (?:yet|costs?|claims?|damages|charges?)\b)", r"\bsame as before\b", r"\b(?:stays?|remains?) (?:the same|at|as)\b", r"\bnone\b", r"\? no\b", r"\bnot affected\b", r"\bnone of this moves\b", r"\bzero\b", r"\bnil\b")
_ABOUT_TIME = re.compile(
    r"\b(?:contract time|time|schedule|programme|program|completion(?: date)?|(?:to )?complete (?:by|date|the work)|finish(?: date)?|end date|handover|duration|extension|days)\b")
_TIME_HEADING = re.compile(r"^(?:\w+ ){0,4}(?:/ )?(?:contract |agreement )?(?:times?|days|schedule|programme|program|duration|completion|working days|calendar days)(?: \w+){0,2}$")
_OPEN = re.compile(
    r"\b(?:tbd|to be determined|not (?:yet )?known|to be worked out|will see|worked out with|no idea|not put a figure|can not (?:say|tell)|no days yet|pending|later|separately)\b")

_UNIT = r"(?:times?|days?|schedule|programme|program|duration|extension|completion|weeks)"
_CHANGE = r"(?:chang\w*|increas\w*|decreas\w*|adjust\w*|add\w*|extra|extend\w*|extension|impact|effect|net|this|requested|granted|allowed|approved|proposed|needed|required|claimed|asked for|lost|delay|given back|taken off|how many)"
_LABEL = re.compile(
    rf"^(?=.*\b{_UNIT}\b)(?=.*(?:\b{_CHANGE}\b|\+)).{{1,64}}$|^(?:adjustment for this change|net ?increase ?/? ?decrease)$"
    rf"|^(?:total |net )?(?:contract |subcontract )?(?:calendar |working )?{_UNIT}\b.{{0,45}}$")
_STANDING_LABEL = re.compile(r"\b(?:contract|agreement|duration|completion|programme)\b|^(?:total )?(?:(?:calendar|working) )?days\b")
_BY_THIS = re.compile(r"^(?:(?:added|granted|given|allowed|removed|taken off|change|increase|decrease)\b.{0,12}\b)?this (?:change|order|notice|revision|co)\b.{0,20}$")
_OTHER_LABEL = re.compile(
    r"\b(?:prior|previous|earlier|at award|at signing|in the (?:contract|agreement|subcontract)|original|so far|to date|before|after|new|revised|current|start|date of|signed|was|now|total contract|with all approved|including|incorporating|through)\b"
    r"|^with this\b|\b(?:used|elapsed|remaining|left|behind)\b|\bwarranty\b|\bliquidated\b|\brespon\w+|\bvalid\b|\blead time\b|\bnotice to\b|\bdeliver\w*|\bpayment\b|\bpremium\b|\bover ?time\b|\bduration of (?:the |this )?work\b|\btime to (?:do|perform|finish)\b")
_ONE = re.compile(r"\b(?:add(?:s|ed)?|needs?|takes|extra|plus|another|by|gets?|gives?)\s+(?:an?\s+|another\s+|one\s+)(?:more\s+|extra\s+|full\s+)?(day|week)\b", re.I)
_ARE_GRANTED = re.compile(r"^\W*(?:(?:are|is|was|were|will be|shall be|have been|has been|hereby) )+(?:granted|allowed|added|approved|given)\b")
_MOVED_BY = re.compile(r"\btime (?:\w+ ){1,3}?(?:increased|decreased|extended|changed|reduced|adjusted|shortened)\b(?: \w+){0,3}\W*$")
_ORDER = r"change order|contract modification|modification|amendment|co|cor|pco"
_WORK_TAKES = re.compile(r"\b(?:installation|fabrication|delivery|it|this|work|job|crew|curing|which) (?:itself )?(?:takes?|lasts?|will take|should take)\W*$")  # how long the work is, not what it adds
LONG_FOR_A_CHANGE = 60  # "Contract time: 240 days" is how long the contract runs, "Contract time: 5 days" is what the change adds


def direction(words: str) -> int:
    """Which way folded words say that the time goes: 1 longer, minus 1 shorter, 0 when they do not say."""
    return bool(_LONGER.search(words)) - bool(_SHORTER.search(words))


def is_about_time(words: str) -> bool:
    return bool(_ABOUT_TIME.search(words))


def says_no_change(words: str) -> bool:
    """True when folded words say that the contract time stays as it is."""
    return is_about_time(words) and bool(_SAME.search(words)) and not _OPEN.search(words)


@dataclass
class Timeline:
    """The contract time around the change, as far as the document prints it."""

    before: int | None = None         # days in the contract before this change
    after: int | None = None          # and after it
    moved: int | None = None          # days between the completion date before and after
    row: int = 0
    since_award: bool = False         # moved is counted from the original date, so earlier changes may be in it


def read_days(context: Context, own_number: str | None = None) -> tuple[Reading, Timeline]:
    """Days added to the contract, and what the document says about the time before and after."""
    candidates = _from_labels(context, own_number) + _from_sentences(context, own_number) + _from_tables(context, own_number)
    give_up_ranges(candidates, find_days)
    line, captions = _timeline(context, own_number), _under_captions(context)
    if "this" in captions:
        candidates.append(context.candidate(captions["this"][0], 3.0, "label", captions["this"][1]))
    if "before" in captions and "after" in captions:
        line.before, line.after, line.row = captions["before"][0], *captions["after"]
    if not any(c.value is not None for c in candidates):
        if line.before is not None and line.after is not None:
            candidates.append(context.candidate(line.after - line.before, 1.8, "worked out", line.row))
        elif line.moved is not None:
            candidates.append(context.candidate(line.moved, 1.6, "worked out", line.row))
    return settle(context, candidates), line


# Forms ------------------------------------------------------------------------

def _from_labels(context: Context, own_number: str | None) -> list[Candidate]:
    """Forms: "Time added: 3 weeks", "DAYS ADDED  4", or a time label with nothing after it."""
    found = []
    rows = context.rows
    for i, row in enumerate(rows):
        for k, cell in enumerate(row.cells):
            label, answer, text = _label_and_answer(row, k)
            if k and re.fullmatch(r"\W*\d{1,4}\W*(?:(?:calendar|working) )?days?\W*", text) and _LABEL.match(fold(ticked(row.cells[k - 1].text)).text.strip(" .:")):
                continue  # the answer to the cell on its left
            label = re.sub(r"^\(?\w{1,2}[.)]\s+", "", label)
            words = LESS_OF_IT.sub("work", fold(f"{began_above(rows, i, cell)} {label}").text.strip(" ."))
            counted = find_days(answer) or find_days(text)
            by_this = _BY_THIS.match(words) and (counted or re.fullmatch(r"[-+(]?\s*\d{1,3}\s*\)?", answer) and _under_time_heading(rows, i, cell, row.cells[-1].x1))
            if re.search(rf"\b(?:{_ORDER})$|\bno$", words) and not re.search(rf"\bthis (?:{_ORDER})$", words) and re.fullmatch(r"\d{1,4}", answer):
                continue  # "TIME EXTENSION CHANGE ORDER   4" and "Time Ext. #:   3", but not "Days added by this change order:   5"
            if not (_LABEL.match(words) or by_this) or _OTHER_LABEL.search(words) or about_another_order(words, own_number) or find_money(f"{text} {answer}") or _BARE_PRICE.search(f"{text} {answer}"):
                continue
            if not answer and counted and _NOT_CONTRACT.search(words):
                continue  # "This price is good for 30 days"
            if not answer and counted and not re.search(rf"\b(?:{_UNIT}|longer|later|sooner)\b", fold(f"{text[:counted[0].start]} {text[counted[0].end:]}").text):
                continue  # "Two carpenters worked 3 days on the additional framing" is a sentence and no label
            if not counted and (not answer or len(row.cells) > 1 and not _ANSWERS.search(fold(answer).text)) and not _is_over_stages(rows, i):
                under = "" if _IS_A_SENTENCE.search(label) else below(rows, i, k)
                answer = "" if answers_itself(under) else ticked(under) or answer  # nothing beside it, or only the heading of the next column
                counted = [] if re.search(r"\b(?:was|now)\b", fold(answer).text) else find_days(answer)
            said = fold(answer).text
            quote = row.text if answer in clean(row.text) else f"{row.text} {answer}"
            better = 0.5 * bool(re.search(r"\b(?:approved|granted)\b", words))  # what was granted counts, not what was asked for
            shorter = bool(_SHORTER.search(f"{words} {said}")) and not _LONGER.search(f"{words} {said}")
            if said and re.match(r"(?:no\b(?! (?:more|later|less) than)|none|nil|n / a|not? change|unchanged|zero|same)", said):
                found.append(context.candidate(0, 2.9, "label", i, quote))
            elif counted and not find_dates(answer):
                value = counted[0].value
                if not re.search(rf"\b{_CHANGE}\b|\+", f"{words} {said}") and (_STANDING_LABEL.search(words) and abs(value) >= LONG_FOR_A_CHANGE or _NOT_CONTRACT.search(said)):
                    continue
                if value > 0 and (shorter or re.match(r"\(\s*\d+\s*\)", answer) and not re.search(r"\bext\w+|\bincreas\w+|\bby$", words)):
                    value = -value
                found.append(context.candidate(value, 3.0 + better, "label", i, quote))
            elif re.fullmatch(r"[-+(]?\s*0*\d{1,3}\s*\)?", answer) and (by_this or re.search(r"day|time|decrease|schedule", words)):
                value = int(re.sub(r"\D", "", answer))
                if value >= LONG_FOR_A_CHANGE and _STANDING_LABEL.search(words) and not re.search(rf"\b{_CHANGE}\b|\+", words):
                    continue
                found.append(context.candidate(-value if shorter or re.match(r"[-(]", answer) else value, 2.9 + better, "label", i, quote))
            elif said and _OPEN.search(said):
                found.append(context.candidate(None, 2.9, "open", i, quote))
            elif not re.search(r"[a-z0-9]", said) and re.search(r"day|time|duration|schedule", words) and "date" not in words:
                found.append(context.candidate(None, 2.4, "blank", i))
    return found


# A figure with cents and without a currency sign: "Crane, 1 extra day   1,250.00".
_BARE_PRICE = re.compile(r"(?<![\d.,])\d[\d.,]*[.,]\d\d(?![\d%]|[.,]\d|\s*(?:cal|work|bus|day|week|wk))", re.I)


_IS_A_SENTENCE = re.compile(r"\b(?:is|are|was|were|will|shall|has|have|not|no)\b.*[a-z]\.\s*$", re.I | re.S)  # "The contract time is increased." is no heading
_ANSWERS = re.compile(r"\d|\b(?:no|not|none|nil|zero|same|unchanged|tbd|to be|n ?/ ?a|pending|yes|days?|weeks?)\b")
_THIS_CHANGE = re.compile(r"\bthis (?:\w+ )?(?:change|order|agreement|modification|request|amendment|variation|co)\b")


def _is_over_stages(rows: list, i: int) -> bool:
    """True for the headings of a table with a line for the contract before the change, one for the change and one for after."""
    under = [fold(r.cells[0].text).text for r in rows[i + 1: i + 6] if r.page == rows[i].page and len(r.cells) >= 2]
    return bool(under) and bool(_OTHER_LABEL.search(under[0])) and any(_THIS_CHANGE.search(words) for words in under)


def _with_its_sign(text: str) -> str:
    """The text without ruled lines and dots around it, but with the minus of a number: "- 3", and "3-" on a print from an old system."""
    kept = clean(text)
    return f"-{kept}" if kept[:1].isdigit() and re.match(r"[\s_.:]*(?:[-\u2212\u2013]\s?\d|\d+-\W*$)", text) else kept


def _label_and_answer(row, k: int) -> tuple[str, str, str]:
    """Label and answer from one cell, or from a cell and what stands to the right of it."""
    text = ticked(row.cells[k].text)
    label, _, inline = text.partition(":")
    if not inline:
        dash = re.match(r"(?P<label>[A-Za-z][^\d]*?)(?:\s+[-\u2013\u2014]\s+|\s*\.{3,}\s*)(?P<answer>\S.*)$", text)  # "Days added - 4", "Days added ..... 4"
        label, inline = (dash["label"], dash["answer"]) if dash else (label, "")
    beside = []
    for cell in row.cells[k + 1:]:
        if answers_itself(cell.text):
            break  # "Days added:          Warranty: 365 days"
        beside.append(cell.text)
    return label, _with_its_sign(inline) or _with_its_sign(ticked(" ".join(beside))), text


def _under_time_heading(rows: list, i: int, cell=None, right: float = 0) -> bool:
    """True when the nearest heading above says that this part of the form is about time. It can stand over a label or over the figure on its right."""
    for row in reversed(rows[max(0, i - 6): i]):
        for over in row.cells if cell or len(row.cells) == 1 or re.fullmatch(r"\W*\w{1,2}[.)]?", row.cells[0].text) else []:
            words = fold(re.sub(r"^\W*(?:part \w+|\d{1,2}[.)]?)\s+|\s*\([^)]*\)", "", over.text, flags=re.I)).text.strip(" .:")  # "3. Contract time (days)"
            near = cell is None or over.x0 <= max(cell.x1, right) and over.x1 >= cell.x0 - 40
            if near and not re.search(r"\d", words) and _TIME_HEADING.match(words) and not _IS_A_SENTENCE.search(over.text):
                return True
        if cell is None:
            return False  # a sentence only belongs to the heading right above it
    return False


# Sentences --------------------------------------------------------------------

_COMPLETE = re.compile(r"[A-Z][^:]{2,60}: ?[-+(]?\s?\d{1,4}\)? ?(?:(?:calendar|working|business) )?(?:days?|weeks?)\W*", re.I)


def _texts(rows: list[Row], part: Paragraph) -> list[str]:
    """The text of a paragraph. "Contract time before this change: 210 days" stands alone in it and does not run on into the next line."""
    text = part.text
    for row in rows[part.first: part.last + 1]:
        line = re.sub(r"\s+", " ", row.text).strip()
        if _COMPLETE.fullmatch(line):
            text = text.replace(line, f"\n{line}\n", 1)
    return [t.strip() for t in text.split("\n") if t.strip()]


def _from_sentences(context: Context, own_number: str | None) -> list[Candidate]:
    found = []
    for part in context.paragraphs:
        headed = _under_time_heading(context.rows, part.first)
        cells = [c.text for c in context.rows[part.first].cells] if part.first == part.last else []  # with their boxes
        own = any(answers_itself(text) for text in cells[1:]) or sum(len(options(text)[1]) >= 2 for text in cells) >= 2  # "Days added:          Warranty: 365 days"
        for sentence in (s for text in ([ticked(c) for c in cells] if own else _texts(context.rows, part)) for s in sentences(text)):
            words = fold(sentence).text
            about_time = headed or bool(_ABOUT_TIME.search(words)) or "none of this moves" in words
            same = [words[max(0, m.start() - 70): m.end() + 60] for m in _SAME.finditer(words)]
            if about_time and same and not re.search(r"so far|previous|terms|provisions|conditions|budget|allowance|damages", words):
                if (headed or any(_ABOUT_TIME.search(near) for near in same)) and not re.match(r".{0,20}\btime added\b.*\d", words):
                    found.append(context.candidate(0, 2.4, "wording", part.first, sentence))
            elif about_time and _OPEN.search(words) and re.search(r"\b(?:time|days|delay|schedule)\b", words):
                found.append(context.candidate(None, 2.2, "open", part.first, sentence))
            mentions = [(d.value, d.start, d.end) for d in find_days(sentence)]
            in_words = [(7 if m[1].lower() == "week" else 1, m.start(), m.end()) for m in _ONE.finditer(sentence)]
            mentions = mentions or in_words
            start = 0
            for value, begin, end in mentions:
                before, after = (LESS_OF_IT.sub("work", fold(beside).text) for beside in (sentence[start:begin], sentence[end:end + 60]))
                start = end
                counted = fold(sentence[begin:end]).text
                near = f"{before[-70:]} {counted} {after}"
                moved_by = _MOVED_BY.search(before) or _ARE_GRANTED.search(after)  # "The Contract Time will be increased by", "17 days are granted"
                by = bool(re.search(r"\b(?:needs?|asks?|stretch\w*|saves?|adds?|by|extended|gets?|puts?|gives?)\b[^.]{0,20}$", before))
                score = 2.9 if moved_by else (
                    1.2 * bool(headed or _TIME.search(near)) + 0.5 * (mentions is in_words) + 1.0 * bool(_LONGER.search(near) or _SHORTER.search(near))
                    + 0.4 * bool(re.search(r"calendar|working|extra|additional|more", counted)) + 0.5 * by
                    + 0.6 * bool(re.search(r"\b(?:less|minus|plus)\W*$", before)) - 1.2 * bool(re.search(r"\b(?:was|is now|are now|now)\W*$", before))
                    - 1.6 * bool(_NOT_CONTRACT.search(near) or _WORK_TAKES.search(before) and not re.search(r"\b(?:more|extra|additional|longer|off)\b", f"{counted} {after[:14]}")) - 1.5 * bool(find_money(sentence[begin:end + 40]) or _BARE_PRICE.search(sentence[end:end + 40]))
                )
                alone = not re.search(r"[a-z]{3}", before + after)  # nothing but "5 working days", under a heading or beside the price
                changes = moved_by or headed or alone or by or mentions is in_words or _LONGER.search(near) or _SHORTER.search(near)
                if score < 1.4 or about_another_order(before, own_number, after) or not changes and abs(value) >= LONG_FOR_A_CHANGE:
                    continue
                if value > 0 and _SHORTER.search(near) and not re.search(r"increas\w+ ?/ ?decreas|\badd", near) and not _LONGER.search(f"{before[-40:]} {counted}"):
                    value = -value
                found.append(context.candidate(value, score if moved_by else min(score, 2.7), "label" if moved_by else "wording", part.first, sentence))
    return found


# Tables -----------------------------------------------------------------------

def _from_tables(context: Context, own_number: str | None) -> list[Candidate]:
    """A row of days under the same headings as the money, or a column of days."""
    found = []
    rows = context.rows
    for i, row in enumerate(rows):
        if len(row.cells) < 2 or len(row.cells) == 2 and not _is_over_stages(rows, i):
            continue
        this = [k for role, k in table_columns(rows, i, own_number) if role == "this"]
        by_day = [k for k, c in enumerate(row.cells) if re.fullmatch(r"(?:change in |added |additional )?(?:days?|weeks?|calendar days|working days)(?: added)?", fold(c.text).text)]
        for j in range(i + 1, min(i + 8, len(rows))):
            if rows[j].page != row.page:
                break
            label = fold(rows[j].cells[0].text).text
            if this and re.search(r"\bdays\b|\btime\b", label):
                number = re.fullmatch(r"([-(]?)\s*(\d{1,3})\s*\)?", column_text(rows, i, this[0], j))
                if number:
                    found.append(context.candidate(-int(number[2]) if number[1] else int(number[2]), 3.0, "label", j))
            mine = _THIS_CHANGE.search(label) and not _OTHER_LABEL.search(label) if _is_over_stages(rows, i) else j == i + 1
            for k in by_day if mine and context.part_of(i).kind != "log" else []:
                number = re.fullmatch(r"([-(+]?)\s*(\d{1,3})\s*\)?", column_text(rows, i, k, j))
                if number:
                    days = int(number[2]) * (7 if "week" in row.cells[k].text.lower() else 1)
                    found.append(context.candidate(-days if number[1] in ("-", "(") else days, 2.6, "label", j))
    return found


# "Increase of this Change Order:" says nothing about time. The heading of its column does, and the
# days stand below it as "Substantial Completion: 18 days".
_CAPTIONS = [
    ("this", re.compile(r"^(?:net )?(?:(?P<down>decrease)|increase|change|adjustment)(?: (?:of|in|by|from|due to|with))? this (?:change|order|modification|request|co)\b")),
    ("before", re.compile(r"\b(?:prior to|before) this (?:change|order|modification|request|co)\b")),
    ("after", re.compile(r"\b(?:incorporating|including|with|after)\b.*\b(?:this|all approved) (?:change|order|modification|request|co)")),
]


def _under_captions(context: Context) -> dict[str, tuple[int, int]]:
    """Days before the change, added by it and after it, each with its row."""
    rows, found = context.rows, {}
    for i, row in enumerate(rows):
        for k, cell in enumerate(row.cells):
            words = fold(cell.text).text.strip(" .:")
            role, m = next(((role, m) for role, pattern in _CAPTIONS for m in [pattern.search(words)] if m), (None, None))
            if role is None or context.weight[i] < 0 or not (re.search(rf"\b{_UNIT}\b", words) or _TIME_HEADING.match(heading_over(rows, i, cell))):
                continue
            for _, text in under_a_caption(rows, i, k):
                if not re.search(r"(?i)completion|payment", text):
                    continue  # the figure of the column beside it
                days = re.search(r":\s*(\(?-?\d{1,4}\)?)(?:\s*(?:calendar |working )?days?)?\s*$", text)
                if days:
                    value = int(re.sub(r"\D", "", days[1]))
                    found.setdefault(role, (-value if m.groupdict().get("down") or re.search(r"[-(]", days[1]) else value, i))
                    break
    return found


# The time before and after ----------------------------------------------------

_FINISH = re.compile(r"\b(?:completion|complete|finish|end date|handover|schedule|contract time)\b")
_MONTH_AND_DAY = re.compile(rf"\b({'|'.join(MONTHS)})[a-z]*\.? (\d{{1,2}})\b(?!,? ?\d)", re.I)

_AWARDED = re.compile(r"\b(?:original|initial|at award|as (?:bid|let|signed))\b")
_EARLIER = re.compile(r"\b(?:previous|previously|prior|earlier|other)\b.*\b(?:changes?|orders?|cos?|extensions?|modifications?|amendments?)\b")
_BEFORE = re.compile(r"\b(?:before|prior to|was|current|present|old|previous)\b")
_AFTER = re.compile(r"\b(?:new|revised|adjusted|after|is now|becomes|now|(?:with|including) this)\b")


def _timeline(context: Context, own_number: str | None) -> Timeline:
    line = Timeline()
    awarded = earlier = None
    for i, row in enumerate(context.rows):
        if context.weight[i] < -0.5:
            continue
        for k in range(len(row.cells)):
            label, answer, _ = _label_and_answer(row, k)
            words, counted = fold(label).text, find_days(answer)
            if not counted and re.fullmatch(r"\d{1,4}", answer) and re.search(r"\bdays\b", words):
                counted = [d for d in find_days(f"{answer} days")]
            if not counted or not re.search(rf"\b{_UNIT}\b", words) or find_dates(answer) or len(words.split()) > 12:
                continue
            days = counted[0].value
            if re.search(r"\b(?:before|prior to) this\b", words):
                line.before = days
            elif _EARLIER.search(words):
                earlier = days
            elif _AFTER.search(words):
                line.after, line.row = days, i
            elif _AWARDED.search(words):
                awarded = days
            elif re.search(r"\b(?:current|present|existing)\b", words):
                line.before = days
    if line.before is None and awarded is not None:
        line.before = awarded + (earlier or 0)
        if earlier is None and own_number != "1":
            line.before = None  # there may have been changes in between that the page does not mention
    old, original, new, row = _completion_dates(context)
    if new and not old and original:
        old, line.since_award = original + timedelta(days=earlier or 0), earlier is None and own_number != "1"
    if old and new:
        line.moved, line.row = (new - old).days, row if line.after is None else line.row
    return line


def _completion_dates(context: Context) -> tuple[date | None, date | None, date | None, int]:
    """The completion date before the change, the original one and the new one, and the row of the last."""
    old = original = new = None
    plain: list[date] = []  # "Completion date: June 1, 2025", which is the old one when there is a new one as well
    where = 0
    topic = 0  # how many more lines a heading such as "Completion" speaks for
    for part in context.paragraphs:
        cells = context.rows[part.first].cells
        dates = _dates_in_columns(context, part.first)
        if dates:
            return dates[0], None, dates[1], part.first
        text = part.text if len(cells) != 2 or not _dates(cells[1].text, context) else ticked(context.rows[part.first].text)
        words = fold(text).text
        topic = 3 if _FINISH.search(words) else topic - 1
        if topic <= 0 or context.weight[part.first] < -0.5:
            continue
        said = sentences(text)
        about = [s for s in said if _FINISH.search(fold(s).text)]
        about += [f"{s} {after}" for s, after in zip(said, said[1:]) if s in about and re.search(r"\b(?:now|new|becomes)\b", after)]
        dates = next((d for d in (_dates(s, context) for s in about) if len(d) == 2), None)
        if dates is None:
            dates = _dates(text, context) if len(words.split()) < 12 else []
        if len(dates) == 2 and re.search(r"\b(?:from|was|instead of|becomes|now|a / to|moves?)\b", words):
            first, second = dates
            if re.search(r"\binstead of\b", words):
                first, second = second, first
            return first, None, second, part.first
        if not dates and part.first == part.last:
            dates = _dates(below(context.rows, part.first, 0), context)
        if len(dates) == 1:
            if _AWARDED.search(words):
                original = original or dates[0]
            elif _AFTER.search(words):
                new, where = new or dates[0], part.first
            elif _BEFORE.search(words):
                old = old or dates[0]
            elif re.search(r"\bcompletion\b", words) and len(words.split()) < 10:
                plain.append(dates[0])
    if new and not old and not original and len(set(plain)) == 1 and plain[0] != new:
        old = plain[0]
    return old, original, new, where


def _dates_in_columns(context: Context, i: int) -> tuple[date, date] | None:
    """The dates under "Completion was" and "Completion is"."""
    rows, found = context.rows, {}
    if len(rows[i].cells) < 2 or i + 1 >= len(rows) or context.weight[i] < -0.5:
        return None
    for k, cell in enumerate(rows[i].cells):
        words = fold(cell.text).text
        if not _FINISH.search(words) or find_dates(cell.text):
            continue
        side = "new" if _AFTER.search(words) or re.search(r"\bis$", words) else "old" if _BEFORE.search(words) or _AWARDED.search(words) else ""
        under = _dates(column_text(rows, i, k, i + 1), context)
        if side and len(under) == 1:
            found.setdefault(side, under[0])
    return (found["old"], found["new"]) if len(found) == 2 else None


def _dates(text: str, context: Context) -> list[date]:
    """Dates in the text. "From April 14 to April 28" counts too, as two days of the same year."""
    found = [d.value for d in find_dates(text, context.day_first)]
    if found:
        return found
    pair = _MONTH_AND_DAY.findall(text)
    try:
        days = [date(2023, MONTHS[month[:3].lower()], int(day)) for month, day in pair] if len(pair) == 2 else []
    except ValueError:
        return []
    if days and (days[0] - days[1]).days > 180:
        days[1] = days[1].replace(year=2024)  # "from December 20 to January 5"
    return days
