"""When two readers really say the same.

fields.same() scores an answer, so it lets a slip of the scanner pass. Here it is about
a value that is reported without anybody looking at it. A number, a direction or a
"not" that only one of the two has makes them two different answers. One description
may say less than the other, so there a number or a direction has to be a different one.
"""

from __future__ import annotations

import re
import unicodedata

from .fields import same
from .parse import NUMBER_WORDS, ORDINALS, words_to_number

_ROMAN = {"ii": "2", "iii": "3", "iv": "4", "vi": "6", "vii": "7", "viii": "8", "ix": "9"}
_AFTER_A_NOUN = r"(?:phase|stage|part|section|unit|building|block|lot|package|area|zone|level|floor|bay|wing|tower|parcel|segment|area)"
_DIRECTION = {
    "n": "north", "s": "south", "e": "east", "w": "west", "northern": "north", "southern": "south", "eastern": "east", "western": "west",
    "inside": "interior", "outside": "exterior", "top": "upper", "bottom": "lower",
} | {w: w for w in ("north", "south", "east", "west", "northeast", "northwest", "southeast", "southwest", "upper", "lower", "left", "right", "interior", "exterior", "eastbound", "westbound", "northbound", "southbound")}
_WORD = re.compile(r"[^\W_]+")
_NOT = {"not", "no", "never", "without", "nor", "neither", "cannot", "non", "except", "excluding"}
FILLER = {"the", "a", "an", "and", "of", "to", "in", "on", "at", "for", "is", "was", "it", "by", "with", "from", "as", "that", "this", "be", "are", "we", "or", "any", "all", "been", "has", "have", "will", "yet", "so", "than", "then"}


def agree(name: str, a: object, b: object) -> bool:
    """Whether two readers gave the same value for a field, so that nobody has to look."""
    if a is None or b is None:
        return a is None and b is None
    if name == "contract_number":
        return _number(a) == _number(b)
    if name == "change_order_number":
        return _without_zeros(_number(a)) == _without_zeros(_number(b))
    if name in ("project_name", "requested_by"):
        return _same_name(name, str(a), str(b))
    return same(name, a, b) and not (name == "description" and opposed(str(a), str(b)))


def _number(text: object) -> str:
    """Letters and digits, with "-" for whatever separates two digits, so that 12-34 is not 123-4."""
    text = re.sub(r"(?<=\d)[^A-Z0-9]+(?=\d)", "-", re.sub(r"REV(?:ISION)?", "R", str(text).upper()))
    return re.sub(r"[^A-Z0-9-]|(?<!\d)-|-(?!\d)", "", text)


def _without_zeros(number: str) -> str:
    """"PCO014" and "PCO14" are the same change order."""
    return re.sub(r"^([A-Z]*)0+(?=\d)", r"\1", number)


def _without_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def words_of(text: str) -> list[str]:
    """The words of a text in lower case, without accents, and with numbers in digits."""
    text = _without_accents(text)
    text = re.sub(r"n['\u2019]t\b", " not", re.sub(r"\bcan ?not\b", "can not", text.lower().replace("&", " and ")))
    text = NUMBER_WORDS.sub(lambda m: str(words_to_number(m[0])), re.sub(r"\bno\b\W*(?=\d)", "number ", text))
    text = re.sub(rf"\b({_AFTER_A_NOUN}) (i|v|x)\b", lambda m: f"{m[1]} {dict(i=1, v=5, x=10)[m[2]]}", text)
    words = re.findall(r"\d+(?:[.,/-]\d+)*[a-z]{0,2}|[a-z]+", re.sub(r"['\u2019]s?\b", "", text))
    return [_ROMAN.get(w) or str(ORDINALS.get(w) or re.sub(r"(?<=\d)(?:st|nd|rd|th)$|(?<=\d),(?=\d{3})", "", w).lstrip("0") or "0") if w[0].isdigit() or w in _ROMAN or w in ORDINALS else w for w in words]


def _same_name(name: str, a: str, b: str) -> bool:
    """True when two names differ at most in letters that a scanner mixes up, or in words that tell nothing apart."""
    first, second = words_of(a), words_of(b)
    if first == second:
        return True
    if _telling(first) != _telling(second):
        return False
    a, b = (_without_accents(text.replace("&", " and ")) for text in (a, b))
    if look_alike(a, b):
        return True
    fewer, more = sorted(([_alike(w) for w in _WORD.findall(text)] for text in (a, b)), key=len)
    rest = iter(more)
    return same(name, a, b) and all(any(_same_word(word, other) for other in rest) for word in fewer)


def look_alike(a: str, b: str) -> bool:
    """True when two names have the same letters, give or take case, punctuation and what a scanner mixes up."""
    first, second = ("".join(map(_alike, _WORD.findall(text))) for text in (a, b))
    return first == second


def _telling(words: list[str]) -> list[str]:
    """What tells two similar names apart: numbers, single letters behind "Phase" or "Block", directions and a "not"."""
    named = {w for noun, w in zip(words, words[1:]) if re.fullmatch(_AFTER_A_NOUN, noun) and len(w) == 1}
    return sorted(_DIRECTION.get(w, w) for w in words if w[0].isdigit() or w in _DIRECTION or w in _NOT or w in named)


def _alike(word: str) -> str:
    """The word in a form in which letters that a scanner mixes up count as the same. The first letter has to be right, so "Bill" and "Hill" stay two names."""
    rest = word[1:].lower().replace("rn", "m").replace("vv", "w").replace("cl", "d")
    return word[:1].lower().translate(str.maketrans("i150", "llso")) + rest.translate(str.maketrans("ebui150", "chnllso"))


def _same_word(a: str, b: str) -> bool:
    return a == b or min(len(a), len(b)) == 1 and a[0] == b[0]  # "D." for "Dana"


# Opposites ----------------------------------------------------------------------

_AGAINST = [(re.compile(rf"(?:{a})$"), re.compile(rf"(?:{b})$")) for a, b in (
    (r"add(?:s|ed|ing)?|install\w*|furnish\w*|provid\w+", r"delet\w+|remov\w+|omit\w*|eliminat\w+"),
    (r"increas\w+|rais(?:e|es|ed|ing)|enlarg\w+|widen\w*|lengthen\w*|deepen\w*", r"decreas\w+|reduc\w+|lower(?:ed|s|ing)|narrow\w*|shorten\w*"),
    (r"open(?:s|ed|ing)?", r"clos(?:e|es|ed|ing)"), (r"approv\w+|accept\w*", r"reject\w*|den(?:y|ied)|declin\w+"),
)]
_REPLACED, _TAKEN_OUT, _PUT_IN = re.compile(r"(?:replac\w+|swap\w*|exchang\w*|substitut\w+)$"), re.compile(r"(?:delet\w+|remov\w+|omit\w*|eliminat\w+)$"), re.compile(r"(?:add\w*|install\w*|furnish\w*|provid\w+|new|put)$")
_END = r"(?=$| (?:because|since|so|as|due|and|which|that|where)\b)"
_SWAPS = [re.compile(p) for p in (
    rf"\bsubstitut\w* (?P<new>.{{3,60}}?) for (?P<old>.{{3,60}}?){_END}",
    rf"\b(?:replac\w+|swap\w*|exchang\w*|chang\w+|switch\w*|convert\w*)(?: out)?(?: from)? (?P<old>.{{3,60}}?) (?:with|for|to|by|into) (?P<new>.{{3,60}}?){_END}",
    rf"(?P<new>.{{3,60}}?)\W+(?:in place of|instead of|in lieu of|rather than|replac(?:es|ing)|(?:is|are) used for) (?P<old>.{{3,60}}?){_END}",
)]


def opposed(a: str, b: str) -> bool:
    """True when one text says the opposite of the other, such as "add" for "delete", or drops a "not"."""
    first, second = words_of(a), words_of(b)
    for up, down in _AGAINST:
        ways = [(any(up.match(w) for w in words), any(down.match(w) for w in words)) for words in (first, second)]
        if set(ways) == {(True, False), (False, True)}:
            return True
    replaced = [any(_REPLACED.match(w) for w in words) for words in (first, second)]
    only_out = [any(_TAKEN_OUT.match(w) for w in words) and not any(_PUT_IN.match(w) for w in words) for words in (first, second)]
    if replaced[0] and not replaced[1] and only_out[1] or replaced[1] and not replaced[0] and only_out[0]:
        return True
    sides = [{_DIRECTION[w] for w in words if w in _DIRECTION} for words in (first, second)]
    if sides[0] - sides[1] and sides[1] - sides[0]:
        return True
    return _one_is_denied(first, second) or _counts_differ(first, second) or _swapped(first, second)


def _one_is_denied(first: list[str], second: list[str]) -> bool:
    """True when a word stands behind a "not" in one text and without it in the other."""
    said, denied = zip(*(_said_and_denied(words) for words in (first, second)))
    return bool((denied[0] - said[0]) & (said[1] - denied[1]) or (denied[1] - said[1]) & (said[0] - denied[0]))


def _said_and_denied(words: list[str]) -> tuple[set[str], set[str]]:
    said, denied = set(), set()
    for i, word in enumerate(words):
        if len(word) > 2 and word not in FILLER and word not in _NOT and not word[0].isdigit():
            near = [w for w in words[max(0, i - 4): i] if w not in FILLER][-2:]
            (denied if any(w in _NOT for w in near) else said).add(word[:5])
    return said, denied


def _counts_differ(first: list[str], second: list[str]) -> bool:
    """True for "add 3 valves" and "add 2 valves"."""
    counts = [{(words[i + 1][:5], w) for i, w in enumerate(words[:-1]) if w[0].isdigit() and len(words[i + 1]) > 2 and not words[i + 1][0].isdigit()} for words in (first, second)]
    return any(noun == other and count != another and (noun, count) not in counts[1] and (other, another) not in counts[0] for noun, count in counts[0] for other, another in counts[1])


def _swapped(first: list[str], second: list[str]) -> bool:
    """True when the old thing in one text is the new thing in the other."""
    changes = [_old_and_new(" ".join(words)) for words in (first, second)]
    if None in changes:
        return False
    (old, new), (older, newer) = changes
    return bool(old & newer and new & older)


def _old_and_new(text: str) -> tuple[set[str], set[str]] | None:
    m = next((m for m in (pattern.search(text) for pattern in _SWAPS) if m), None)
    if not m:
        return None
    old, new = ({w[:5] for w in m[side].split() if w not in FILLER} for side in ("old", "new"))
    return old - new, new - old
