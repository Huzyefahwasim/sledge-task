"""Whether a document says anything about a field at all.

A missing requester means little on a form that never speaks of one. It means a lot
when the word "requested" is on the page and nobody could be read next to it. The two
cases are counted apart, because the first is nearly always right and the second often
hides something that was missed.
"""

from __future__ import annotations

import re

from .evidence import Context, Reading
from .parse import find_dates
from .wording import fold

# Words, on folded text, that show a field is spoken of. Every change order has a project,
# a price and a description, so when one of those is missing it always counts as missed.
_ASKED_FOR = "".join(rf"(?<!\b{what} )" for what in ("pay", "payment", "amount", "expenditure", "expenditures", "funds", "days", "time", "extension", "action", "approval", "days are", "time is", "extension is"))  # "Days requested: 6" asks for days
_WORDS = {
    "contract_number": r"\b(?:sub)?(?:contract|agreement) (?:id )?no\b|\bcontract [a-z]{0,5}-?\d",
    "change_order_number": r"\b(?:change order|co|cor|pco|modification|amendment|variation|directive|order)\b.{0,12}\d",
    "requested_by": _ASKED_FOR + r"\brequest(?:ed|er|or|ing|s)?\b(?! (?:approval|for (?:payment|information|proposals?)))"
                    r"|\b(?:asked|asks|initiat(?:ed|or) by|originat(?:ed|or)|propos(?:ed|es) by|ordered by|instructed|wants?|wanted)\b",
    "schedule_impact_days": r"\b(?:days?|weeks?|time|schedule|completion)\b",
    "approval_status": r"\b(?:approv|sign|execut|accept|reject|declin|deni|void|cancel|withdr|pending|draft|await)\w*",
}
_WORDS = {name: re.compile(pattern) for name, pattern in _WORDS.items()}


def look_again(name: str, reading: Reading, context: Context) -> Reading:
    """Turn "absent" into "unread" when the document has a word about the field after all."""
    if reading.evidence != "absent":
        return reading
    if name in ("project_name", "description", "amount"):
        return Reading(None, "unread")
    for i, row in enumerate(context.rows):
        if context.part_of(i).kind != "log" and (find_dates(row.text) if name == "date" else _WORDS[name].search(fold(row.text).text)):
            return Reading(None, "unread", row.page, row.text[:300])
    return reading
