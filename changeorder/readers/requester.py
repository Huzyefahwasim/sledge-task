"""Who asked for the change.

The answer stands behind a caption such as "Requested by", or in a sentence such as "this
change was requested by the City of Harlow". A letter or an email can leave it to the
reader: "you asked us to" points to the person addressed, "we propose to" to the writer.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import islice, takewhile

from ..evidence import Candidate, Context, Reading, same_words, sentences, settle
from ..fields import JOB_TITLE
from ..labels import LABELS, Hit, below, find, is_header, is_label, opens_with_label
from ..layout import Cell, Row
from ..parse import find_dates
from ..sections import WEIGHTS, Section, tidy_sender
from ..wording import fold, options
from .messages import change_message
from .names import NAME, OFFICE, PARTY, PARTY_ONLY, ROLE, SHORT, WORD, as_name, calm, is_person, is_proper, names_nobody
from .other_orders import about_others, bare


def read_requester(context: Context, own_number: str | None = None) -> Reading:
    candidates = [*_from_captions(context), *_from_sentences(context, own_number), *_from_notes(context)]
    candidates += _from_a_letter(context, any(c.basis == "wording" for c in candidates))
    others = about_others(context, bare(own_number))
    candidates = [c for c in candidates if c.row not in others]
    _name_the_parties(context.rows, candidates)
    return settle(context, candidates, same_words)


# Captions -----------------------------------------------------------------------

_CAPTION = re.compile("|".join(f"(?:{pattern})" for pattern, score in LABELS["requested_by"] if score >= 2.5))
_SAID = re.compile(r"[^:]*\b(?:is|are|was|were|be|been|as|when|where)\b[^:]* by\b(?!\s*:)", re.I)  # "This change was requested by the Owner"


def _is_caption(folded: str) -> bool:
    """True for words that are nothing but a caption of this field, such as "changes requested by (name)"."""
    return bool(_CAPTION.fullmatch(folded.strip(" .:?")))


def _from_captions(context: Context) -> Iterator[Candidate]:
    rows = _whole_captions(context.rows)
    running = frozenset(i for i in context.running if not _is_caption(fold(rows[i].text).text))
    not_ticked = _not_ticked(rows)
    asking: dict[int, bool] = {}
    for hit in find(rows, "requested_by", lambda text: as_name(text) is not None, running):
        if hit.score < 2:  # a FROM line only counts on something that asks for a change
            part = context.part_of(hit.row)
            if not hit.text or not re.match(r"(?i)\W*from\s*(?::|$)", hit.label):
                continue
            if part.start not in asking:
                asking[part.start] = _is_a_request(context, part)
            if not asking[part.start]:
                continue
            hit.score = 2.3
        if hit.where == "same" and _is_no_field(rows, hit, context.running) or (hit.row, hit.label) in not_ticked:
            continue
        text = _answer(rows, hit)
        quote = hit.quote if text == hit.text else f"{hit.label} {text}".strip()
        yield context.candidate(as_name(text) if text else None, hit.score, "label" if text else "blank", hit.row, quote)


def _is_no_field(rows: list[Row], hit: Hit, running: frozenset[int]) -> bool:
    """True for a sentence, which is left to _from_sentences, and for "Days requested by Contractor   5"."""
    said = _SAID.match(hit.label[:200])
    if said or ":" in hit.label:
        return bool(said)
    cells = rows[hit.row].cells
    if len(cells) > 1:
        return bool(PARTY_ONLY.fullmatch(hit.text) and hit.cell + 1 < len(cells) and re.fullmatch(r"[$(]*\d[\d,.]*\)?(?: (?:\w+ )?days?)?", cells[hit.cell + 1].text))
    return bool(re.search(r"[a-z\d)]\.\s*$", hit.label)) or hit.row + 1 in running and rows[hit.row + 1].text[:1].islower()


def _whole_captions(rows: list[Row]) -> list[Row]:
    """The rows, with "REQUEST RECEIVED" over "FROM:" put together to one caption on the first of the two lines."""
    rows = list(rows)
    for i, (upper, lower) in enumerate(zip(rows, rows[1:])):
        if upper.page != lower.page or len(upper.cells) > 12 or lower.top - upper.bottom > 0.9 * max(upper.bottom - upper.top, 0.9):
            continue
        for k, cell in enumerate(upper.cells):
            n = next((n for n, c in enumerate(lower.cells) if abs(c.x0 - cell.x0) < 2), None)
            if n is None or len(cell.text) > 40 or cell.text.rstrip().endswith((":", "?")):
                continue
            words = [fold(cell.text).text, fold(lower.cells[n].text[:40]).text]
            if _is_caption(" ".join(words)) and not any(map(_is_caption, words)):
                rows[i] = Row([*upper.cells[:k], Cell(cell.words + lower.cells[n].words), *upper.cells[k + 1:]], upper.page, upper.top, upper.bottom)
                rows[i + 1] = Row([c for c in lower.cells if c is not lower.cells[n]], lower.page, lower.top, lower.bottom)
                break
    return rows


def _answer(rows: list[Row], hit: Hit) -> str:
    """The text that answers a caption, or "" when its place is empty."""
    if hit.where == "above":
        return hit.text
    if hit.where != "same" and _is_left_out(rows[hit.row].cells[hit.cell: hit.cell + 2]):
        return ""
    picked = _ticked(_boxes(rows, hit))
    if picked is not None:
        return picked or _in_the_block(rows, hit)
    if hit.where == "same":
        before = rows[hit.row].cells[hit.cell].text.rpartition(hit.text)[0]
        return "" if ROLE.fullmatch(hit.text) and re.search(r"_{3,}\W*$", before) else hit.text  # "Requested by: ____________ Owner"
    beside = _beside(rows, hit)
    return _in_the_block(rows, hit) or _from_below(rows, hit) if beside is None else beside


def _is_left_out(cells: list[Cell]) -> bool:
    """True for "Requested by: (none)", while "Requested by: (print name)" has its answer below."""
    behind = [re.search(r"(?::|\bby)\s*\(([^()]*)\)\W*$", cells[0].text, re.I), *(re.fullmatch(r"\(([^()]*)\)", c.text) for c in cells[1:])]
    return any(m and names_nobody(m[1]) for m in behind)


def _beside(rows: list[Row], hit: Hit) -> str | None:
    """The answer on the right of a caption, and None when it can only stand below.

    find() takes a role for a caption of its own, so "Requested by:   Owner   Days: 3" is looked at here.
    """
    cells = rows[hit.row].cells[: hit.cell + 12]
    text = cells[hit.cell + 1].text if hit.cell + 1 < len(cells) else ""
    in_pairs = len(cells) >= 4 and len(cells) % 2 == 0 and all(is_label(c.text) for c in cells[::2]) and not all(is_label(c.text) for c in cells[1::2])
    if cells[hit.cell].text.rstrip().endswith(":") or in_pairs and hit.cell % 2 == 0:
        if ROLE.fullmatch(text):
            if not _heads_a_column(rows, hit.row, hit.cell + 1):
                return text
            return "" if hit.where == "right" else hit.text
        if hit.where != "right" and not is_label(text) and not opens_with_label(text) and as_name(text):
            return text
    return hit.text if hit.where == "right" else None


_BOX = re.compile(r"[\[(]\s*[xX]?\s*[\])]")


def _boxes(rows: list[Row], hit: Hit) -> list[str]:
    """The cells with the boxes of a caption: behind it in its own cell, on its right, and in the lines below."""
    row = rows[hit.row]
    own, *beside = row.cells[hit.cell: hit.cell + 12]
    beside = list(takewhile(lambda c: not re.match(r"[^\[(]*:", c.text), beside))  # "Status: [X] Approved" is the next field
    first = _BOX.search(own.text)
    if first:
        asked = re.sub(r"\([^)]*\)", "", own.text[: first.start()].partition(":")[0])
        found = [own, *beside] if _is_caption(fold(asked).text) else []  # not in "Reason: [X] Requested by Owner"
    elif hit.where != "same" and beside and (_BOX.search(beside[0].text) or len(beside) > 1 and _BOX.fullmatch(beside[1].text)):
        found = beside
    else:
        found = []
    if not found and (first or hit.where in ("same", "right")):
        return []  # the caption has its answer already
    edges = [w.x0 for c in found for w in c.words if w.text[0] in "[("]
    right = row.cells[hit.cell + 1].x0 if hit.cell + 1 < len(row.cells) else float("inf")
    for lower in rows[hit.row + 1: hit.row + 9]:
        under = [c for c in lower.cells if own.x0 - 2 < c.x0 < (edges[-1] + 2 if edges else right)]
        if not under or lower.page != row.page or not all(_BOX.match(c.text) for c in under):
            break
        found += [c for c in under if not edges or any(abs(c.x0 - x) < 2 for x in edges)]
    return [c.text for c in found]


def _not_ticked(rows: list[Row]) -> set[tuple[int, str]]:
    """Row and text of what stands behind an empty box in a cell of its own, such as "[ ]   Change proposed by Contractor"."""
    return {(i, words.text) for i, row in enumerate(rows) for box, words in zip(row.cells, row.cells[1:]) if re.fullmatch(r"[\[(]\s*[\])]", box.text)}


def _ticked(cells: list[str]) -> str | None:
    """The one option that is ticked, "" when none or several are, and None when these are no boxes for the parties."""
    offered = options("   ".join(cells))[1]
    if len(offered) < 2 or not any(ROLE.fullmatch(option) for _, option in offered):
        return None
    marked = [option for mark, option in offered if mark]
    return marked[0] if len(marked) == 1 and as_name(marked[0]) else ""


def _heads_a_column(rows: list[Row], i: int, k: int) -> bool:
    """True for "Owner" over "City of Harlow", or in a row of captions, where it does not answer the caption on its left."""
    cell, others = rows[i].cells[k], rows[i].cells[k + 1: k + 12]
    if others and all(is_label(c.text) and ":" not in c.text for c in others):
        return True
    if i + 1 == len(rows) or rows[i + 1].page != rows[i].page:
        return False
    under = rows[i + 1].cells
    n = next((n for n, c in enumerate(under) if c.x0 > rows[i].cells[k - 1].x1 and c.x0 <= cell.x1 and c.x1 >= cell.x0), None)
    return n is not None and not (n and (is_label(under[n - 1].text) or opens_with_label(under[n - 1].text)))


_NAME_LINE = re.compile(r"\s*(?:(?:print(?:ed)?|typed?|full) )?name(?: \([^)]*\))?\s*:\s*(?P<name>\S.*)", re.I)
_SIGNING = re.compile(r"\W*(?:by|sign\w*|title|company|firm|date|phone|email|print\w*|name)\b", re.I)


def _in_the_block(rows: list[Row], hit: Hit) -> str:
    """The name in a block with "REQUESTED BY" over "By: ____", "Name: Dana Whitlock" and "Title: Superintendent"."""
    captions = rows[hit.row].cells
    left = captions[hit.cell - 1].x1 if hit.cell else float("-inf")
    right = captions[hit.cell + 1].x0 if hit.cell + 1 < len(captions) else float("inf")
    if hit.cell + 1 < len(captions) and (m := _NAME_LINE.match(captions[hit.cell + 1].text)):
        return m["name"] if as_name(m["name"]) else ""
    for j in range(hit.row + 1, min(hit.row + 6, len(rows))):
        cells = [c.text for c in rows[j].cells if left < c.x0 < right]
        name = next((m["name"] for m in map(_NAME_LINE.match, cells) if m), None)
        if name is not None:
            return name if as_name(name) else ""
        if rows[j].page != rows[hit.row].page or j > hit.row + 1 and not any(map(_SIGNING.match, cells)):
            break
    return ""


def _from_below(rows: list[Row], hit: Hit) -> str:
    """The text underneath a caption, unless it is a field of its own, such as "Retainage:   10 %"."""
    for beside in rows[hit.row].cells[hit.cell + 1: hit.cell + 2]:
        if not is_label(beside.text) and not opens_with_label(beside.text) and not re.fullmatch(r"\(.*\)", beside.text):
            return ""  # what stands there is no name, but it is the answer
    text = hit.text or below(rows, hit.row, hit.cell)
    j, n = next(((j, n) for j in range(hit.row + 1, min(hit.row + 3, len(rows))) for n, c in enumerate(rows[j].cells) if text and text.split()[0] in c.text), (0, 0))
    if not j or any(names_nobody(c.text) for row in rows[hit.row + 1: j] for c in row.cells):
        return ""
    under = rows[j].cells
    if not hit.text and (not ROLE.fullmatch(text) or is_header(rows[j]) or as_name(below(rows, j, n))):
        return ""
    if under[n].text.rstrip().endswith((":", "?")) or len(under) > n + 1 and not _is_covered(rows[hit.row], under[n + 1]):
        return ""
    return "" if _is_one_of_many(rows, j, n) else text


def _is_covered(captions: Row, cell: Cell) -> bool:
    """True for a cell that has a caption above it, or that says more about the name on its left: a date, a phone number or a job."""
    over = any(c.x0 <= cell.x1 and c.x1 >= cell.x0 for c in captions.cells)
    return over or bool(find_dates(cell.text) or re.search(r"\d{3}[-. ]\d{4}", cell.text) or JOB_TITLE.fullmatch(cell.text) or _ONLY_RULES.fullmatch(cell.text))


_ONLY_RULES = re.compile(r"[\W_]*(?:date\W*)?[\W_]*", re.I)


def _is_one_of_many(rows: list[Row], i: int, k: int) -> bool:
    """True in a numbered list in which every item was asked for by somebody else."""
    if k == 0 or i + 1 == len(rows) or not all(r.cells and re.fullmatch(r"\W*\d{1,4}\W*", r.cells[0].text) for r in rows[i:i + 2]):
        return False
    first, second = as_name(rows[i].cells[k].text), as_name(below(rows, i, k))
    return bool(first and second) and not same_words(first, second)


# Sentences ----------------------------------------------------------------------

# A role in running text is often written small: "the city of Harlow", "the owner's representative", "the fire marshal".
_SMALL = (
    r"(?:(?:general|prime|main|project|building|fire|health|city|town|county|school|site|design|landscape|structural|electrical|mechanical|civil|construction|facilities|plant|state|local|field) ){0,2}"
    rf"(?:{PARTY}|{OFFICE})\b(?:['’]s (?:representative|rep|agent|engineer|architect|manager)\b)?(?: of (?:record\b|{WORD}(?: {WORD}){{0,4}})| and (?:the )?{PARTY}\b|,? {NAME})?")
_WHO = rf"(?:(?:[Tt]he|[Oo]ur(?! Lady\b)) )?(?P<who>{NAME}(?: (?:{PARTY}|{OFFICE})\b(?: {NAME})?)?|{_SMALL})"
_ASIDE = r"(?P<aside>, [^,.;]{3,40}(?=[,.;])| \([^)]{2,40}\))?"
_THING = r"(?:an?|the|this|that|these|those|them|two|three|four|five|six|some|more|additional|extra|new|all|it (?=\w+ed\b|done|out)|\d+)"
_PAPER = (
    r"(?:cop(?:y|ies)|information|details|data|papers?|documents?|records?|reports?|receipts?|invoices?|samples?|certificates?|permits?|permission|photos?|pictures?|photographs?|(?:shop )?drawings|submittals?"
    r"|backup|breakdown|minutes|tickets?|inspections?|tests?|surveys?|meetings?|visits?|calls?|updates?|clarifications?|answers?|help|advice|votes?|motions?|questions?|payments?)")
# Not everything that people ask for is a change: "asked for someone to look at the lights", "asked to speak".
_THE_CHANGE = (
    r"(?! (?:be|come|know|see|hear|talk|speak|meet|discuss|review|look|table|postpone|wait|hold|stop|start|call|sign|pay|leave(?! out)|get|have it|send|check)\b)"
    rf"(?! (?:[\w'’]+ ){{0,3}}(?:some(?:one|body)|any(?:one|body)|{_PAPER}|schedule|(?:price|quote|quotation|number|figure|cost|estimate)(?! (?:to|for|on|of)\b))"
    r"(?:\W*$|[.,;:)]| (?:of|for|on|from|by|to|with|and|at|in|before|within|this|last|first)\b))")
_SOMEBODY = r"(?:us|me|them|him|her|(?:the )?(?i:contractor|subcontractor|builder|crew)|[A-Z][\w.'’-]*(?: [A-Z][\w.'’-]*){0,3})"
_REQUESTED = r"(?i:requested|ordered|proposed|suggested|initiated|originated|put forward|asked for|request (?:is |was |has been )?(?:made|submitted))"
_ASKED = [
    (2.5, re.compile(rf"\b(?i:(?:at|on|upon|per|by|to|following|after) (?:the |an? )?(?:written |verbal )?request (?:of|from|by)) {_WHO}{_ASIDE}")),
    (2.5, re.compile(rf"\b(?i:at|on|upon|per|by|following) (?:{_WHO}['’]s?|(?P<role>(?i:{PARTY}|city|district))) (?:written |verbal )?request\b(?! for (?:payment|information|proposal|quotation))")),
    (2.5, re.compile(
        rf"(?<![\w.'’&-]){_WHO}(?:{_ASIDE},?| (?:from|at|with|of) [^,.;]{{3,30}}?)(?: (?:called|wrote|emailed|phoned|stopped by) and)?(?: (?:has|have|had))?(?: (?:also|now|since))?"
        rf" (?:(?:asked|is asking|are asking)(?: {_SOMEBODY})? (?:for|to|that)|(?:requested|requests|is requesting|wants|wanted|would like)(?: (?:us|me))?(?: to| that|(?= {_THING}\b))"
        rf"|proposed? (?:to|that)|proposes (?:to|that)|(?:directed|instructed) (?:us|me|the contractor) to)\b{_THE_CHANGE}")),
    (2.4, re.compile(rf"\b(?P<verb>{_REQUESTED}|asked(?= by [^.;]{{2,60}}? to\b{_THE_CHANGE})) (?i:by) {_WHO}{_ASIDE}")),
]
_SOMEBODY_ASKED = _ASKED[2][1]
_OPENING = re.compile(rf"^(?:.*\b(?!{SHORT}\.)[A-Za-z]*[a-z]{{3}}[.!?]\s+(?=[A-Z]))?(?:(?:The|And|But|So|Also|Then|On|In|At|As|Since|Because|After|Before|Today|Yesterday|WHEREAS)\s+)*")


def _from_sentences(context: Context, own_number: str | None) -> Iterator[Candidate]:
    not_ticked = _not_ticked(context.rows)
    for first, _, text in context.pieces():
        if context.weight[first] <= WEIGHTS["form"] or (first, text) in not_ticked:
            continue  # "per the Owner's request" in another change order of the same file is about that one
        said = calm(text)
        for score, pattern in _ASKED:
            for m in pattern.finditer(said):
                who = m["who"] or m["role"]
                name = as_name((_OPENING.sub("", who) if pattern is _SOMEBODY_ASKED else who) + (m.groupdict().get("aside") or ""))
                if name and not re.search(r"['’]s$", name) and not _is_a_rule(said, m) and not _is_about_another(said, m, own_number):
                    yield context.candidate(name if name in text else name.upper(), score, "wording", first, text)


# What stands in front of the words when they are about any request, or about none:
# "changes requested by the Contractor shall be in writing", "no more time was requested by the Contractor"
_IN_A_RULE = re.compile(
    r"\b(?:(?i:shall|must|any|if|unless|whenever|each|every|either|(?:all|only|such) (?:\w+ )?(?:changes|work|requests)|no (?:change|work|extra))|may)\b[^.;]{0,30}$"
    r"|(?i:\b(?:not|never)\b[^.;]{0,10}$|\b(?:when|where) $)")
_NO_REQUEST = re.compile(rf"\bno (?!\d)(?:\w+ ){{1,6}}$|\b{_PAPER}(?= (?:of|for|on|from|is|are|was|were|has|have|had)\b| $)(?: \w+){{0,4}} $", re.I)


def _is_a_rule(text: str, m: re.Match) -> bool:
    """True for what a contract says about any request, and for things that are ordered from a supplier."""
    before, behind = text[max(0, m.start() - 60): m.start()], text[m.end("who"): m.end("who") + 90] if m["who"] else ""
    if _IN_A_RULE.search(before) or re.match(r"[^,.;]{0,15}\b(?:shall|must|may|should|can)\b", behind) or re.match(r"(?i)(?:up)?on\b", m[0]) and re.search(r"\b(?:shall|must|may)\b", behind):
        return True
    if re.match(r"\s*(?::|$|[$(]?\d)", behind) and not re.search(r"[A-Za-z]{3}\.(?: |$)", m[0]) and m.start() < 60 and _is_caption(fold(text[: m.start("who")]).text):
        return True  # "Days requested by Contractor: 5" is a field
    if (m.groupdict().get("verb") or "").lower() == "ordered":  # "the pipe ordered by the Contractor", and not "Ordered by Engineer" at the start
        thing = m["verb"].islower() and before.strip() and not re.search(r"(?i)\b(?:work|changes?|co|cor|order|extra|this|it)\b|[.;:]\s*$", before)
        return bool(thing or re.match(r" from\b", behind) or re.search(r"(?i)\bas $", before))
    return m.re is not _SOMEBODY_ASKED and bool(_NO_REQUEST.search(before))


def _is_about_another(text: str, m: re.Match, own_number: str | None) -> bool:
    """True for "Change order 4, requested by the Architect, was withdrawn" on change order 5."""
    numbered = re.search(r"(?i)\b(?:change (?:order|request)|variation|co|cor|pco|vo)\b\W{0,2}(?:no\b\.?|#)?\W{0,2}0*(\d{1,4})\b[^.;]{0,25}$", text[max(0, m.start() - 60): m.start()])
    own = re.match(r"\D*0*(\d+)", own_number or "")
    return bool(numbered and own) and numbered[1] != own[1]


_MET = re.compile(
    rf"\b(?i:called|phoned|(?:call|spoke|talked|met|meeting|walk|lunch|visit)(?: (?:the site|on site))? ?(?:w/|with|from|to)) ?(?P<who>{NAME})|(?P<here>{NAME})(?: \([^)]{{2,30}}\))?,? (?:(?:is|was) )?(?:here|called|came by|stopped by|phoned|rang)\b")
_WANTS = re.compile(rf"(?:\b[Hh]e|\b[Ss]he|[.;,])(?: also)? (?:wants|wanted|would like|asked (?:us|me) to|asked for)\b{_THE_CHANGE}")


def _from_notes(context: Context) -> Iterator[Candidate]:
    """The person of a talk that somebody took notes of: "call w/ Dana Whitlock", and a few lines on "he wants the doors wider"."""
    for part in context.parts:
        text = " ".join(r.text for r in context.rows[part.start:part.end])
        for wants in islice(_WANTS.finditer(text), 20):
            met = [m for m in _MET.finditer(text, max(0, wants.start() - 400), wants.start())][-1:]
            name = as_name(met[0]["who"] or met[0]["here"]) if met else None
            if name and not re.search(r" (?:and|&) ", name) and (text[wants.start()] in "HhSs" or not re.search(r"[.;]", text[met[0].end(): wants.start()])):
                yield context.candidate(name, 2.2, "wording", part.start, text[met[0].start(): wants.end() + 60])
                break


def _name_the_parties(rows: list[Row], candidates: list[Candidate]) -> None:
    """Put a name to a role: "[X] Contractor" and "requested by Marlow Paving" are one answer when the form says that this is the contractor."""
    names = list(dict.fromkeys(c.value for c in candidates if c.value and not PARTY_ONLY.fullmatch(c.value)))[:5]
    known: dict[str, str | None] = {}
    for candidate in candidates:
        if candidate.value and PARTY_ONLY.fullmatch(candidate.value):
            role = candidate.value.lower().split()[-1]
            if role not in known:
                known[role] = next((name for name in names if _plays(rows, name, role)), None)
            candidate.value = known[role] or candidate.value


def _plays(rows: list[Row], name: str, role: str) -> bool:
    """True when a row holds the name and the role and nothing else, or the role stands right above the name."""
    alone = re.compile(rf"\W*(?:\w+ )?{re.escape(role)}\W*")
    for i, row in enumerate(rows):
        if name in row.text and alone.fullmatch(fold(row.text.replace(name, " ")).text.strip()):
            return True
        for k, cell in enumerate(row.cells):
            if len(cell.text) < 40 and alone.fullmatch(fold(cell.text).text) and below(rows, i, k).startswith(name):
                return True
    return False


# Letters and emails -------------------------------------------------------------

# Matched on folded text, where "propose" has become "proposed". "We need to have your answer" asks for no change.
_DO = (
    r"to (?!(?:be|know|see|hear|talk|speak|meet|discuss|look|get|have|receive\w*|wait|order|start|begin|finish|close|hold|check|ask|pay|charge|bill|invoice|send|sign|return|schedule|decide|thank|make sure"
    r"|tell|call|remind|confirm|point|note|stop|keep|go(?! with)|proceed|spend)\b)")
_A_CHANGE = r"(?:for )?(?:an? |the |this |that )?(?:\w+ )?(?:change|variation|modification|amendment|extension)\b"
_WRITER_ASKS = re.compile(
    rf"\b(?:we|i) (?:(?:also|still|now|therefore|hereby|would) )?(?:need|want|like|wish|proposed?|ask|request(?:ed)?|(?:are|am) (?:asking|requesting|proposing)) (?:(?:you )?{_DO}|{_A_CHANGE}|that (?!you\b))"
    rf"|\b(?:i'd|we'd) like {_DO}|\b(?:we|i) want(?= {_THING}\b){_THE_CHANGE}|\bour (?:change (?:order )?)?request\b|\bit is requested\b|\bcan (?:we|i) (?:get|have) {_A_CHANGE}"
    rf"|\bplease (?:add|install|replace|remove|delete|relocate|move|furnish|provide|omit|change) {_THING}\b")
_PLEASE_APPROVE = re.compile(r"\bplease (?:issue|approve|authori[sz]e|consider)\b|\bfor your (?:approval|review|decision)\b")
_AGREES = re.compile(
    r"\b(?:ok|okay) to proceed\b|\b(?:we|i) (?:hereby )?(?:approve|accept|agree)\b|\b(?:order|request|change|it|this|\d+) is (?:hereby )?(?:approved|accepted)\b(?!,? (?:by|before|we|i|you|the)\b)|[,:!] approved\b")
_READER_ASKED = re.compile(
    rf"\b(?:that|which|what|change(?: order)?|work|extra|as) you (?:(?:have|had|just) )?(?:asked|requested|wanted|ordered)\b(?! (?:if|whether|how|why|when|where|about)\b)"
    rf"|\byou (?:(?:have|had) )?(?:asked|requested|wanted|directed|instructed)(?: (?:me|us))? ?(?:for|to|that|(?={_THING}\b)){_THE_CHANGE}"
    r"|\byou wanted \w+ed\b|\b(?:at|per|on|by|following|to|under) your (?:\w+ )?(?:request|direction|directive|instructions?)\b|\brequested by you\b"
    r"|(?<!if )(?<!do )(?<!what )(?<!that )(?<!whether )(?<!unless )(?<!whatever )(?<!anything )\byou want (?!us\b|me\b|to (?:know|see|talk|discuss|meet|wait)\b|more information)\w+")
_CLOSING = re.compile(r"\W*(?:sincerely|regards|best regards|yours (?:truly|faithfully|sincerely)|respectfully|thank you|thanks)\b")
_GREETING = re.compile(rf"\W*(?P<dear>(?i:dear|hi|hello|good morning|good afternoon|morning),? )?(?P<who>{NAME})\s*(?P<mark>[,:;!])?\s*")
_ANYBODY = {"sir", "sirs", "madam", "team", "all", "everyone", "folks", "board", "members", "colleagues", "project"}


def _from_a_letter(context: Context, somebody_asked: bool) -> Iterator[Candidate]:
    """The one who asks in a letter or an email: the reader when it says "you asked us to", or else the writer.

    "Please approve" is weaker than "we propose to". It does not count when the text names somebody who asked.
    """
    for letter, end in islice(_letters(context), 5):
        words = _folded(context.rows[letter.start:end])
        if _reader_asked(words):
            score, (name, row) = 2.5, _addressee(context, letter, end)
        elif not _AGREES.search(words) and (_WRITER_ASKS.search(words) or not somebody_asked and _PLEASE_APPROVE.search(words)):
            score, (name, row) = 2.2, _writer(context, letter, end)
        else:
            continue
        if name:
            yield context.candidate(name, score, "wording", row)
            return


def _folded(rows: list[Row]) -> str:
    """The folded text of some rows, with a full stop left where a sentence ends."""
    return ". ".join(fold(said).text for said in sentences(" ".join(r.text for r in rows)))


def _reader_asked(words: str) -> bool:
    """True for "the change you asked for", but not for "the backup you asked for"."""
    around = (words[max(0, m.start() - 20): m.start()].rpartition(". ")[2] + words[m.start(): m.end() + 30].partition(". ")[0] for m in _READER_ASKED.finditer(words))
    return any(not re.search(rf"\b(?:{_PAPER}|insurance)\b", said) for said in around)


def _letters(context: Context) -> Iterator[tuple[Section, int]]:
    """The email that sets out the change, with a form that is pasted into it, or else every letter. Each comes with the row where its text ends."""
    rows = context.rows
    for before, part in zip(context.parts, context.parts[1:]):
        if before.kind == "message" and part.kind == "primary" and rows[part.start].page == rows[part.start - 1].page:
            yield Section("message", before.start, part.end, before.sender, before.sent), part.end
            return
    email = change_message(context)
    if email:
        yield email, email.end
        return
    for part in context.parts:
        if part.kind in ("plain", "primary"):
            greeted = any(m and m["dear"] for m in (_GREETING.fullmatch(rows[i].text) for i in range(part.start, part.end)))
            closings = [i for i in range(part.start, part.end) if _CLOSING.match(fold(rows[i].text).text)]
            yield from ((part, i) for i in closings or [part.end] * greeted)


def _writer(context: Context, letter: Section, end: int) -> tuple[str | None, int]:
    if letter.kind == "message":
        sender = letter.sender or ""
        return (sender if sender.islower() and as_name(sender.title()) else as_name(sender)), letter.start
    for i in range(end + 1, min(end + 5, letter.end)):
        name = as_name(context.rows[i].text) if len(context.rows[i].cells) == 1 else None
        if name and is_proper(name):
            return name, i
    return None, end


def _addressee(context: Context, letter: Section, end: int) -> tuple[str | None, int]:
    """The person a letter or an email is written to, with the full name when it is printed."""
    rows = context.rows
    greeting = next(((m["who"], i) for i in range(letter.start, end) for m in [_GREETING.fullmatch(rows[i].text)] if m and (m["dear"] or m["mark"] == ",")), None)
    header = (re.match(r"\W*to\s*:\s*(.+)", rows[i].text, re.I) for i in range(letter.start, min(letter.start + 7, end)))
    sent_to = [name for m in header if m for name in map(as_name, map(tidy_sender, re.split(r"[;,]", m[1]))) if name]
    if greeting:
        called, row = greeting
        above = [as_name(r.text) for r in rows[letter.start:row] if len(r.cells) == 1]
        known = [*sent_to, *above, *(part.sender for part in context.parts)]
        full = next((name for name in known if name and called.split()[-1] in name.split() and is_person(name)), None)
        if full:
            return full, row
        if len(sent_to) != 1 and called.split()[0].lower() not in _ANYBODY:
            return as_name(called), row
    return (sent_to[0] if len(sent_to) == 1 and sent_to[0].split()[-1].lower() not in _ANYBODY else None), letter.start


_REQUEST_TITLE = re.compile(r"\b(?:change (?:order )?request|request for (?:a )?change)\b(?! (?:no|date|id)\b[^:]{0,12}:)")


def _is_a_request(context: Context, part: Section) -> bool:
    """True for a part that asks for a change, so that its FROM line names the one who asks."""
    if part.kind in ("message", "cover"):
        return False
    rows = context.rows[part.start:part.end]
    words = _folded(rows)
    titled = any(_REQUEST_TITLE.search(fold(row.text).text) for row in rows[:10])
    return bool(titled or _WRITER_ASKS.search(words) or _PLEASE_APPROVE.search(words)) and not _reader_asked(words)
