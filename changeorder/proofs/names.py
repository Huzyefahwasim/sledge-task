"""Where a name is printed, and whether quoted words prove what the project is called."""

from __future__ import annotations

import re
import unicodedata

from ..agreement import look_alike
from ..labels import is_about_another as is_a_decoy, is_label, is_label_of
from ..quotes import Spot, bare, letters, numbers, shared
from ..readers.project_name import sounds_like_a_project

PARTY = (
    r"(?:(?:general|prime|main|sub|trade|electrical|mechanical) ?)?(?:contractor|subcontractor|owner|architect|engineer|consultant|client|customer|supplier|vendor|manufacturer|inspector|superintendent|surety|builder|developer|landlord|tenant|agent|"
    r"designer|manager|representative|estimat(?:e|or)|foreman|coordinator)")


def _plain(text: str) -> str:
    """Without accents and with "&" for "and", so that every letter keeps its place."""
    return "".join(unicodedata.normalize("NFKD", c)[0] for c in re.sub(r"(?i)\band\b", "&  ", text))


def place_of(value: str, words: str) -> tuple[int, int] | None:
    """Where a name starts and ends in the words, give or take a letter, or None when it is not there."""
    piece, (printed, starts, ends) = bare(_plain(value)), letters(_plain(words))
    for m in re.finditer(f"(?={re.escape(piece)})", printed) if piece else ():
        start, end = starts[m.start()], ends[m.start() + len(piece) - 1]
        if _begins_a_word(words, start) and (len(piece) >= 8 or not re.match(r"\w", words[end:])):
            return start, end
    if len(piece) < 8 or any(n not in printed for n in numbers(value)):
        return None
    blocks = [b for b in shared(piece, printed) if b.size > 2]
    if sum(b.size for b in blocks) < 0.85 * len(piece):
        return None
    start, end = starts[blocks[0].b], ends[blocks[-1].b + blocks[-1].size - 1]
    whole = end - start < 1.5 * len(value) + 5 and (blocks[0].a or _begins_a_word(words, start))
    return (start, end) if whole else None


def _begins_a_word(words: str, start: int) -> bool:
    """False for "equestor" in "Requestor", but a name can be glued to its label, as in "ProjectHarlow Creek"."""
    return not re.search(r"\w$", words[:start]) or words[start].isupper() and words[start - 1].islower()


def as_printed(value: str, words: str) -> str:
    """The name in the spelling of the document. Where a scanner mixed up letters, the spelling of the model stays."""
    place = place_of(value, words)
    if place is None:
        return value
    start, end = place
    start -= 0 if _begins_a_word(words, start) else len(re.search(r"\w*$", words[:start])[0])
    found = words[start: end + re.match(r"\w*", words[end:]).end()]
    with_another_cell = re.search(r"\s{3}|\n", found) and len(bare(found)) > len(bare(value)) + 1
    letters = [re.sub(r"[\W_]", "", text).casefold() for text in (found, value)]
    misread = look_alike(found, value) and letters[0] != letters[1]
    return value if misread or with_another_cell else re.sub(r"\s+", " ", found)


# The project --------------------------------------------------------------------

_NUMBER_IN_FRONT = re.compile(r"(?: ?/? (?:no|id|code|and name|name))*\W*[\w./-]*\d[\w./-]*\W*$")
_A_PROJECT = re.compile(r"\b(?:project|job|site|contract) (?:location|address|description|title|site|and location)$")
_ANOTHER_LABEL = re.compile(
    rf"\b(?:{PARTY}(?:'s)?(?: name)?|contratista|propietario|arquitecto|ingeniero|to|from|by|cc|copy|company|firm|contact|lender|installer|utility|agency|signed for|attn|attention|(?:prepared|requested|submitted|checked|approved|accepted|issued|signed|proposed|initiated|ordered) by|prepared for|county|insurance|bond|bank|funding|billing|copies|department|reference|meeting place|title|description|reason|scope|drawings?|specification|phone|fax|email|street|city|state)(?: \([^)]*\)?)?$")


_LEADS_TO_IT = re.compile(r"\b(?:project|job|jobsite|proyecto|obra|re|fwd?|about|regarding|for|at|on|on the|for the|at the|of the|development|scheme|works?|improvements?|facility|building|school|topic|known as|project called)$")
_IS_A_JOB = re.compile(r"^\W*(?:project|job|site)\b")


_THE_PAPER = re.compile(r"(?i)\W*(?:(?:\w+ ){0,2}(?:change|work) (?:order|request|directive|proposal|notice)\b.{0,12}|page \d.{0,9})")  # "Change Order 4" is the title of the form
_BEHIND_A_PERSON = re.compile(rf"\b(?:{PARTY}|by|to|from|cc|attn|attention|contact)\b[^:]{{0,20}}: [^:]*,$")  # "Owner: Ann Lee, City of Harlow"


def proves_project(value: str, spot: Spot) -> bool:
    """True when the quoted words hold this name, and the label beside it, or the name itself, shows that it is a project and nobody's name."""
    place = place_of(value, spot.words)
    if not place or not _names_the_project(value, spot, spot.words):
        return False
    label = spot.label(place[0], spot.words)
    return sounds_like_a_project(value) or is_label_of("project_name", label) or bool(_A_PROJECT.search(label) or _LEADS_TO_IT.search(label) or _IS_A_JOB.search(spot.rear(place[1], spot.words)))


def _names_the_project(value: str, spot: Spot, words: str) -> bool:
    place = place_of(value, words)
    if not place:
        return False
    label = spot.label(place[0], words)
    kept = _NUMBER_IN_FRONT.sub("", label)
    label = kept if kept != label and re.search(r"\b(?:project|job|contract)\b", kept) else label  # "Job # 2506 Harlow Creek Pump Station"
    if _THE_PAPER.fullmatch(value) or is_label(value) and not sounds_like_a_project(value):
        return False
    if is_label_of("project_name", label) or _A_PROJECT.search(label):
        return True
    return not is_a_decoy("project_name", label) and not _ANOTHER_LABEL.search(label) and not _BEHIND_A_PERSON.search(label)


def holds_project(value: str, spot: Spot) -> bool:
    """The same for a name that a scanner garbled, where the quote of the model is easier to read than the page."""
    return any(_names_the_project(value, spot, words) for words in spot.readings())
