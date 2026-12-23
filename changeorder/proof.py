"""Hold what the model says against the document.

For every value the model has to copy the words that prove it. Those words are looked
up in the document (quotes.py), the value has to be in them, and they have to say it
about this field (proofs/). A figure behind "retainage" is not the price of the change,
and "please approve" does not approve anything.

The patterns in proofs/ cannot know every way to say a thing. When the quote is in the
document and the value is in the quote, but the words are not known to mean this field,
the answer is marked as quoted. Such an answer can be reported, with a count of its own
and a word to the person who checks it. An answer that is neither proven nor quoted is
never reported.

A field that the model left out, or answered in a way that cannot be read, gets no
answer at all. That is different from a plain null, which says that the document does
not have it.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, replace

from .fields import FIELDS, STATUSES
from .labels import pair_columns
from .layout import Document, Row
from .llm import shown_text
from .parse import find_dates, find_days, find_money, tidy_order_number, words_to_number
from .proofs.amount import holds_amount, proves_amount
from .proofs.date import holds_date, proves_date
from .proofs.days import holds_days, proves_days
from .proofs.description import holds_description, proves_description
from .proofs.names import as_printed, holds_project, place_of, proves_project
from .proofs.numbers import holds_contract_number, holds_order_number, proves_contract_number, proves_order_number
from .proofs.requester import holds_requester, proves_requester
from .proofs.status import holds_status, proves_status
from .quotes import Printed, Spot, bare, order_key
from .readers import amount, approval, days
from .readers.order_number import read_order_number
from .readers.requester import as_name
from .wording import fold


@dataclass
class Answer:
    """What the model said about one field."""

    value: object
    quote: str
    proven: bool           # the quote is in the document and says this about the field
    quoted: bool = False   # the quote is in the document and holds the value, but does not plainly say what it is

    @property
    def stands(self) -> bool:
        """Whether the answer may be reported at all. One that stands nowhere could be invented."""
        return self.proven or self.quoted


def check_answers(reply: dict, doc: Document) -> dict[str, Answer]:
    """Every answer that can be read, in the right type and with the verdict on its proof."""
    whole, papers, answers = shown_text(doc)[1], _papers(doc), {}
    for name in sorted(FIELDS, key=lambda name: name != "change_order_number"):  # which order this is comes first, the others need it
        entry = reply.get(name, {})
        if isinstance(entry, dict) and "value" not in entry:
            continue
        value, quote = (entry["value"], entry.get("quote")) if isinstance(entry, dict) else (entry, "")
        quote = _printable(quote).strip() if isinstance(quote, str) else ""
        try:
            value = _plain(name, value)
        except (ValueError, OverflowError):
            continue
        if value is not None:
            answers[name] = _judged(name, value, quote, papers)
        elif whole:  # when the model saw only a part of the document, a null says nothing
            answers[name] = Answer(None, "", False)
        if name == "change_order_number" and name in answers and answers[name].proven:
            for paper in papers:
                paper.number = answers[name].value
                paper.own = {order_key(paper.number)}
    return {name: answers[name] for name in FIELDS if name in answers}


def _papers(doc: Document) -> list[Printed]:
    """The text that the model saw. When it lists labels first and answers after them, also with every answer beside its label."""
    pages = [replace(page, rows=[Row(list(row.cells), row.page, row.top, row.bottom) for row in page.rows]) for page in doc.pages]
    paired = pair_columns(Document(pages))
    papers = [Printed(doc, shown_text(doc)[0])]
    if paired.text != doc.text:
        papers.append(Printed(paired, shown_text(paired)[0]))
    number = read_order_number(papers[-1].context).value
    for paper in papers:
        paper.number = number
        paper.own = {order_key(number)} if number else set()
        paper.paired = papers[-1]
    return papers


_NUMBERS: dict[str, Callable[[str, Spot], str | None]] = {"contract_number": proves_contract_number, "change_order_number": proves_order_number}
_PROVES: dict[str, Callable[[object, Spot], bool]] = {
    "project_name": proves_project, "date": proves_date, "requested_by": proves_requester,
    "amount": proves_amount, "schedule_impact_days": proves_days, "approval_status": proves_status,
}


_HOLDS: dict[str, Callable[[object, Spot], bool]] = {
    "project_name": holds_project, "contract_number": holds_contract_number, "change_order_number": holds_order_number, "date": holds_date, "requested_by": holds_requester,
    "amount": holds_amount, "schedule_impact_days": holds_days, "approval_status": holds_status,
}

_NAMES = ("project_name", "requested_by")


def _judged(name: str, value: object, quote: str, papers: list[Printed]) -> Answer:
    for paper in papers:
        spots = paper.spots(quote)
        proven = _as_proven(name, value, quote, spots, paper)
        if proven is None:  # a longer quote also proves what one of its lines says
            pieces = [piece for spot in spots for piece in spot.pieces() if name not in _NAMES or place_of(value, piece.words)]
            proven = _as_proven(name, value, quote, pieces, paper) if pieces else None
        if proven is not None:
            return Answer(proven, _shown(name, value, quote, spots, paper), True)
    return Answer(value, quote, False, any(_is_held(name, value, paper.spots(quote), paper) for paper in papers))


def _is_held(name: str, value: object, spots: list[Spot], paper: Printed) -> bool:
    """True when the value stands in the quoted words, or in one line of a longer quote."""
    if name == "description":
        return holds_description(value, spots, paper)
    return any(_HOLDS[name](value, place) for spot in spots for place in (spot, *spot.pieces()))


def _shown(name: str, value: object, quote: str, spots: list[Spot], paper: Printed) -> str:
    """What to show for an answer: the quote of the model, or for a name that is printed somewhere else the line it stands on."""
    if name in _NAMES and not any(place_of(value, spot.words) for spot in spots):
        return next((line.strip() for spot in paper.spots(value) for line in spot.lines), str(value))
    return quote if spots else str(value)


def _as_proven(name: str, value: object, quote: str, spots: list[Spot], paper: Printed) -> object | None:
    """The value as far as the quote proves it, or None. It can come back in the spelling of the document or with its prefix."""
    if name == "description":
        return value if proves_description(value, spots, paper) else None
    if name in _NUMBERS:
        return next(filter(None, (_NUMBERS[name](value, spot) for spot in spots)), None)
    if name not in _NAMES:
        return value if any(_PROVES[name](value, spot) for spot in spots) else None
    tries = [(value, spot) for spot in spots]
    if spots and not any(place_of(value, spot.words) for spot in spots):  # otherwise the label beside it has already spoken against it
        tries += [(value, spot) for spot in paper.spots(value)]
        cut = quote.strip(" .,;:")  # the value says more than its quote, so it is cut back to what the quote proves
        tries += [(cut, spot) for spot in spots if len(bare(cut)) >= 6 and bare(cut) in bare(value)]
    return next((as_printed(said, spot.words) for said, spot in tries if _PROVES[name](said, spot)), None)


# The value ----------------------------------------------------------------------

_SAYS_NOTHING = re.compile(  # a null in words, such as "N/A" or "Not stated in the document"
    r"(?i)[\W_]*(?:null|none|unknown|blank|n/?a|tb[dc]|to be (?:determined|confirmed)|(?:none|not|no \w+(?: \w+)?(?: is| was)?) "
    r"(?:applicable|available|stated|specified|provided|given|found|mentioned|named|shown|listed|known|indicated|identified)(?: (?:in|on|by) (?:the|this) [\w ]{3,30})?)?[\W_]*")


def _plain(name: str, value: object) -> object:
    """The value in the type the schema asks for. A ValueError means that it cannot be read that way."""
    if value is None:
        return None
    if isinstance(value, (bool, dict, list)):
        raise ValueError(name)
    text = re.sub(r"\s+", " ", _printable(str(value))).strip()
    if _SAYS_NOTHING.fullmatch(text):
        return None
    read = {"amount": _as_amount, "schedule_impact_days": _as_days, "date": _as_date, "approval_status": _as_status, "change_order_number": _as_number}.get(name)
    if read:
        return read(text)
    return (as_name(text) or text) if name == "requested_by" else text  # without the job title or the company behind the name


def _as_amount(text: str) -> float:
    if re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", text):
        number = float(text)
        if not math.isfinite(number):
            raise ValueError(text)
        return round(number, 2)
    sums = find_money(text, need_symbol=False)
    if len(sums) != 1:
        raise ValueError(text)
    return -sums[0].value if amount.direction(fold(text).text) < 0 < sums[0].value else sums[0].value


def _as_days(text: str) -> int:
    if re.fullmatch(r"[-+]?\d{1,4}(?:\.0+)?", text):
        return int(float(text))
    spans = find_days(text)
    count = spans[0].value if len(spans) == 1 else words_to_number(text)
    if count is None:
        raise ValueError(text)
    return -count if days.direction(fold(text).text) < 0 < count else count


def _as_date(text: str) -> str:
    found = find_dates(re.sub(r"T\d\d:?\d\d.*$", "", text))
    if len(found) != 1:
        raise ValueError(text)
    return found[0].value.isoformat()


def _as_status(text: str) -> str:
    if text.lower() in STATUSES:
        return text.lower()
    said = fold(text).text
    status = approval.verdict(said)
    if status is None or status == "approved" and re.search(r"\b(?:not|never|part\w*|only|pending|un\w+)\b", said):
        raise ValueError(text)
    return status


def _as_number(text: str) -> str | None:
    text = re.sub(r"^(?i:seq(?:uence)?|serial)\b[ .#]*(?=\d)", "", re.sub(r"[^A-Za-z0-9 ./#-]+", " ", text).strip(" ./#-"))
    return tidy_order_number(text) or text[:30].strip() or None


def _printable(text: str) -> str:
    """Without the halves of characters that a broken reply can hold."""
    return text.encode("utf-8", "replace").decode("utf-8")
