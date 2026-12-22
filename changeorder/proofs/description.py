"""Whether a description says what the document says."""

from __future__ import annotations

import re

from ..agreement import FILLER, opposed, words_of
from ..labels import is_label
from ..quotes import Printed, Spot, bare, numbers
from .setting import lies_aside

_BECAUSE = re.compile(r"\b(?:because|due to|since|as a result of|in order to|so that|owing to|caused by)\b(.*)$", re.I | re.S)


def proves_description(value: str, spots: list[Spot], paper: Printed) -> bool:
    """True when the quote is there, the words of the description are too, and it does not turn the sentence around."""
    here = [spot for spot in spots if not lies_aside(spot)]
    words = re.findall(r"[^\W\d_]{3,}", value)
    if not here or len(words) < 2 or len(words) < 7 and is_label(value) or not _has_the_words(value, paper):
        return False
    reason = _BECAUSE.search(value)
    if reason and not _has_the_words(reason[1], paper, share=1.0):
        return False
    return not all(opposed(value, spot.passage) for spot in here)


def _has_the_words(text: str, paper: Printed, share: float = 0.8) -> bool:
    """A description is often put together from a few places, so it is held against the whole document. Every number has to be there."""
    words = [bare(w) for w in re.findall(r"[^\W\d_]{3,}", text) if w.lower() not in FILLER]
    if sum(w in paper.bare or paper.has_nearly(w) for w in words) < share * len(words):
        return False
    counted = [w for w in words_of(text) if w[0].isdigit() and w != "1"]
    return all(n in paper.bare for n in numbers(text)) and (not counted or set(counted) <= set(words_of(paper.text)))
