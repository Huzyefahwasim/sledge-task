"""Whether quoted words prove who asked for a change.

A label or a sentence can say it. In a letter, an email or a chat it is the one who
writes, or the one written to when the text says "you asked us to". A name that only
stands on the page, as the contractor, the owner or a signer, asked for nothing.
"""

from __future__ import annotations

import re

from ..labels import is_label_of
from ..parse import find_dates
from ..quotes import Spot, bare
from ..readers.messages import ASKING
from ..readers.requester import as_name
from ..sections import Section
from ..wording import any_of, fold
from .names import PARTY, place_of
from .setting import lies_aside, speaks_of_another

_ANOTHER_PERSON = re.compile(
    rf"\b(?:to|cc|bcc|attn|attention|copies|distribution|{PARTY}(?:'s)?(?: (?:name|representative|rep|firm|company|of record|project manager))?|(?:prepared|checked|approved|accepted|issued|signed|reviewed|entered|received|drawn|authorized|recommended|written|done|measured|priced|estimated|installed|inspected|designed)(?: by)?|^\W*by|"
    rf"witness|notary|installer|buyer|salesperson|president|mayor|clerk|director|surveyor|driver|(?:crew )?leader|discussed with|works? for|contratista|propietario|arquitecto|ingeniero|"
    rf"title|address|company|firm|signature|name|contact|phone|project|job|contract|dear)(?: (?:\(|and address|name|information)[^:]*)?$")
_ASK = r"(?:ask(?:s|ed|ing)?|request(?:s|ed|ing)?|want(?:s|ed)?|need(?:s|ed)?|would like|order(?:s|ed)|propos(?:es|ed|ing)|initiat(?:es|ed)|originat(?:es|ed)|direct(?:s|ed)|instruct(?:s|ed)|decided|chose|prefers?|(?:told|tells) (?:me|us|him|her|them|the crew)|(?:said|says) (?:to|that (?:we|i|he|she) (?:should|wants?)))"
_ASKS = any_of(
    r"^\W*(?:\([^)]*\)|[^,;.]{3,40},|(?:from|at|with|of) (?:[\w.&'-]+ ){1,5}?)?\W*(?:\w+ (?:and|to) |(?:who|has|have|had|is|was|here|also|just|called|emailed|wrote|says?|said|told (?:me|us)|\w+ly) )*"
    rf"{_ASK}\b", r"^[^,;]{0,40}\bwants\b")
_IS_ASKED = re.compile(r"\W*(?:(?:has|have|had|also|then|now) )*(?:is|are|was|were|be|been)(?: \w+ly)? (?:asked|requested|ordered|directed|instructed|told|needed|wanted)\b")
_HIS_REQUEST = re.compile(r"^['\u2019]?s?['\u2019]? (?:\w+ )?(?:requests?|direction|instructions?)\b")
_ASKED_BY = re.compile(
    rf"\b(?:at the request of|(?:requested|req'?d|ordered|asked(?: for)?|initiated|originated|proposed|suggested|directed|instructed|told|submitted|put forward|raised|wanted|called for)(?: (?:by|via|over|in) (?:e-?mail|phone|telephone|letter|text|writing))? by|originated (?:with|from)|request (?:from|of|by|(?:came|comes|received) from)|"
    rf"(?:at|per|by|on|under|upon) (?:the )?(?:direction|directive|order|instructions?) (?:of|from)|who (?:requested|asked for|ordered|proposed) (?:it|this|(?:the|this) (?:change|work|extra))|(?:requesting|originating|initiating) (?:party|person|dept|department|office)|"
    rf"change (?:came|comes) from|on behalf of|request ?\(|requested|submitted|initiat(?:or|ed)|applicant|requisitioner|originator|requester|submitter)(?: ?/ ?(?:date|title|company|name))?(?:\W+(?:the|our|your|mr|mrs|ms|dr|{PARTY})\b)*\W*$")
_BY_ROLE = re.compile(rf"\b{PARTY}$")
_PER = re.compile(r"(?:^|\W)(?:as )?per$")
_A_TITLE = re.compile(r"(?:^|\s)(?:mr|mrs|ms|dr|prof|rev|hon|sir|chief|captain|capt|lieutenant|lt|sergeant|sgt|judge|mayor|father|sister)$")
_ANOTHER_BOX = re.compile(r"\b(?:other|others|name|specify)\b[ ,:(]*(?:name|specify)?$")
_TURNED = re.compile(r"\b([A-Z][\w'\u2019-]+), ([A-Z][\w'\u2019.-]+)")  # "Whitlock, Dana"


def proves_requester(value: str, spot: Spot) -> bool:
    """True when the quoted words say that this person or company asked for the change."""
    if lies_aside(spot) or speaks_of_another(spot):
        return False
    for words in (spot.words, _TURNED.sub(r"\2 \1", spot.words)):
        place = place_of(value, words)
        if place and (_is_said_to_ask(words, *place, spot) or _asks_in_a_message(value, words, place[0], spot)):
            return True
    return False


def holds_requester(value: str, spot: Spot) -> bool:
    """True when the name is in the quoted words and they do not give it another part: "SOLICITADO POR   Rigoberto Valdovinos"."""
    place = place_of(value, spot.words)
    if lies_aside(spot) or speaks_of_another(spot):
        return False
    if not place:
        return _asks_by_another_name(value, spot)
    if re.search(r"(?i)/ ?s ?/", f"{spot.lead}{spot.words[:place[0]]}".rpartition("\n")[2]):
        return False  # somebody who signs, or the company that he signs for
    label = spot.named(place[0], spot.words).rstrip(" ,")
    return not _ANOTHER_PERSON.search(label) and not _IS_ASKED.match(spot.rear(place[1], spot.words)) and not (_SENDS.search(label) and _somebody_else_asked(spot))


_SHORT_FOR_HIM = re.compile(
    rf"\b((?i:{PARTY})|[A-Z][\w'\u2019-]{{2,}}) (?:(?:has|have|had|is|also) )*(?:asks?|asked|asking|requests?|requested|requesting|wants?|wanted)\b(?! (?:about|that|to see|payment)\b)")


def _asks_by_another_name(value: str, spot: Spot) -> bool:
    """True for Ruddock Pipeline, Inc. when "Ruddock" or "The contractor" asks, and another line has the whole name or gives it for that party."""
    lines, whole = [fold(line).text for line in spot.paper.text.split("\n") if bare(value) in bare(line)], fold(value).text.split()
    return any(
        word in (whole[0], whole[-1]) or re.match(rf"\W*{re.escape(word)}\b", line)
        for m in _SHORT_FOR_HIM.finditer(spot.words) for word in [fold(m[1]).text] for line in lines)


def _is_said_to_ask(words: str, start: int, end: int, spot: Spot) -> bool:
    """True when the label, the heading or the words around a name say that this person asked."""
    front = words[:start]
    title = _A_TITLE.search(fold(front).text.rstrip(" ."))
    if title:
        front = front[: len(front.rstrip(" .")) - len(title[0].strip())]  # "Requested by   Chief Ann Lee"
    label = spot.named(len(front), words)
    if _asks_for_the_name(label) or _asks_for_the_name(spot.wrapped_label(len(front), words)) or _ASKED_BY.search(spot.front(len(front), words)):
        return True
    if _PER.search(label) and not re.match(r"['\u2019]?s\b", spot.rear(end, words)):
        return True  # "Use ductile iron, per Dana Whitlock", but not "per Dana Whitlock's drawing"
    rear, with_a_role = spot.rear(end, words), re.search(r"[a-z] \(?\Z", front) and _BY_ROLE.search(label.rstrip(" ("))  # "Owner Dana Whitlock asked for"
    if _HIS_REQUEST.search(rear) or _ASKS.search(rear) and not _IS_ASKED.match(rear) and (with_a_role or not _ANOTHER_PERSON.search(label)):
        return True
    over = [*spot.paper.above(spot.places[0][0]).split("\n"), spot.heading(len(front), words), re.split(r"\[", spot.lines[0])[0]]
    return bool(_ANOTHER_BOX.search(label)) and any(_asks_for_the_name(fold(line).text) for line in over)


def _asks_for_the_name(label: str) -> bool:
    """True for folded words such as "requested by" or "at the request of the owner"."""
    return is_label_of("requested_by", label) or bool(_ASKED_BY.search(label))


# Letters, emails and notes ------------------------------------------------------

_A_REQUEST = any_of(
    r"\bchange (?:order )?(?:request|proposal)\b", r"\brequest for (?:a )?change\b", r"\b(?:please|kindly)\b", r"\b(?:can|could|may) (?:you|we|i)\b|\bwould it be\b", r"\bneed to\b", r"\b(?:we|i) (?:would|will|must|proposed?|need|want|have to|request|ask|seek|recommended?|suggest)\b",
    r"\bok (?:for|with) you\b|\bok to (?:proceed|go)\b|\byour (?:approval|ok|go ahead|signature)\b|\bif you agree\b|\bsign (?:off|below|here|and return)\b", r"\b(?:our|my) (?:proposal|price|request|quote)\b", r"\blet (?:me|us) know\b", r"\blet'?s (?:go with|use|do|change)\b|\bgo ahead and\b",
    r"\b(?:have|has) decided\b")
_AN_ANSWER = any_of(  # and no request of the writer
    r"\b(?:enclosed|attached)\b.{0,60}\b(?:signed|executed|approved)\b", r"\b(?:we|i) (?:hereby )?(?:have )?(?:approved?|accept(?:ed)?|authorized?|reject(?:ed)?|den(?:y|ied)|decline)\b", r"\byour (?:\w+ ){0,3}request (?:is|was|has been)\b",
    r"\b(?!(?:we|i|you|have|has|had|been|are|is|was|were|and)\b)\w+ (?:has |have )?(?:asked|told|directed|instructed) (?:us|me)\b")
_YOU_ASKED = any_of(
    r"\byou (?:\w+ )?(?:asked|requested|wanted|ordered|called for|told us|directed|instructed)\b", r"\b(?:per|at|on|following|to|for) your (?:\w+ ){0,2}request\b", r"\bas you (?:asked|requested|wanted)\b", r"\byour request\b(?! for (?:information|payment))")
_HE_ASKS = re.compile(rf"\b(?:he|she|they)(?:'d)? (?:\w+ ){{0,2}}?{_ASK}\b|\b(?:wants|asked (?:us|me|for|to|if|that))\b")
_TALKED = re.compile(r"\b(?:call(?:ed)?|talk(?:ed)?|spoke|conversation|meeting|met|visit|voicemail|message|text|note)\b(?: (?:w|with|from|to|by))?\W*$")
_BEFORE_AN_ADDRESS = r"(?:\W+[^:<]{2,40}<\W*)?"  # "To: Dana Whitlock <dana@whitlock.example>"
_GREETED = re.compile(rf"^(?:to|dear|hi|hello|hey|attn|attention|good (?:morning|afternoon)|morning)(?: (?:mr|mrs|ms|dr))?{_BEFORE_AN_ADDRESS}$")
_COPIED = re.compile(r"^\W*b?cc\b")
_SENDS = re.compile(rf"\b(?:from|sender){_BEFORE_AN_ADDRESS}$")
_GREETING = re.compile(r"^\W*(?:dear|hi|hello|hey|good (?:morning|afternoon)|to whom|gentlemen|ladies|(?:mr|mrs|ms) \w+)\b")
_CLOSING = re.compile(r"^\W*(?:sincerely|regards|best|(?:best|kind|warm) regards|(?:very truly )?yours|cordially|respectfully|(?:many )?thank(?:s| you)|thx|cheers)\b")
_STAMP = re.compile(r"\b\d{1,2}[:.]\d\d\b|@")
_FIRM = re.compile(r"\b(?:Inc|LLC|Ltd|Co|Corp|Company|LLP|Contractors|Construction)\b\.?|^[^a-z]*$")


def _asks_in_a_message(value: str, words: str, start: int, spot: Spot) -> bool:
    """True for the writer of a message that asks for a change, or for the reader when it says "you asked"."""
    context, row = spot.paper.context, spot.row
    if row is None:
        return False
    part, label = context.part_of(row), spot.named(start, words)
    lines = [context.rows[i].text.strip() for i in range(part.start, part.end)]
    first, last = _message_at(lines, row - part.start)
    said, at = fold(" ".join(lines[first:last])).text, row - part.start - first
    is_reader = bool(_GREETED.search(label)) or _is_in_the_address(lines[first:last], at)
    if _YOU_ASKED.search(said):
        return is_reader
    if _TALKED.search(spot.front(start, words)):
        return bool(_HE_ASKS.search(said))
    if is_reader or _COPIED.search(label) or _AN_ANSWER.search(said) or not (ASKING.search(said) or _A_REQUEST.search(said)):
        return False
    if part.sender:
        return place_of(value, part.sender) is not None
    return _SENDS.search(label) is not None or _is_the_writer(lines[first:last], at, part, spot.label(start, words) if spot.names_in_front(start, words) else "")


def _somebody_else_asked(spot: Spot) -> bool:
    """True when the message of a writer says "you asked us to", or only answers a request."""
    part = spot.paper.context.part_of(spot.row)
    lines = [spot.paper.context.rows[i].text.strip() for i in range(part.start, part.end)]
    first, last = _message_at(lines, spot.row - part.start)
    said = fold(" ".join(lines[first:last])).text
    return bool(_YOU_ASKED.search(said) or _AN_ANSWER.search(said))


def _message_at(lines: list[str], at: int) -> tuple[int, int]:
    """The first and the last line of the message that a line belongs to. In a chat every message starts with a name and the time."""
    heads = [i for i, line in enumerate(lines) if _is_a_head(line)]
    if len(heads) < 2:
        return 0, len(lines)
    return max((i for i in heads if i <= at), default=0), min((i for i in heads if i > at), default=len(lines))


def _is_a_head(line: str) -> bool:
    """True for "Dana Whitlock, 8:14 AM"."""
    return len(line) < 60 and bool(re.match(r"[A-Z][\w.'\u2019-]*(?: [A-Z][\w.'\u2019-]*){0,3}\W{1,5}\S", line)) and bool(_STAMP.search(line)) and not re.match(r"(?i)(?:to|cc|from|sent|subject|date|time|phone|tel)\b", line)


def _is_in_the_address(lines: list[str], at: int) -> bool:
    """True for a name between the head of a letter and its greeting."""
    greeting = next((i for i, line in enumerate(lines) if _GREETING.match(fold(line).text) and len(line) < 60), None)
    return greeting is not None and at < greeting and not _STAMP.search(lines[at])


def _is_the_writer(lines: list[str], at: int, part: Section, in_front: str) -> bool:
    """True for a name over a message together with the time, or for the first person who signs below it."""
    if _STAMP.search(lines[at]) or at + 1 < len(lines) and _STAMP.search(lines[at + 1]) and len(lines[at + 1]) < 40:
        return at < 3
    if sum(line == lines[at] for line in lines) > 1:
        return True  # a chat without the time has the name of the writer over every message
    if re.search(r"[a-z]{2}", in_front) and not _CLOSING.match(in_front):
        return False  # "Contractor: Ivo Brandt"
    closing = next((i for i in range(at, max(-1, at - 9), -1) if _CLOSING.match(fold(lines[i]).text)), None)
    is_a_letter = part.kind != "primary" or any(_GREETING.match(fold(line).text) and len(line) < 60 for line in lines[:at])
    if closing is None and (at < len(lines) - 3 or not is_a_letter):
        return False
    body = next((i for i in range(at - 1, -1, -1) if len(lines[i].split()) > (3 if closing is not None and i < closing else 7)), None)
    if body is None or closing is not None and body > closing:
        return False
    above = [line for line in lines[(body if closing is None else closing) + 1: at] if as_name(line)]
    below = [line for line in lines[at + 1: at + 4] if as_name(line) and not find_dates(line)]
    if _FIRM.search(lines[at]):
        return not above and all(_FIRM.search(line) for line in below)  # the person who signs for the company counts
    return all(_FIRM.search(line) for line in above)
