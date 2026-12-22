"""The rows of a file that are about another change order than ours.

A file can hold several forms one after the other, an older request behind the form, or
an email about the next change. What is said there does not count for ours.
"""

from __future__ import annotations

import re

from ..evidence import Context
from ..layout import Row
from ..sections import Section
from ..wording import fold
from .decisions import MENTIONED

_TITLE = re.compile(r"\W*(?:change order|change request|modification|variation)(?: no)?\W{0,2}0*(\d{1,4})\W*")


def bare(number: str | None) -> str:
    """ "PCO 014" as "14", to compare it with the number in a sentence."""
    return re.sub(r"^\D*0*", "", (number or "").lower())


def under_other_titles(rows: list[Row], own: str) -> set[int]:
    """The rows between the title of another change order and ours, for a file that shows one below the other."""
    found, ours, seen = set(), True, set()
    for i, row in enumerate(rows):
        title = _TITLE.fullmatch(fold(row.text).text)
        if title:
            ours = title[1] == own
            seen.add(title[1])
        if not ours:
            found.add(i)
    return found if own in seen else set()


def other_forms(context: Context, own: str) -> set[int]:
    """The rows of forms for other change orders. A stamp on one of those says nothing about ours."""
    return _others(context, own, ("form",), {own})


def about_others(context: Context, own: str) -> set[int]:
    """The rows of forms, letters and emails that name other change orders and never ours.

    A number that our own form mentions as well is the same change under the number of its request.
    """
    ours = {number for part in context.parts if part.kind == "primary" for number in _named(context, part)}
    return _others(context, own, ("form", "message", "cover", "plain"), {own, *ours})


def _others(context: Context, own: str, kinds: tuple[str, ...], ours: set[str]) -> set[int]:
    if not own or not any(part.kind == "primary" for part in context.parts):
        return set()
    found = under_other_titles(context.rows, own)
    for part in context.parts:
        named = _named(context, part)
        if part.kind in kinds and named and not named & ours:
            found.update(range(part.start, part.end))
    return found


def _named(context: Context, part: Section) -> set[str]:
    return {number for row in context.rows[part.start: part.end] for number in MENTIONED.findall(fold(row.text).text)}
