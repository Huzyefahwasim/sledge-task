"""Whether a description says what the document says."""

from __future__ import annotations

import re

from ..agreement import FILLER, opposed, words_of
from ..labels import is_label
from ..quotes import Printed, Spot, bare, numbers
from ..readers.sentences import the_delay, the_work, work_words
from .setting import lies_aside

_DENIED = re.compile(r"\b(?:n[o0]t?|never|without|(?:do|does|did|ca|wo|is|are|was|were|has|have|had|should|would|could)n['\u2019]?t)\b", re.I)
_BECAUSE = re.compile(r"\b(?:because|due to|since|as a result of|in order to|so that|owing to|caused by)\b(.*)$", re.I | re.S)


def proves_description(value: str, spots: list[Spot], paper: Printed) -> bool:
    """True when the quote is there, the words of the description are too, and it does not turn the sentence around."""
    here = [spot for spot in spots if not lies_aside(spot)]
    words = re.findall(r"[^\W\d_]{3,}", value)
    if not here or len(words) < 2 or len(words) < 7 and is_label(value) or not _has_the_words(value, paper):
        return False
    reason = _BECAUSE.search(value)
    if reason and not _has_the_words(reason[1], paper, share=1.0) or not reason and not _tells_what_changes(value):
        return False
    return not all(opposed(value, spot.passage) for spot in here)


def _tells_what_changes(value: str) -> bool:
    """False for a sentence about the price, the time or an answer, such as "Please let me know if we can go ahead.", and for a list of names."""
    return bool(work_words(value) or the_delay(value) or the_work(value) and len(re.findall(r"(?<![\w.@])[a-z]{3,}\b", value)) > 1)


def holds_description(value: str, spots: list[Spot], paper: Printed) -> bool:
    """True when the quote is there and the description says it with the words and the numbers of the document, put together in its own way."""
    here = [spot for spot in spots if not lies_aside(spot)]
    if not here or len(value.split()) < 2 or is_label(value) or not _has_the_words(value, paper, share=0.6):
        return False
    denied = [part for part in re.split(r"[.;,]\s|\b(?:because|but|and)\b", value) if _DENIED.search(part)]
    return all(bare(part) in paper.bare for part in denied) or any(_DENIED.search(spot.passage) for spot in here) if denied else not all(_DENIED.search(spot.words) for spot in here)


def _has_the_words(text: str, paper: Printed, share: float = 0.8) -> bool:
    """A description is often put together from a few places, so it is held against the whole document. Every number has to be there."""
    words = [bare(w) for w in re.findall(r"[^\W\d_]{3,}", text) if w.lower() not in FILLER]
    if sum(w in paper.bare or paper.has_nearly(w) for w in words) < share * len(words):
        return False
    counted = [w for w in words_of(text) if w[0].isdigit() and w != "1"]
    return all(n in paper.bare for n in numbers(text)) and (not counted or set(counted) <= set(words_of(paper.text)))
