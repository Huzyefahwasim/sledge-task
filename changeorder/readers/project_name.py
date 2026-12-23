"""The name of the project."""

from __future__ import annotations

import re

from ..evidence import Candidate, Context, Reading, same_words, settle
from ..labels import LABELS, Hit, below, clean, find, is_address, is_hint, is_label, opens_with_label, says_nothing, under_a_caption
from ..layout import Row
from ..parse import find_dates, find_money
from ..wording import fold, ticked

_BUILT = re.compile(
    r"\b(?:school|library|bridge|building|center|centre|clinic|plaza|roof|replacement|renovation|addition|terminal|apartments?|housing|project|park|station|garage|lofts?|hall|campus|"
    r"hospital|church|road|street|avenue|creek|resurfacing|improvements?|upgrade|residence|offices|suite|hotel|tower|plant|pump|main|gym|gymnasium|boathouse|court|restroom|kitchen|lane|"
    r"reconstruction|repairs?|expansion|buildout|fitout|renewal|widening|rehab(?:ilitation)?|retrofit|airport|facility|complex|warehouse|laboratory|theater|museum|arena|dormitory|duplex|"
    r"marina|yard|terrace|harbou?r|dock|pier|wharf|reservoir|basin|sewer|interceptor|canopy|launch|conversion|remodel|refurbishment|refresh|townhomes?|rowhouses?|houses|lodge|tunnel|culvert|"
    r"levee|dam|stadium|pavilion|shelter|depot|substation|spillway|breakwater|trail|boardwalk|courthouse|jail|academy|university|college|nursery|clubhouse|estates?|commons|landing|crossing|"
    r"interchange|water ?main|treatment|wastewater|deck|operations|fit ?out|homes|lining|installation|restoration|modernization)\b", re.I)
_BUSINESS = re.compile(
    r"\b(?:inc|llc|ltd|co|corp|company|pllc|llp|builders?|construct(?:ion|ors?)|contract(?:ing|ors?)|architects?|engineers?|engineering|consult\w+|department|dept|division|authority|"
    r"design ?/?build|city of|town of|county of|state of|(?:school|port|park|water|fire|utility|sanitation|library) district|unified|board|committee|commission|council|association|surveyors|services|plumbing|electric|mechanical|roofing|p\.?o\.? box|suite \d|office of)\b", re.I)
_CUT_NAME = re.compile(
    r"\s*[,;/(-]*\s*\b(?:(?:sub)?contract|agreement|job|bid|proposal|project no|project number|p\.?o\.?|change order|change request|co|pco|cor|level \d+)\b(?=\s*(?:no\b|#|number|[A-Z]*[-\s]?\d|$)).*$"
    r"|,\s+\d+\s+[A-Z][\w.]*\s.*$|\s{2,}.*$|\s+\((?![^)]*\b(?:phase|ph|stage|building|bldg|lot|wing|unit|area|part|section|segment|reach|level|north|south|east|west|upper|lower)\b)[^)]*\)?$", re.I)
_NAME_IN_TEXT = (
    r"(?P<name>[A-Z0-9][\w.'’&/-]*(?: (?:of|the|and|at|for|&|No\.|[A-Z0-9][\w.'’&/-]*)){1,9}"
    r"(?:, (?:Phase|Ph|Lot|Reach|Building|Bldg|Level|Unit|Section|Wing|Area|Part)\b\.? [\w.]+)?)"
)
_PROJECT_SAID = [
    (2.6, re.compile(rf"\b(?:project|development|works|building|site) known as (?:the )?{_NAME_IN_TEXT}")),
    (2.4, re.compile(rf"\b(?i:contract|agreement|subcontract) (?i:no\.? ?)?[\w/-]*\d[\w/-]*, {_NAME_IN_TEXT}(?=[.,]|$)")),
    (2.3, re.compile(rf"\b(?i:contract|agreement|subcontract|job) (?i:no\.? ?|numbered )?(?:[A-Z]+ )?[\w/-]*\d[\w/-]*\b.{{0,130}}? (?:for|on|at)(?: the)? {_NAME_IN_TEXT}(?=[.,]|$| This\b)")),
    (2.3, re.compile(rf"^\W*(?:(?i:re|fw|fwd|subject)\s*:\s*)+{_NAME_IN_TEXT},? (?i:change order|cor|pco|co) (?i:no\.? ?)?#?\d")),
    (2.2, re.compile(rf"^\W*(?:(?i:re|fw|fwd|subject)\s*:\s*)*\[{_NAME_IN_TEXT}\](?=\s*\w)")),
    (2.5, re.compile(rf"\b(?i:change (?:order|request)|cor|pco|co)(?: request)?(?: no\.?)? ?#?[\w-]+(?: [A-Z]*\d+)? (?:for|on)(?: the)? {_NAME_IN_TEXT}")),
    (2.4, re.compile(rf"\b(?:working on|work on|for|on|at)(?: the)? {_NAME_IN_TEXT}(?=,? (?i:contract|agreement|job)\b)")),
    (2.3, re.compile(rf"^\W*(?:[A-Z][\w ]{{0,20}}: )?{_NAME_IN_TEXT}(?=,? (?i:contract|agreement|subcontract|job) (?i:no\.? ?)?[A-Z]*[-\d])")),
    (2.2, re.compile(rf"\b(?i:for|on) the {_NAME_IN_TEXT}(?=[.,]|$)")),
    (2.0, re.compile(rf"\b(?i:for|on|at) the {_NAME_IN_TEXT}(?= (?:is|was|are|has|will|and|in the amount|at a cost)\b)")),
    (1.8, re.compile(rf"\b(?:for|on|at) (?P<name>(?:[A-Z][\w.'’&-]* ){{1,5}}(?i:{_BUILT.pattern}))(?=[.,;]|$)")),
    (2.1, re.compile(r"^\W*(?i:change order) (?:no\.? ?)?\w+, (?P<name>[A-Z][^,.;:]{5,60})$")),
]


_ITS_LABEL = re.compile("|".join(rf"(?:{pattern})" for pattern, score in LABELS["project_name"] if score >= 2.6) + r"|(?:building|construction|capital)? ?(?:project|job) (?:name|title)")


def _as_title(text: str) -> str | None:
    """The name of a project, without the job number in front of it and the contract number or address behind it."""
    if not clean(text) or says_nothing(text) or re.fullmatch(r"\W*\([^()]*\)\W*", text) or _ITS_LABEL.fullmatch(fold(text).text.strip(" .:_[]")):
        return None  # "Project Name" with nothing filled in
    text = re.sub(r"^\W*(?:re|fw|subject|project|job|name)\s*:\s*", "", ticked(text), flags=re.I)
    previous = None
    while previous != text:
        previous, text = text, clean(_CUT_NAME.sub("", text)).strip(" ,;")
    text = re.sub(r"(?i)[\s,&]+(?:and|of|the|for|by)?$", "", text)
    if _ITS_LABEL.fullmatch(fold(text).text.strip(" .:_[]")):
        return None
    if len(text.split()) > 5 and re.search(r"[a-z]{3}[.!?](?:\s|$)", text):
        return None  # a sentence
    text = _without_code(re.sub(r"(?<=[a-z]{4})\.$", "", text))
    letters = re.findall(r"[A-Za-z]", text)
    if len(letters) < 5 or len(text.split()) > 14 or find_money(text) or find_dates(text):
        return None
    if re.match(r"[A-Za-z][\w /]{0,20}:\s", text) or _NOT_A_NAME.match(text):
        return None
    if is_label(text) and not _BUILT.search(re.sub(r"(?i)\bprojects?\b", "", text)):
        return None
    return text


_NOT_A_NAME = re.compile(
    r"\W*(?:(?:change|contract|no|date|to|from|see|yes|none|replaced|replaces|void|the following)\b"
    r"|(?:project|job|bid)\W{1,3}(?:(?:no|number|nbr|num|id|code|name|title|manager|engineer|location|address|description)\b|#))", re.I)
# "31054- Fern Street Parking Structure" and "24-037 Bell Commons", but not "2021 - Sewer Lining", "I-95 Barrier" or "100-Year Flood Wall".
_JOB_NUMBER = re.compile(r"(?:(?!(?:19[5-9]|20[0-4])\d\b)[A-Z]{0,3}\d[\w./]+(?:\s?[-\u2013:]\s|(?<=\d{4})[-:])|(?:[A-Z]{1,4}-)?(?P<a>\d{2,8})-(?P<b>\d{1,8})(?!\d)[\w-]*[\s:-])\s*(?=[A-Z])")


def _without_code(title: str) -> str:
    """A name without the job number in front of it, as long as at least two real words are left.

    "24-117 Bridge 42" stays as it is, because the bridge has no other name.
    """
    code = _JOB_NUMBER.match(title)
    rest = title[code.end():] if code else ""
    return title if len(_words(rest)) < 2 or code["a"] and _is_a_span(code["a"], code["b"], rest) else rest


def _is_a_span(first: str, last: str, rest: str) -> bool:
    """True for the years of "2024-25 Street Resurfacing" and the house numbers of "10-12 Harbor Lane Apartments"."""
    if int(last) - int(first[-len(last):]) == 1:
        return True
    return len(first) == len(last) and int(first) < int(last) and bool(re.match(rf"(?:[\w.'’-]+ ){{1,3}}{_STREET_WORD}", rest, re.I))


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_][\w'’.&-]{2,}", text)


_STREET_WORD = r"\b(?:road|rd|street|st|lane|ln|avenue|ave|drive|dr|boulevard|blvd|highway|hwy)\b"
# "Station Road, Harlow", but not "Station Road Resurfacing".
_STREET = re.compile(rf"{_STREET_WORD}\.?\s*(?:,(?!\s*(?:phase|lot|reach|section|segment|stage|part|unit)\b)|$)", re.I)

_HOUSE = re.compile(rf"(?!(?:19|20)\d\d )\d[\w-]* (?:[\w.'’-]+ ){{1,3}}{_STREET_WORD}\.?(?:,.*)?", re.I)  # "12 Church Street" may be the job or only its address


def _is_business(title: str) -> bool:
    return bool(_BUSINESS.search(title) or _BUSINESS.search(fold(title).text))


def sounds_like_a_project(title: str) -> bool:
    """True for "Harlow Creek Pump Station", but not for "City of Harlow", "Harlow Paving Co." and "Page 1 of 2"."""
    return bool(_BUILT.search(title)) and not _is_business(title)


# "Project:", "JOB NAME / LOCATION" and "Name of project", but not "Architect's job:" or "job 2417".
_CAPTION = re.compile(
    r"(?:[^\W\d_]+ ?/ ?)?(?:which project is this for|(?:name|title) of (?:the )?(?:project|job)|(?:(?:school|capital|building|construction|city|town|house|subdivision) )?(?:project|job)(?: (?:name|title|identification))?)"
    r"(?: and [a-z ]+| or site| ?/ ?[a-z. ]+)?\s*[:?]?(?:\s*\([^)]*\))?[\s:._]*")


def _is_caption(hit: Hit) -> bool:
    """True for a place on the form that asks for the project by name, filled in or not."""
    label = hit.label.partition(":")[0] if hit.where == "same" else hit.label
    return (hit.where != "same" or ":" in hit.label) and len(label) < 100 and bool(_CAPTION.fullmatch(fold(label).text.strip()))


def read_project_name(context: Context) -> Reading:
    hits = [hit for hit in find(context.rows, "project_name", lambda t: _as_title(t) is not None, context.running) if _is_a_label(context, hit)]
    captions = [hit for hit in hits if _is_caption(hit) and context.part_of(hit.row).kind not in ("log", "quote")]
    for hit in captions:
        name = _over_the_address(context.rows, hit)
        hit.text = hit.text if name is None else name
    candidates = [c for hit in hits for c in [_candidate(context, hit)] if c]
    asked = {hit.row for hit in captions}
    others = [c for c in candidates if c.row not in asked] + _behind_job_numbers(context) + _in_sentences(context) + _at_the_top(context)
    found = [c for c in candidates if c.row in asked] + [c for c in others if _may_count(context, c, captions)]
    if captions and not any(hit.text for hit in captions):  # "Project: ____" over "Contract Name: Pump House" has a name, but a person should look at it
        found += [context.candidate(_as_title(hit.text), hit.score, "contested", hit.row, hit.quote) for hit in hits if hit.text and hit.score >= 3.0]
    return settle(context, found, same_words)


def _is_a_label(context: Context, hit: Hit) -> bool:
    """False where the word is part of a heading, a table or a sentence."""
    if context.part_of(hit.row).kind == "message" and hit.score < 2.4 and not _BUILT.search(hit.text):
        return False
    if hit.where == "same" and hit.score in (1.7, 1.8):
        return False  # "EXTRA WORK TICKET"
    if hit.where == "below" and hit.score <= 2.0 and len(context.rows[hit.row].cells) >= 4:
        return False  # "Item   Work   Qty   Price" over a table
    return hit.score > 1.5 or bool(re.match(r"\W*(?:re|regarding|subject)\b", fold(hit.label).text))  # not "cc: Job file, Accounts Payable"


def _candidate(context: Context, hit: Hit) -> Candidate | None:
    """What a label says about the name, or None when it says nothing."""
    if not hit.text:
        return context.candidate(None, 1.0, "blank", hit.row, hit.quote) if hit.score >= 2.4 else None
    if hit.score <= 1.5:  # a subject line, which often goes on about the change itself
        title = _as_title(re.split(r",\s+(?=[a-z])|\s+[-\u2013]\s+(?=[a-z])", hit.text)[0])
        return context.candidate(title, 1.5 + 0.4 * bool(_BUILT.search(title)), "label", hit.row, hit.quote) if title and len(title.split()) >= 2 else None
    title = _as_title(hit.text)
    if not title or re.search(r"\bdescription\b", fold(hit.label.partition(":")[0]).text) and not (_BUILT.search(title) and _is_written_as_a_name(title)):
        return None  # "Project Description: Replace the roof drains" tells what is done and not what the project is called
    return context.candidate(title, hit.score - 0.8 * (len(title.split()) == 1 and hit.score < 2.4), "contested" if _HOUSE.fullmatch(title) else "label", hit.row, hit.quote)


def _is_written_as_a_name(title: str) -> bool:
    """True for "Mill Creek Bridge Replacement", but not for "Replace the bridge over the creek"."""
    words = re.findall(r"[^\W\d_]{4,}", title)
    return sum(w[0].isupper() for w in words) > 0.6 * len(words)


def _may_count(context: Context, found: Candidate, captions: list[Hit]) -> bool:
    """False for a name from elsewhere when the form has a place for the name that says something else or stands empty."""
    home = context.part_of(found.row)
    places = [hit for hit in captions for part in [context.part_of(hit.row)] if part is home or part.kind == "primary"]
    return not places or any(hit.text and same_words(found.value, hit.text) for hit in places if found.value)


_NAME_AND_ADDRESS = re.compile(r"\(name(?:,| and| &| ?/) ?(?:and )?address\b")


def _over_the_address(rows: list[Row], hit: Hit) -> str | None:
    """The answer to "PROJECT (name and address)": every line down to the one where the address starts. None for other captions."""
    under = [text for _, text in under_a_caption(rows, hit.row, hit.cell)]
    if hit.where == "same" or not any(_NAME_AND_ADDRESS.search(fold(text).text) for text in [hit.label, *under[:1]]):
        return None
    if hit.where == "right":
        lines = [rows[hit.row].cells[hit.cell + 1].text, *(text for _, text in under_a_caption(rows, hit.row, hit.cell + 1))]
    else:
        lines = [below(rows, hit.row, hit.cell), *[text for text in under if not is_hint(text)][1:]]
    name = ""
    for line in map(clean, lines):
        if not line or is_address(line) or _is_business(line) or opens_with_label(line) or name and is_label(line) and not _BUILT.search(line):
            break
        name = _joined(name, line) if name else line
    return name


def _joined(first: str, second: str) -> str:
    """Two lines of a name. "Roof Restoration" over "Harlow Library" are two parts, "Harlow Elementary School" over "Addition" is one."""
    apart = len(second.split()) > 1 and _BUILT.fullmatch(first.split()[-1]) and not _BUILT.match(second) and not second[0].islower()
    return f"{first}, {second}" if apart else f"{first} {second}"


def _behind_job_numbers(context: Context) -> list[Candidate]:
    """Names such as the one in "Job#: 2217 Bell Apartments"."""
    def name(text: str) -> str | None:
        m = re.match(r"[A-Z]{0,4}-?\d[\w./-]*\s*[:\u2013-]?\s+(?=[A-Z])", text)
        title = _as_title(text[m.end():]) if m else None
        return title if title and len(_words(title)) >= 2 and not _is_business(title) and not is_address(title) else None  # not "1840 Mill Street, Unit B"

    hits = [hit for hit in find(context.rows, "job_number", lambda t: name(t) is not None, context.running) if hit.text]
    return [context.candidate(name(hit.text), hit.score, "label" if _BUILT.search(hit.text) else "contested", hit.row, hit.quote) for hit in hits]  # "2217 Dana Whitlock" may be anybody


def _in_sentences(context: Context) -> list[Candidate]:
    found = []
    for first, _, text in context.pieces():
        for score, pattern in _PROJECT_SAID:
            m = pattern.search(text)
            name = m and (m["name"].rpartition(" ")[0] if text.startswith(":", m.end("name")) else m["name"])  # "... for Harlow Skate Park To:"
            title = _as_title(name) if name else None
            if title and len(title.split()) >= 2 and not _is_business(title):
                found.append(context.candidate(title, score + 0.2 * bool(_BUILT.search(title)), "wording", first, text))
    return found


_GREETING = re.compile(r"\W*dear\b[^.\d]{2,60}", re.I)


def _first_lines(rows: list[Row], start: int, end: int) -> list[tuple[int, float]]:
    """The rows at the top of a part where a name may stand, with how much each counts. A letter has addresses first and its subject under "Dear ..."."""
    greeting = next((i for i in range(start, min(start + 30, end)) if _GREETING.fullmatch(rows[i].text)), None)
    if greeting is None:
        return [(i, 1.7) for i in range(start, min(start + 7, end))]
    subject = [i for i in range(greeting + 1, min(greeting + 3, end)) if _is_written_as_a_name(rows[i].text)]
    return [(i, 1.35) for i in range(start, min(start + 7, greeting))] + [(i, 2.3) for i in subject]


def _at_the_top(context: Context) -> list[Candidate]:
    """Names that stand on their own in the first lines of a part."""
    found = []
    for part in context.parts:
        if part.kind in ("log", "quote", "message"):
            continue
        for i, score in _first_lines(context.rows, part.start, part.end):
            if find_money(context.rows[i].text):
                continue  # a line of the price list
            for said in (piece for cell in context.rows[i].cells[:2] for piece in re.split(r"\s+/\s+", cell.text)):
                title = _as_title(said)
                if title and 2 <= len(title.split()) <= 10 and _BUILT.search(title) and not _is_business(title) and not _STREET.search(said) and not is_address(said) and not re.search(r"[.:]$", said) and title[0].isupper():
                    found.append(context.candidate(title, score, "wording", i))
    return found
