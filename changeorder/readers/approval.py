"""Approval: approved, pending, rejected, void, or nothing said.

The strongest evidence is somebody saying it: a VOID stamp, a ticked box, a status
line, "the district is rejecting COR 022". Without that the signature lines decide.
All signed means approved, anything less means pending.

Three modules do the reading: decisions.py knows what a sentence says, choices.py which
box is ticked, and signers.py who has signed. This one finds status lines and stamps
and weighs it all. Words about other change orders in the same file do not count.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import replace
from datetime import date

from ..evidence import Candidate, Context, Reading, sentences, settle
from ..labels import below, is_header
from ..layout import Cell, Row
from ..parse import MONTHS, find_dates, find_money
from ..wording import any_of, fold, options, ticked
from .choices import Choice, choices
from .decisions import ADVISER, BLANK_BEHIND, BODY, CONTRACTOR_ONLY, EITHER, KIND, MENTIONED, ONE_MISSING, TO_COME, TO_SIGN, about_another, depends, said_in
from .other_orders import bare, other_forms, under_other_titles
from .signers import PARTY, is_signer_heading, signature_lines, signs_below


# Which rows are about our change order ----------------------------------------------

_NUMBER_HEADING = re.compile(r"(?:(?:change )?(?:order|request)|modification|co|cor|pco|vo|item)?(?: ?no)?")
_LISTED = re.compile(r"\W*(?:(?:change order|co|cor|pco|vo)\W{0,2})?(?:no\W{0,2})?0*(\d{1,4}[a-z]?(?:r\d)?)\W*")


def _under(heading: Cell, row: Row) -> str:
    """The text of a row that stands in the column of a heading."""
    apart = {max(cell.x0 - heading.x1, heading.x0 - cell.x1): cell.text for cell in row.cells}  # below zero when one is over the other
    return apart[min(apart)] if min(apart) < 5 else ""


def _listed(rows: list[Row], own: str) -> dict[int, str]:
    """The number of every line in a list of change orders, such as "3   Extra fill   $2,000.00   Approved"."""
    found: dict[int, str] = {}
    for i, row in enumerate(rows):
        numbers = next((c for c in row.cells if _NUMBER_HEADING.fullmatch(fold(c.text).text.strip(" .:"))), None) if is_header(row) else None
        lines: dict[int, str] = {}
        for j in range(i + 1, len(rows)) if numbers else ():
            number = _LISTED.fullmatch(fold(_under(numbers, rows[j])).text)
            if rows[j].page != row.page or not number and len(rows[j].cells) > 1:
                break
            if number:  # without one it is the rest of the line above
                lines[j] = number[1]
        if len(lines) > 1 or own and own not in lines.values():
            found.update(lines)
    return found


def _sent(context: Context, row: int) -> tuple[date, int] | None:
    """When the message was sent that a row belongs to. Of two on the same day the upper one is the answer."""
    message = next((p for p in reversed(context.parts) if p.kind == "message" and p.start <= row), None)
    return (message.sent, -message.start) if message and message.sent else None


def _in_order(context: Context, found: list[Candidate], early: list[Candidate]) -> tuple[list[Candidate], list[Candidate]]:
    """The same candidates in the light of when the messages were sent. A later answer settles a question, and a later question casts doubt on an answer."""
    answers = [sent for c in found if c.value != "pending" and c.basis != "contested" and (sent := _sent(context, c.row))]
    questions = [sent for c in found + early if c.value == "pending" and (sent := _sent(context, c.row))]

    def still(c: Candidate) -> Candidate | None:
        sent, others = _sent(context, c.row), answers if c.value == "pending" else questions
        if not sent or not others or sent >= max(others):
            return c
        return None if c.value == "pending" else replace(c, basis="contested")

    return list(filter(None, map(still, found))), list(filter(None, map(still, early)))


# A status line, a ticked box or a decision label ---------------------------------

_STATUS = {
    "void": re.compile(r"\b(?:void(?:ed)?|cancell?ed|withdrawn|superseded|rescinded|replaced by)\b"),
    "rejected": re.compile(
        r"\b(?:reject(?:ed)?|refused?|den(?:y|ied)|declined?|disapproved?|not (?:approved|accepted|ratified|authorized)(?! yet)|(?:turned|voted) down"
        r"|(?:(?:do|does|did|will|would) not|can ?not|(?:do|does|did|wo|ca)n['’]t) (?:approve|accept|authorize)|not proceeding)\b"),
    "pending": re.compile(
        r"\b(?:pending|draft|waiting|awaiting|under review|(?:re)?submitted|proposed|in review|not yet (?:approved|accepted|executed|signed|issued)|not (?:approved|accepted) yet|not (?:executed|signed)"
        r"|to be (?:approved|accepted|executed|signed)|open|needs? pricing|to board|for (?:review|approval)|held|on hold|tabled|deferred"
        r"|unsigned|unapproved|outstanding|part(?:ial)?ly (?:approved|executed|signed)|approval (?:requested|required|needed|in (?:progress|process)))\b"),
    "approved": re.compile(r"\b(?:approved?|executed|accept(?:ed)?|ratified|authorized|signed|granted|all signatures)\b"),
}
_NOT_QUITE = re.compile(  # "Approved pending signature", "Signed by contractor, waiting for owner"
    r"\b(?:approved|accepted|signed)(?: (?!the\b|an?\b|all\b|no\b)[\w'’]+){0,4}?,? (?:but |and )?(?:still |now )?(?:(?:pending|awaiting|waiting)\b|subject to (?:\w+ ){0,3}(?:approval|signatures?|ratification|funding)\b)")
_STILL_OPEN = re.compile(  # said of the change order in a status line
    r"^(?:new|in (?:process|progress|routing)|under (?:consideration|negotiation|discussion)|(?:sent|out|ready|returned|routed) (?:to|for) \w+|sent|revised? (?:and|&) resubmit"
    r"|(?:none|not) yet|not started|no (?:decision|answer|reply)|with (?:the )?(?:owner|client|city|county|town|board|council|architect|engineer))\b")
_SENT_IN = re.compile(r"(?:re)?submitted|proposed")
_IN_STEPS = re.compile(r"\b(?:resubmitted|then|later|now|finally)\b")
_STATUS_LABEL = re.compile(
    r"^(?:[\w'’]+ ){0,3}(?:status|position|action(?: taken)?|disposition|decision|result|outcome|response|determination|ruling|approval|acceptance)(?: of (?:the )?\w+)?$|^(?:(?:order|approval|record|workflow) )?state$")
_WISHED = re.compile(r"\b(?:requested|required|needed|recommended|suggested|desired|proposed)\b.*\b(?:action|decision|disposition|result|outcome|response|determination|ruling)$")
_DATE_LABEL = re.compile(rf"^(?:date (?:of )?(?:approved|approval|executed|execution|rejected|denied|voided|cancell?ed)|(?:{BODY} )?(?:approved|approval|executed|execution|rejected|denied|voided|cancell?ed) (?:date|on|at))$")
_FINAL_LABEL = re.compile(rf"^(?:(?:final|{BODY})s? )?approval$")
_PARTY_LABEL = re.compile(
    r"^(?:[\w'’]+ ){0,3}(?:owner|architect|engineer|administrator|client|board|council|commission|committee|director|manager|district|city|town|county|village|authority|customer|superintendent|reviewer|trustees)$")
_ABOUT_ELSE = re.compile(
    r"\b(?:payment|invoice|submittal|drawings?|permit|sample|rfi|shop|inspection|bond|insurance|material|contract(?! status$)|project|schedule|quote|bid|corrective|response to)\b"
    r"(?! administrator| manager| engineer| director| owner)")
_OPENS = re.compile(
    r"^(?:(?:is|be|co|change order|request) )?(?:approved?|accept(?:ed)?|reject(?:ed)?|den(?:y|ied)|declined?|refused?|not (?:approved|accepted)|disapproved?|void(?:ed)?|withdrawn|cancell?ed|pending|under review|on hold|tabled)\b")
_ENDS_THERE = re.compile(r"^\W*(?:$|\d|(?:as|with|by|on|at|in|per|and|subject)\b|[a-z]{3,9} \d)|^\W*[,;(]")  # "Accepted" but not "Accepted Insurance Co."

# "Approved (Y/N): N", "Has the owner approved this change?  No", "Void: no"
_QUESTION = re.compile(
    r"^(?:[\w'’]+ ){0,6}?(?P<what>approve[sd]?|approval|accept(?:s|ed)?|authorized|rejected|denied|void(?:ed)?|cancell?ed|withdrawn)\b(?P<more>(?: [\w'’]+){0,5}?) ?"
    r"(?P<asks>\(?\b(?:y|yes) ?(?:/|or) ?(?:n|no)\b\)?|[?:]|$)")
_ANSWER = re.compile(r"^[\s:?]*(?P<said>not yet|yes|no|true|false|y|n)\b(?! ?\d)\W*(?P<rest>.*)$")
_A_NEED = re.compile(r"\b(?:requires?|required|needs?|needed|necessary|requested)\b")  # "Owner approval required?  Yes" does not say that it was given


def verdict(answer: str) -> str | None:
    """What a status line says, from its folded words.

    The first status word counts, but "submitted" gives way to any other ("Approved as
    submitted"). In "Rejected May 9, resubmitted and approved May 16" the last one counts.
    """
    if _NOT_QUITE.search(answer):
        return "pending"
    steps, end = [], 0
    for start, stop, status in sorted((m.start(), -m.end(), status) for status, pattern in _STATUS.items() for m in pattern.finditer(answer)):
        if start >= end:
            steps.append((answer[start:-stop], status, -stop))
            end = -stop
    steps = [s for s in steps if not _SENT_IN.fullmatch(s[0])] or steps
    if not steps or KIND.search(answer) or EITHER.search(answer):
        return None
    _, status, end = steps[-1 if _IN_STEPS.search(answer) or len(find_dates(answer)) >= 2 else 0]
    return "pending" if status == "approved" and ONE_MISSING.search(answer, end) else status


_GO_AHEAD = any_of(r"\bgo ahead\b", r"\bproceed\b", r"\bok(?:ay)?\b", r"\bconcur", r"\bagreed?\b", r"\bpassed\b", r"\badopted\b", r"\bcarried\b", r"/ ?s ?/", r"\bsigned\b")
_NO = any_of(r"\bnot (?:going|proceed|approv\w+|accept\w*)", r"\b(?:can ?not|can't|will not|won't|do not|don't) (?:approve|accept|proceed|go)", r"\bturn(?:ed|ing)? (?:\w+ )?down\b", r"\breject\w*", r"\bno\b(?! \d)")
_NOBODY_YET = re.compile(r"\b(?:approved|accepted|authorized) (?:by|for)\W*$|\b(?:please|kindly|you|must|shall|should|will|can|could|would|may) (?:\w+ )?approve\b")
_GONE = any_of(r"\bnull and void\b", r"\breplaced\b", r"\breplaces\b", r"\bdisregard\b", r"\bno longer\b", r"\bwithdr[ae]w\w*", r"\bcancel\w*", r"\bsupersed\w+", r"\breissued\b", r"\bdo not pay\b")


def mentions(status: str, words: str) -> bool:
    """True when folded words can stand as proof of a status."""
    asked = _asked(words)
    if asked:
        return asked[0] == status  # "Approved (Y/N): N"
    said = verdict(words)
    if status == "approved":
        return not _is_to_come(words) and (said == "approved" or said is None and bool(_GO_AHEAD.search(words)) and not _NO.search(words))
    found = list(_STATUS[status].finditer(words))
    if found and all(depends(words, m, status) for m in found):
        return False  # "void if not signed within ten days"
    also = {"rejected": _NO, "void": _GONE}.get(status)
    return said == status or bool(found) or bool(also and also.search(words))


def _is_to_come(words: str) -> bool:
    """True when the approval is a condition, a request or a heading: "not valid until approved by the owner", "please approve", "Approved by:"."""
    told = said_in(words, is_heading=False)
    if told and told[0] == "approved":
        return False
    return bool(told and told[2] == "term" or TO_COME.search(words) or _NOBODY_YET.search(words))


def _asked(text: str) -> tuple[str | None, float] | None:
    """The answer when a row asks "Approved?", or None when it asks nothing of the kind.

    "No" to "Void?" says nothing about the approval, and neither does "Yes   No" with no
    mark at either of them.
    """
    before, offered = options(text)
    boxed = any(re.match(r"(?:yes|no)\b", fold(option).text) for _, option in offered)
    if offered and not boxed:
        return None
    m = _QUESTION.match(_bare_start(before if boxed else text))
    if not m or not (boxed or m["asks"]) or re.match(r" (?:to|for)\b", m["more"]) or re.search(r"\b(?:by|on)$", m["more"]) and m["asks"] in ("", ":"):
        return None
    if _A_NEED.search(m.group()) or re.match(r"(?:the )?(?:sub)?contractor\b", m.group()):
        return None, 0
    words = _bare_start(ticked(text) if boxed else text)[m.end():]
    answer = _ANSWER.match(words)
    about = next(status for status in ("void", "rejected", "approved") if status == "approved" or _STATUS[status].search(m["what"]))
    if boxed and not any(mark for mark, _ in offered) or m["asks"][:1] in ("?", "(") and not re.search(r"\w", words):
        return ("pending", 2.6) if about == "approved" else (None, 0)
    if not answer:
        return None
    said, rest = answer["said"], answer["rest"]
    if re.match(r"(?:yes|no|y|n)\b", rest) or len(said) == 1 and rest or said == "false":
        return None, 0  # both are printed, it is somebody's initial, or an export in which nothing was entered yet
    if said == "not yet":
        return ("pending" if about == "approved" else None), 3.5
    if said[0] in "yt":
        return about, 3.5
    return ("rejected" if about == "approved" else None), 3.5


def _bare_start(text: str) -> str:
    """The folded text from its first word on, as "approved: true" for a line such as {"approved": true}."""
    return re.sub(r"^\W+", "", fold(text).text)


def _beside_label(label: str, answer: str) -> tuple[str | None, float]:
    """The status in the answer beside a label, and how much it says."""
    label = re.sub(r"^\W+|\W+$", "", fold(label).text)
    words = fold(ticked(answer)).text.strip()
    if _ABOUT_ELSE.search(label) or re.search(BLANK_BEHIND, words):
        return None, 0
    if _WISHED.search(label):
        return ("pending", 2.6) if verdict(words) == "approved" else (None, 0)  # "Recommended action: Approve"
    only_a_date = bool(find_dates(answer)) and all(w[:3] in MONTHS for w in re.findall(r"\b[a-z]+", words))
    if _DATE_LABEL.match(label) and find_dates(answer) or _FINAL_LABEL.match(label) and only_a_date:
        return verdict(label) or "approved", 2.6
    if _STATUS_LABEL.match(label):
        return _in_a_status_line(label, words)
    opens = _OPENS.match(words)
    if opens and not TO_SIGN.search(words) and _PARTY_LABEL.match(label) and _ENDS_THERE.match(words[opens.end():]):
        return verdict(words), 3.1 if re.search(rf"\b{BODY}\b", label) else 2.6  # the owner has the last word, not the architect
    return None, 0


def _in_a_status_line(label: str, words: str) -> tuple[str | None, float]:
    if label == "contract status" and (words == "open" or _STILL_OPEN.match(words)):
        return None, 0  # said of the contract
    if _STILL_OPEN.match(words) or CONTRACTOR_ONLY.search(words) and verdict(words) == "approved":
        return "pending", 3.5
    if re.fullmatch(r"(?:yes|no)\W*", words):
        return "approved" if words[0] == "y" else "rejected", 3.5  # "Decision: No"
    if re.search(r"\b(?:approval|acceptance)$", label) and re.match(r"(?:received|given|obtained)\b", words):
        return "approved", 3.5
    return verdict(words), 2.4 if ADVISER.search(words) else 3.5


def _outcome(option: str) -> str | None:
    """The status that an option such as "Approved as noted" stands for."""
    words = fold(option).text.strip()
    return verdict(words) if len(words.split()) <= 7 and _OPENS.match(words) and not TO_SIGN.search(words) else None


def _in_the_table(rows: list[Row], i: int, k: int, listed: dict[int, str], own: str) -> str:
    """What stands under a heading, and in a list of change orders only what stands there in our own line."""
    lines = [j for j in range(i + 1, min(i + 4, len(rows))) if j in listed]
    if not lines:
        return below(rows, i, k)
    mine = next((j for j in range(lines[0], len(rows)) if listed.get(j) == own), None)
    return "" if mine is None else _under(rows[i].cells[k], rows[mine])


def _from_labels(rows: list[Row], listed: dict[int, str], own: str) -> tuple[list[tuple[str, float, int]], set[int], str]:
    """Statuses beside labels and at boxes, the rows with a choice, and the text of a choice that was left open."""
    found, asking, left_open, done = [], set(), "", set(listed)
    for status, row, table in _by_party(rows):
        found.append((status, 3.3, row))
        done.update(table)
    for i, row in enumerate(rows):
        if i in done:
            continue
        answer = rows[i + 1].text if re.search(r"\?\s*$", row.text) and i + 1 < len(rows) else ""
        asked = _asked(f"{row.text}   {answer}" if re.match(r"\W*(?:yes|no)\b", answer, re.I) else row.text)
        if asked:
            found += [(*asked, i)] if asked[0] else []
            continue
        offered = choices(rows, i, _outcome)
        if {"approved", "rejected"} <= {c.answer for c in offered}:
            asking |= {c.row for c in offered}
            done |= asking
            decided = _ticked(offered)
            found += decided
            left_open = left_open if decided else row.text
            continue
        mine = [c for c in offered if c.row == i]
        if re.fullmatch(r"\W*approved?\W*", fold(row.text).text) and mine and mine[0].marked is False:
            found.append(("pending", 2.6, i))  # "[ ] Approved" and nothing else
            continue
        at_label = _at_a_label(rows, i, listed, own)
        found += [(*at_label, i)] if at_label else [(c.answer, 3.4, i) for c in mine if c.marked]
    return found, asking, left_open


def _ticked(offered: list[Choice]) -> list[tuple[str, float, int]]:
    """The outcome that is ticked, or "pending" while none is. Two outcomes go to a person, and nothing comes back when a mark cannot be read."""
    marked = {c.answer: c.row for c in offered if c.marked}
    if marked:
        return [(status, 3.5, row) for status, row in marked.items()]
    return [("pending", 2.6, offered[0].row)] if all(c.marked is False for c in offered) else []


def _at_a_label(rows: list[Row], i: int, listed: dict[int, str], own: str) -> tuple[str, float] | None:
    """The status beside or below the first label on this row that has one."""
    row = rows[i]
    for k, cell in enumerate(row.cells):
        label, inline = (re.split(r"[:?]|\.{2,}", cell.text, maxsplit=1) + [""])[:2]
        beside = f"{inline}   {'   '.join(c.text for c in row.cells[k + 1:])}"
        status, score = _beside_label(label, beside)
        if not status and is_header(row) and not inline.strip():
            status, score = _beside_label(label, _in_the_table(rows, i, k, listed, own))
        if status:
            return status, score
    return None


def _by_party(rows: list[Row]) -> list[tuple[str, int, list[int]]]:
    """Tables with a decision for each party, such as "Party | Name | Status": what they come to, the line that says it, and all of their rows."""
    found = []
    for i, row in enumerate(rows):
        heading = None if re.search(r"[:\d]", row.text) else next((c for c in row.cells[1:] if _STATUS_LABEL.match(fold(c.text).text.strip(" .:"))), None)
        said: dict[int, str | None] = {}
        for j in range(i + 1, len(rows)) if heading else ():
            named = any(re.fullmatch(rf"(?:[\w'’]+ ){{0,3}}{PARTY}", fold(c.text).text) for c in rows[j].cells if c.x0 < heading.x0)
            if rows[j].page != row.page or not named:
                break
            said[j] = verdict(fold(_under(heading, rows[j])).text)
        if len(said) > 1:
            status = "rejected" if "rejected" in said.values() else "approved" if set(said.values()) == {"approved"} else "pending"
            found.append((status, next(j for j in reversed(said) if said[j] == status or status == "pending" and said[j] != "approved"), [i, *said]))
    return found


# Sentences and stamps ------------------------------------------------------------

_STAMP = re.compile(
    r"\W*(?:(?P<void>void(?:ed)?|cancell?ed|superseded|withdrawn)|(?P<rejected>rejected|denied|declined|disapproved)"
    r"|(?P<pending>draft(?: (?:for|not) [\w ,]{3,40})?|pending|on hold|under review|unsigned(?: copy)?|unapproved|not (?:yet )?(?:approved|signed|executed)(?: yet)?|tabled|deferred))\W*")


def _stamp(row: Row) -> str | None:
    """The status in a word that stands by itself, such as VOID across the top. Further along in a row it is an entry of a table."""
    if options(row.text)[1] or is_header(row) or find_money(row.text):
        return None
    for k, cell in enumerate(row.cells[:2]):
        m = None if re.search(r"[:?_]\s*$", cell.text) else _STAMP.fullmatch(fold(cell.text).text)  # "Void: ____" waits for an entry
        if m and (k == 0 or cell.text.isupper() and not re.search(r"[:?]\s*$", row.cells[0].text)):
            return m.lastgroup
    return None


def _from_sentences(context: Context, own: str, asking: set[int]) -> Iterator[tuple[Candidate, str]]:
    """What is said in sentences, each with whether it is said, asked for or only a term of the form."""
    of_a_meeting = re.search(r"\bminutes|\bagenda", context.doc.text[:1500].lower())
    for n, part in enumerate(context.paragraphs):
        row = context.rows[part.first]
        if is_signer_heading(row) or part.first in asking:
            continue
        near = " ".join(p.text for p in context.paragraphs[max(0, n - 1): n + 1])
        if of_a_meeting and context.part_of(part.first).kind == "cover" and not MENTIONED.search(fold(near).text):
            continue  # other business of the same meeting
        for sentence in sentences(part.text):
            if about_another(sentence, own):
                break  # and so is what follows it
            told = None if _asked(sentence) else said_in(sentence, signs_below(context.rows, part.last), own)
            if told:
                status, score, kind = told
                short = len(sentence.split()) <= 9
                louder = 0.3 * (status in ("void", "rejected") and short and row.text.upper() == row.text)
                yield Candidate(status, score + louder, "wording" if status == "pending" or not short else "label", part.first, sentence), kind


def _from_words(context: Context, own_number: str | None = None) -> tuple[list[Candidate], list[Candidate], str]:
    """What the text says about the status, what it says before anybody has signed, and a choice left open."""
    own = bare(own_number)
    listed, others = _listed(context.rows, own), other_forms(context, own)
    has_form = any(p.kind == "primary" for p in context.parts)
    labels, asking, left_open = _from_labels(context.rows, listed, own)
    stamps = [(stamp, i) for i, row in enumerate(context.rows) if i not in asking and (stamp := _stamp(row))]
    told = [(Candidate(status, score, "label", i, context.rows[i].text), "said") for status, score, i in labels]
    told += [(Candidate(stamp, 2.9 if stamp == "pending" else 3.4, "label", i, context.rows[i].text), "said") for stamp, i in stamps]
    told += _from_sentences(context, own, asking)

    found: list[Candidate] = []
    early: list[Candidate] = []
    for c, kind in told:
        part = context.part_of(c.row).kind
        if part in ("log", "quote") or listed.get(c.row, own) != own or c.row in others and own not in MENTIONED.findall(fold(c.quote).text):
            continue  # that is about another change order
        aside = has_form and part in ("message", "cover", "form")  # what the form shows counts for more than an email about it
        basis = "contested" if kind == "term" else c.basis  # it does not say whether anybody has signed since
        (found if kind == "said" else early).append(replace(c, score=c.score - 0.5 * aside, basis=basis, quote=c.quote[:300]))
    found, early = _in_order(context, found, early)
    return found, early, "" if any(score >= 3 for _, score, _ in labels) else left_open


# The answer -------------------------------------------------------------------------

def read_status(context: Context, own_number: str | None = None) -> tuple[Reading, dict]:
    """The approval status, and a count of signed and blank signature lines."""
    others = under_other_titles(context.rows, bare(own_number))
    signatures = signature_lines(context, others | {i for _, _, table in _by_party(context.rows) for i in table})
    candidates, early, signatures["left_open"] = _from_words(context, own_number)
    signed, blank = signatures["signed"], signatures["blank"]
    refused = any(c.value in ("void", "rejected") and c.score >= 2.7 for c in candidates)
    if blank or not signatures["enough"]:
        candidates += early  # "please sign and return" was printed before anybody signed
    if blank and not refused or not blank and signatures["enough"]:
        counted = f"{signed} of {signed + blank} signature lines are signed"
        if blank:
            counted += f", still empty: {'; '.join(signatures['empty'])}"
        candidates.append(Candidate("pending" if blank else "approved", 2.9, "label", signatures["row"], counted))
    return settle(context, candidates), signatures
