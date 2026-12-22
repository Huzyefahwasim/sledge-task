"""Who is meant at a place to sign: the role or the company, and never the person.

The notes about empty signature lines are kept with the results, so they say
"Mayor" where the form says "Ann Lee, Mayor".
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from .wording import VOCABULARY, fold

_POST = re.compile(
    r"(?:owner|(?:sub)?contractor|architect|engineer|builder|client|customer|homeowner|superintendent|manager|director|mayor|president|chair\w*|secretary|treasurer|clerk|auditor|admin(?:istrator)?|"
    r"inspector|consultant|commissioner|trustee|supervisor|representative|agent|vendor|supplier|officer|partner|lender|mortgagor|mortgagee|purchaser|buyer|seller|landlord|tenant)s?")
_PUBLIC = re.compile(
    r"\b(?:county|city|town|village|township|borough|district|university|college|schools?|authority|agency|departments?|dept|division|commission|council|board|committee|association|administration|bureau)\b")
_FIRM = re.compile(
    r"\b(?:construction|paving|builders|contracting|contractors|electric(?:al)?|mechanical|plumbing|roofing|engineering|engineers|architects|associates|consultants|consulting|services|group|partners|studio|"
    r"landscaping|company)\b|\b(?:inc|llc|pllc|llp|lp|ltd|corp(?:oration)?|co)$")
_NO_SIGNER = re.compile(r"\b(?:no|number|sum|price|amount|value|address|phone|project|contract|total|copy|copies|name|title|agenda)$")  # "City Contract Number"
_BESIDE_A_POST = VOCABULARY | set(
    "acting and area assistant asst attest authorised board building buildings capital chief city civil consent construction deputy district endorsed executive facilities finance first for general interim managing "
    "of office operations planning principal program projects public purchasing ratified regional resident reviewed school schools second senior structural surety the town vice village witness works".split())
_APPROVES = re.compile(r"(?:(?:approval|acceptance) )?(?:approved|accepted|agreed|authorized|recommended|reviewed|submitted|issued|executed|ratified)\b(?: (?:by|for)\b)?")
_BETWEEN = re.compile(r"\s*(?:,(?!\s*(?:inc|llc|pllc|llp|lp|ltd|l\.l\.c|p\.?c)\b)|[:;()|/]|_{2,}|\s{3}|\s-\s|\bfor(?: the)?\b)\s*", re.I)
_SMALL = r"(?:[A-Z&\d][\w.,'’&-]*|of|the|and|by|for|de|du|la)"
_IN_CAPITALS = re.compile(rf"{_SMALL}(?: {_SMALL}){{0,8}}")


def party_in(who: str) -> str:
    """The role or the company in the words at a place to sign, as "Mayor" in "Ann Lee, Mayor". Empty when only a person is named."""
    found = []
    for words, plain in _parts(who):
        text, known = " ".join(words), [_is_known(w) for w in plain]
        if _NO_SIGNER.search(fold(text).text):
            continue
        post = next((k for k, w in enumerate(plain) if _POST.fullmatch(w)), None)
        approves, body = _APPROVES.match(" ".join(plain)), _body(words, plain)
        if body or approves and all(known):
            found.append(body or text)
        elif post is not None:  # "Area Engineer Ann Lee" without the name
            first = next((k + 1 for k in range(post - 1, -1, -1) if not known[k]), 0)
            last = next((k for k in range(post + 1, len(plain)) if not known[k]), len(plain))
            found.append(" ".join(words[first:last]))
        elif approves:
            found.append(" ".join(words[: len(approves.group().split())]))  # "Approved by Ann Lee"
    return ", ".join(dict.fromkeys(re.sub(r"['’]s$", "", name) for name in found))


def is_only_a_post(text: str) -> bool:
    """True when nobody is named, as in "Project Manager, Capital Projects"."""
    return all(_is_known(w) for _, plain in _parts(text) for w in plain)


def _parts(who: str) -> Iterator[tuple[list[str], list[str]]]:
    """The words between commas and brackets, as printed and in small letters, without "signature" and "date"."""
    for part in _BETWEEN.split(who[:300]):
        text = re.sub(r"\b(?:authorized )?(?:signatures?(?: (?:of|for)(?: the)?)?|signed)\b|\bdated?\b", " ", part, flags=re.I).strip(" \t,-_*")
        words = (text if re.search(r"\b(?:inc|co|corp|ltd)\.$", text, re.I) else text.rstrip(". ")).split()
        yield words, [re.sub(r"['’]s$|\W", "", w.lower()) for w in words]


def _body(words: list[str], plain: list[str]) -> str:
    """The company or the public body in these words, "Mill County" in "Mill County Ann Lee". Empty for a person with a post, such as "City Engineer Ann Lee"."""
    text, bodies = " ".join(words), [k for k, w in enumerate(plain) if _FIRM.search(w) or _PUBLIC.search(w)]
    if not bodies or any(_POST.fullmatch(w) and not _FIRM.search(w) for w in plain) or not (_IN_CAPITALS.fullmatch(text) or all(map(_is_known, plain))):
        return ""
    behind = plain[bodies[-1] + 1:]
    named = len(behind) > 1 and not any(map(_is_known, behind)) and (bodies[-1] > 0 or _PUBLIC.search(plain[0]))
    return " ".join(words[: bodies[-1] + 1]) if named else text


def _is_known(word: str) -> bool:
    return word in _BESIDE_A_POST or not word or word.isdigit() or bool(_POST.fullmatch(word))
