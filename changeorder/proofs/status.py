"""Whether quoted words prove that a change order is approved, pending, rejected or void.

A status word alone proves little. In "once this order is approved" it is a condition,
in "please approve" it is a request, and in "the first batch was rejected" it is said of
something else. A name with a date only proves an approval when the owner's side signed
and no other line is still empty.
"""

from __future__ import annotations

import re

from ..evidence import Context
from ..layout import from_text
from ..parse import find_dates
from ..quotes import Spot
from ..readers.approval import read_status
from ..wording import any_of, fold, options, ticked
from .setting import is_about_another, is_about_several, lies_aside, named_orders, speaks_of_another

_ORDER = (
    r"(?:orders?|requests?|proposals?|changes?|cors?|cos?|pcos?|scos?|vos?|vrs?|modifications?|amendments?|variations?|notices?|directives?|claims?|price|prices|pricing|extras?|credit|cost|work|copy|form|ticket|"
    r"it|this|that|all|everything|which|one|both|status|decision)")
_THING = (
    r"(?:drawings?|plans|submittals?|shop|samples?|permits?|contracts?|subcontracts?|agreement|schedule|budget|minutes|invoices?|pay(?:ment)?s?|bonds?|insurance|materials?|batch|lots?|pipes?|equipment|products?|equal|substitut\w+|vendors?|"
    r"suppliers?|(?<!by )(?<!by the )contractors?|access|entry|purchase|alternates?|mix|design|method|tests?|inspection|specifications?|funds?|funding|bids?|quotes?|quotation|rfi|delivery|shipment|color|finish|list|manufacturers?|meeting)")
_DECIDER = (
    r"(?:i|we|he|she|they|owners?|clients?|customers?|homeowners?|tenants?|board|council|commission|committee|court|trustees|directors?|supervisors|commissioners|authority|district|city|county|town|village|state|agency|university|"
    r"college|school|hospital|church|architects?|engineers?|managers?|president|mayor|superintendent|chief|administrator|department)")
_STATUS_LABEL = r"\b(?:status|state|disposition|decision|action(?: taken)?|result|outcome)\b"
_THIS_ORDER = r"(?:the|this|our|your|said) (?:change )?(?:order|request|proposal|modification|variation)"

_SAID = {
    "approved": any_of(
        r"\b(?:approved|accepted|authorized|ratified|executed|adopted)\b", rf"\b{_DECIDER} (?:hereby )?(?:approves?|accepts?|authorizes?|agrees? to(?! (?:make|do|perform|furnish|supply|carry|complete|provide)\b))\b", r"\b(?:motion|vote|item)\b.{0,60}\b(?:carried|passed)\b",
        r"\bto approve\b(?=.*\b(?:\d+ (?:ayes?|yeas?|yes|in favou?r)|carried|passed)\b)", rf"\b(?:voted|agreed|decided|resolved)\b.{{0,25}} to (?:approve|accept|authorized?|executed?|sign)\b", r"\bapproving\b(?=.*\badopted\b)",
        r"\b(?:please |you (?:may|can|are (?:clear|free) to) )?(?:go ahead|proceed)\b", r"\bok(?:ay|ed)?\b", r"\bconcur", r"\bagreed (?:to|and)\b|^\W*agreed\b", r"\bsigned(?: off)?(?: \w+){0,3} (?:by )?(?:all|both|everybody|everyone)\b",
        r"\b(?:all|both|everybody|everyone|every)\b(?:'s)?(?:(?!without)[^.;:]){0,30}\b(?:signed|signatures?)\b", rf"\bsigned by (?:the )?{_DECIDER}\b", rf"\b\w+ (?:has |have )?signed (?:it|{_THIS_ORDER})\b", r"\b(?:came|got it|have it|is) back signed\b", r"\bsigned copy\b", r"\bapproval (?:(?:is|was|has been|hereby) )*(?:given|granted|received|obtained)\b", r"\bapproval\b",
        rf"{_STATUS_LABEL}\W*appr?\b", r"\b(?:gave|given|granted|received|got) (?:\w+ ){0,3}approval\b", r"\b(?:gives?|grants?|have|consider (?:this|it)|(?:this|email|letter|message) (?:is|serves as)) (?:(?:our|my|his|her|their|full|formal|final|verbal|written) )+approval\b", r"\bgood to go\b|\bgreen light\b|\bgo for it\b|(?:^\W*|[,;.!] |\byes )do it\b"),
    "rejected": any_of(
        r"\b(?:reject\w*|refus\w+|den(?:y|ies|ied)|declin\w+|disapprov\w+)\b", r"\bnot (?:be )?(?:approv\w+|accept\w*|ratified|authorized|agree\w*|going (?:ahead|to))\b", r"\b(?:turned|turning|voted) (?:\w+ ){0,2}down\b", r"\bvoted\b.{0,25}\bagainst\b",
        r"\bmotion\b.{0,20}\b(?:failed|defeated|lost)\b", r"\bdecided against\b", r"\breturned (?:unsigned|without (?:approval|signature))\b", r"\b(?:it'?s|it is|answer (?:is|was)|says|said) (?:a )?no\b(?=\W*$|[,.;!]| (?:on|to|from)\b)", r"^\W*no\b(?=\W*$|[,;])", r"\bno to\b",
        r"\bno change order (?:will|is|shall)\b", r"(?:\bcan ?not|\bunable to|\bwill not|\bdo(?:es)? not|n't) (?:be )?(?:approv\w+|accept\w*|proceed|sign|agree|doing (?:this|it)\b)", r"\bno,? thank(?:s| you)\b|\bpass on (?:this|it)\b"),
    "void": any_of(
        r"\b(?:voided|cancell?ed|withdr[ae]wn?|withdrawing|superseded|rescinded|reissued)\b", rf"\b(?:is|was|are|be|now|declared|null and|marked)\W+(?:hereby )?void\b", rf"{_STATUS_LABEL}\W*(?:\w{{1,3}}\W+)?void\b", r"^\W*(?:\w{1,3} )?void\b(?! (?:under|below|in|fill\w*|space|form\w*|between|behind|of)\b)",
        rf"\b(?:please )?(?:void|cancel|withdrawn?|disregard|rescind)(?:s|ing)? (?:{_THIS_ORDER}|it|this)\b", rf"\breplaced by (?:the |a )?(?:new |revised |another )?(?:change|{_ORDER}|rev\w*|no|\d)\b", r"\b(?:in|taken) (?:the )?place of (?:this|it)\b", r"\breplaces\b",
        r"\bdo not (?:pay|use|process)\b", r"\bdisregard\b", r"\bnot needed any ?more\b", r"^\W*(?:(?:number|no) )?not (?:used|issued)\W*$", r"\bnever ?mind\b|\b(?:scratch|forget(?: about)?|dropp(?:ed|ing)) (?:this|it)\b|^\W*dropped\b(?= by\b)", r"\bno longer (?:valid|needed|required|in effect|applies)\b", r"\bclosed without (?:action|payment)\b"),
}

# What comes before or behind a status word when nothing has been decided yet
_ON_CONDITION = re.compile(r"\b(?:until|till|unless|if|whether|once|when|whenever|as soon as|upon|before|subject to|provided|pending|without|awaiting|waiting|not yet|has to|have to|had to)\b[^,;:]*$|\b(?:results? in|leads? to|causes?)\W*$")
_AS_A_WISH = re.compile(
    r"\b(?:to|to be|be|for|needs?|requires?|required|please|kindly|your|get|getting|return|send|seek\w*|obtain\w*|recommend\w*|ask\w*|request\w*|want\w*|hope\w*|expect\w*|would|will|could|can|may|might|must|should|previously|reply|respond|answer|write|say|type|(?:lets?|allows?) (?:us|you|me|them|him))\W*(?:with |back )?(?:\w+ly )?(?:\w+'s |the |your |an? )?$|\b(?:please|return|send|need|want)\b(?: \w+){0,2} an?$")
_BY_ITSELF = re.compile(r"please|you |void|cancel|withdraw|disregard|rescind|to approve")   # "please go ahead" is an answer and not a request
_REQUEST_DENIED = re.compile(r"\brequest\W*$")
_DECIDED_TO = re.compile(r"\b(?:voted|votes?|motion|moved|agreed|decided|resolved|told (?:you|us|me|him|her|them))\b[^.;]*$")
_NO = re.compile(r"\b(?:not|never|nobody|no one|none|neither|cannot|no\b(?!,|\W{0,3}\w*\d))\b|n't\b")
_NOT_YET = re.compile(
    r"^\W*(?:if|unless|once|when|only (?:if|when|after)|until|before|after \d+ days|yet|for construction)\b|^(?:\W*\w+){0,3}\W+yet\b|^[^.;!]*\?|^\W*(?:/|or) ?(?:not |reject|den|declin|disapprov|approv|accept)|^\W*(?:by(?: \w+){1,3}\W*)?(?:pending|open|tb[da]|none|no|not|false)\b(?! \d)|^\W+\((?:not |reject|den|declin|disapprov)|^[^.;]*\buntil\b|^\W*(?:by(?: the)? \w+\W+)?(?:but |and )?(?:(?:a)?wait\w*|subject to|not yet)\b")

_OK_BUT = re.compile(  # "Ok, let me ask the owner.", "Ok to use the freight elevator."
    r"\W*(?:(?:but|and) )?(?:let (?:me|us)|(?:i|we)(?:'ll| will| need to| have to)) (?:\w+ )?(?:ask|check|see|look|think|get back|talk|find out|review|discuss|confirm)\b|\W*to (?!(?:go|proceed|start|begin|do|add|make|order|sign|install|change|us|me)\b)")
_NOT_THE_OWNER = re.compile(r"\b(?:insur\w+(?: company)?|carrier|adjuster|bank|surety|lab(?:oratory)?|inspector|suppliers?|vendors?|manufacturer)(?: has| have)?\W*$")
_NOT_GIVEN = re.compile(r"\W*(?:\w+\W+)?(?:deadline|needed|due|required|requested|wanted|expected|expires|by\W*\d)\b")  # "Approval deadline: 3/14/2025"
_OVERTAKEN = re.compile(r"\b(?:resubmitted|then|later|now|since|but)\b.{0,40}\b(?:approved|accepted|rejected|denied|voided|withdrawn|cancelled)\b(?! by)")  # "rejected on May 9, resubmitted and approved May 16"
_DATED_THEN = re.compile(r"^\W*(?:on )?\W*(?:\d|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w* \d)")
_SAID_OF = re.compile(r"\b(?:is|are|was|were|has been|have been|been|got|gets)(?: (?:now|hereby|also|already|formally|officially|verbally|still|not|never|being))*$")
_NUMBERED = re.compile(r"\W*\([^)]*\)\W*$|\W*\b(?:no )?[\w-]*\d[\w-]*\W*$")
_OBJECT = re.compile(r"^\W*(?:the|an?|any|all|our|your|their|his|her)\b")
_ITS_OWN_THING = re.compile(rf"^\W*(?:the |an? |any |all |this |our |your |their )?(?!{_THING}\b)(?:[\w'-]+ ){{0,2}}?{_ORDER}\b")
_EARLIER = {"earlier", "previous", "prior", "other", "past", "last", "first", "old", "original", "initial"}
_LAST_NIGHT = re.compile(r"\blast (?:night|week|month|year|\w+day)\b|\bresolved\b[^.;:]*?\bthat (?=\w+ \w)|\bbe,? and(?: the same| hereby)* (?=(?:is|are)\b)")  # "RESOLVED that it be and is hereby approved"
_ORDERED_GOODS = re.compile(r"(?<!change )(?<!work )(?<!extra )\borders? (?:for|of)\b")
_THE = re.compile(r"\b(?:the|an?|any|all|our|your|their|his|her|each|every|only)\W*$")
_SEVERAL_ORDERS = re.compile(r"\b(?:change orders|modifications|amendments|cos|cors|pcos)\b(?: \w+){0,3} (?:have|has|were|are)\b[^.;]*$")
_VOTE = re.compile(r"\b(\d+) ?(?:to|-) ?(\d+)\b")


def proves_status(value: str, spot: Spot) -> bool:
    """True when the quoted words say this about the change order itself."""
    if lies_aside(spot):
        return False
    ticked_there = _at_boxes(spot)
    if ticked_there is not None:
        return ticked_there == value
    if value == "pending":
        return not speaks_of_another(spot) and _waits(spot)
    return _is_said(value, spot) or value == "approved" and not speaks_of_another(spot) and _is_signed(spot)


def holds_status(value: str, spot: Spot) -> bool:
    """True when the quoted words leave room for this status without naming one: a line that is signed, or "OK t0 qo ahead".

    Where a word such as "approved" or "void" is printed, the proof has already judged
    what it is said of. A change order is not called rejected or void without such a word.
    """
    if value in ("rejected", "void") or lies_aside(spot) or speaks_of_another(spot) or _at_boxes(spot) is not None:
        return False
    printed = "\n".join(spot.lines)
    said, lines, empty = fold(ticked(spot.words)).text, fold(printed).text, bool(_BLANK.search(printed))
    if _NAMES_ONE.search(said) or _NOT_BY.search(lines) or spot.paper.is_voided(spot.row):
        return False
    if value == "approved":
        return not empty and not spot.paper.signatures["blank"] and not _waits(spot) and not _BY_THE_BUILDER.search(lines) and "?" not in said and (_names_a_signer(spot) or bool(_CONSENTS.search(said)))
    return not _PRICE_IS_OPEN.search(said) and not _BLANK.search(spot.words) and "/s/" not in printed.lower() and (empty or "?" in said or _names_a_signer(spot) or bool(_LEAVES_IT_OPEN.search(said)))


_BY_THE_BUILDER = re.compile(r"\b(?:sub)?contractors?\b|\bbuilders?\b")  # who offers the price, and whose signature alone approves nothing
_CONSENTS = re.compile(
    r"sign(?!s? in\b)|\b(?:ok\w*|yes|sure|fine|good|great|go|ahead|agree\w*|initial(?:s|ed)|proceed\w*|start\w*|begin\w*|do (?:it|this)|deal|works for|consent\w*|concur\w*|confirm\w*|voted?|motion|carried|passed|adopted|resolution|seal\w*|stamp\w*|happy)\b")
_LEAVES_IT_OPEN = re.compile(
    r"sign(?!s? in\b)|\b(?:wait\w*|await\w*|until|till|unless|once|if|whether|let|ask\w*|need\w*|propos\w*|request\w*|review\w*|deci\w+|votes?|board|council|agenda|answer\w*|repl(?:y|ies)|respon\w+|hear|draft\w*|open|hold|tb[da]|yet|issued|sent|"
    r"submitted|consider\w*|discuss\w*|look|think|want|would|will|could|should|may(?! \d)|hope|estimated?|quot\w+|offer\w*|valid|confirm\w*|advise|copies|return\w*|forward\w*)\b")


def _names_a_signer(spot: Spot) -> bool:
    """True for "/s/ Dana Whitlock" and for a name with a date beside it, but not for "Change Order: 4   Date: 3/14/2025"."""
    printed = "\n".join(spot.lines)
    if "/s/" in printed.lower():
        return True
    dates = find_dates(printed)
    for date in reversed(dates):
        printed = f"{printed[:date.start]}   {printed[date.end:]}"
    return bool(dates) and any(_NAME.search(cell.rpartition(":")[2]) for cell in re.split(r"\s{2,}|\n", printed))


_NAMES_ONE = re.compile(r"\b(?:approv|accept|authori[sz]|ratif|execut|reject|den(?:y|ied)|declin|void|cancel|withdr|supersed|replac|under review)")
_ASKED = re.compile(r"\b(?:approved|accepted|authorized|rejected|denied|void(?:ed)?|cancell?ed)\W{0,3}(?:yes|no|y|n)\b(?! ?\d)")
_OFFERED = re.compile(r"\W*(?:approved?|accept(?:ed)?|reject(?:ed)?|denied|declined|void|cancell?ed)\b")


def _at_boxes(spot: Spot) -> str | None:
    """What boxes or a yes and no say on the quoted lines, or None when there are none that ask for the status. "" stands for nothing."""
    lines, asked = "\n".join(spot.lines), False
    for line in spot.lines:
        before, offered = options(line)
        question = _OFFERED.match(fold(before).text) if offered else None
        if question and not any(mark for mark, _ in offered):
            return "pending" if re.search("approv|accept", question[0]) else ""
        asked = asked or bool(question or _ASKED.search(fold(line).text)) or any(_OFFERED.match(fold(option).text) for _, option in offered)
    if not asked and not options(lines)[1]:
        return None
    return read_status(Context(from_text(lines)))[0].value or ("" if asked else None)


def _is_said(status: str, spot: Spot) -> bool:
    """True when a word for the status is said of the change order, and as a fact."""
    if status == "void" and any(re.fullmatch(r"\W*void(?:ed)?\W*", cell, re.I) for cell in re.split(r"\s{3,}|\n", spot.words)):
        return True  # a stamp beside the title
    words = ticked(spot.words)
    folded = fold(words)
    for m in _SAID[status].finditer(folded.text):
        printed, behind = words[folded.original_start(m.start()): folded.original_end(m.end())], words[folded.original_end(m.end()):]
        if m[0] == "no" and (printed.lower() != "no" or re.match(r"\W*[\d#:]", behind) or not _answers(spot)):
            continue  # "Number:" and "No. 4"
        front, rear = spot.front(folded.original_start(m.start()), words), spot.rear(folded.original_end(m.end()), words)
        if _is_a_fact(status, m[0], front, rear, spot) and not _is_of_another_thing(front, rear, m[0]) and not _is_of_another_order(status, m[0], front, rear, spot):
            return True
    return False


def _answers(spot: Spot) -> bool:
    """True for "No, too expensive." and for a message that is only "No."."""
    lines = [fold(line).text for line in spot.lines]
    in_a_message = spot.row is None or spot.paper.context.part_of(spot.row).kind in ("message", "plain")
    return any(re.match(r"\W*no(?:,|[;.!] [a-z])", line) for line in lines) or in_a_message and any(re.fullmatch(r"\W*no\W*", line) for line in lines)


def _is_a_fact(status: str, word: str, front: str, rear: str, spot: Spot) -> bool:
    """False for a request, a condition, a question, a denial, or a heading over lines that still have to be signed."""
    if _NOT_YET.match(rear) or word.startswith("ok") and _OK_BUT.match(rear) or status == "rejected" and _NOT_THE_OWNER.search(front) or _OVERTAKEN.search(rear) or _ON_CONDITION.search(front) or _BLANK.search(" ".join(spot.lines)) or any(map(_is_to_fill_in, spot.lines)):
        return False
    if _AS_A_WISH.search(front) and not (_BY_ITSELF.match(word) and len(front.split()) <= 4 or _DECIDED_TO.search(front) or word.endswith("ed") and _REQUEST_DENIED.search(front)):
        return False
    if re.search(r"\b(?:approve|accept|authorize)$", word) and re.search(r"\b[Tt]hat\b[^.;:]*(?<!\bI)(?<!\bwe) (?:approve|accept|authorize)\b", " ".join(spot.lines)):
        return False  # "That the City Council approve Change Order No. 4"
    if status == "rejected" and re.search(r"\b(?:approved|accepted)\)\W*$", front):
        return False  # "(Approved)   (Not approved)"
    if _NO.search(" ".join(front.split()[-4:])) and not word.startswith(("not", "n't", "no")):
        return False
    if word == "approval" and (_NOT_GIVEN.match(rear) or not find_dates(" ".join(spot.lines))):
        return False
    counted = spot.paper.signatures
    return status != "approved" or not counted["blank"] or counted["blank"] == 1 and counted["row"] == spot.row or bool(_SAID_OF.search(front) or re.search(rf"{_STATUS_LABEL}\W*$", front))


def _is_of_another_order(status: str, word: str, front: str, rear: str, spot: Spot) -> bool:
    """True for "Change Order No. 3 was approved". A void order often names the one that takes its place."""
    if word == "replaces":
        return not re.match(r"\W*(?:it|this)\b", rear) and named_orders(rear[:60]).isdisjoint(spot.paper.own)
    if status != "void" and (_SEVERAL_ORDERS.search(front) or re.search(r"\bchange orders\W*$", front) or re.match(r"\W*(?:change orders|changes|orders|cos|modifications|amendments)\b", rear)):
        return True
    rear = _VOTE.sub(lambda m: m[0] if int(m[2]) > int(m[1]) else "", rear[:60])  # "approved the change order 5 to 0"
    return is_about_another(front[-90:], spot) or status != "void" and (is_about_another(f"{word} {rear}", spot) or is_about_several(f"{word} {rear}"))


def _is_of_another_thing(front: str, rear: str, word: str) -> bool:
    """True for "the drawings were approved", "rejected the first batch" and "an approved contractor"."""
    front, rear = (re.sub(r"\bcontract (?=(?:change|modification|amendment)s?\b)", "", text) for text in (_LAST_NIGHT.sub(" ", front), rear))
    if "approval" in word and re.match(rf"\W*(?:of|for) (?:the |your |our |an? )?(?:\w+ ){{0,2}}?{_THING}\b", rear):
        return True  # "our approval of the shop drawings"
    if re.search(rf"\b{_THING} (?:status|state|decision)\W*$|\b{_THING} (?:is|was|were|has|have) [^.;]*\b(?:and|then|but)\W*$", front):
        return True  # "Permit status: Approved", "The permit was denied on May 2 and approved on May 9."
    said = _SAID_OF.search(front) if re.search(r"(?:ed|void|drawn|pending|open|review)$", word) else None
    if said and not re.search(r"\b(?:we|i|you|he|she|they)$", front[: said.start()].strip()):
        subject = _NUMBERED.sub("", re.sub(r"\$ ?[\d,.]+", " ", front[: said.start()]))
        head = re.split(r"\b(?:for|of|on|from|by|in|to|at|with|dated|regarding)\b", re.split(r"[,;:]", subject)[-1])[0].split() or subject.split()[-1:]
        return bool(head) and (bool(_EARLIER.intersection(head)) or bool(_ORDERED_GOODS.search(subject)) or any(re.fullmatch(_THING, word) for word in head[-3:]) or not re.fullmatch(_ORDER, head[-1].strip(".")))
    if re.search(r"(?:ed|drawn)$", word) and _THE.search(front) and re.match(r" ?[a-z]", rear) and not _ITS_OWN_THING.match(rear):
        return True  # "an approved installer"
    return bool(re.match(rf"\W*{_THING}\b", rear)) or bool(re.search(rf"\b{_THING}\W*$", front)) or bool(_OBJECT.match(rear)) and not _ITS_OWN_THING.match(rear)


# Signatures ---------------------------------------------------------------------

_BLANK = re.compile(r"_{3,}|\.{8,}(?!\.|\s*\w)|\(empty\)")
_IS_A_FIGURE = re.compile(r"(?i)_{3,}\W*(?:calendar|working|days?|weeks?|percent|dollars)\b|\$ ?_{3,}")  # "by ____ calendar days"
_SIGNER = re.compile(
    rf"\b(?:by|signed|signs?|signatures?|{_DECIDER}|contractor|subcontractor|builder|inspector|consultant|clerk|chair\w*|approved|accepted|authorized|authorization|recommended|for the|works)\b")
_DECIDES = re.compile(r"\b(?:approved|accepted|authorized|authorization|owners?|clients?|customers?|homeowners?|district|city|county|town|village|agency|mayor|director|board|council|public works|administrator|president|commissioner|authority)\b")
_NOT_SIGNING = re.compile(r"\b(?:prepared|requested|submitted|asked|checked|issued|entered|proposed|initiated|written|drawn|printed|recommended|job|project|contract|phone|fax|to|cc|attention)\b(?: (?:by|no|for|up))?\W*$")
_NOT_BY = re.compile(r"\b(?:prepared|requested|submitted|asked|checked|issued|entered|proposed|initiated|written|drawn|printed) by\b")
_IS_THE_ANSWER = re.compile(r":\W*(?:approved|accepted|authorized|recommended|signed|executed)\W*$")
_NOTHING_BESIDE = re.compile(rf"(?:\W*(?:{_SIGNER.pattern}|\b(?:name|title|date|the|and)\b))+\W*")  # "Approved:        Date:"
_TO_FILL_IN = re.compile(r":|\b(?:by|date|signature|name|title)\b")
_DATE_OF_MORE = re.compile(r"(?<!date)(?<!dated)(?<!signed)(?<!by)(?<!approved)(?<!accepted)(?<!authorized)(?<!owner)(?<!contractor) ?:\W*$")  # "Posted: 6/6/2024"
_NAME = re.compile(r"(?:/s/ ?|\(signed\) ?|\b)[A-Z][\w.'\u2019-]*(?: [A-Z][\w.'\u2019-]*){1,3}")


def _is_to_fill_in(line: str) -> bool:
    """True for "Approved:        Date:", where only the captions are printed."""
    line = fold(line).text
    if re.search(r"\b(?:title|name) ?:\W*(?!(?:title|name|date|signature|by)\b)[a-z]", line):
        return False  # "Title: Mayor"
    return bool(_NOTHING_BESIDE.fullmatch(line) and _TO_FILL_IN.search(line)) and not _IS_THE_ANSWER.search(line)


def _is_signed(spot: Spot) -> bool:
    """True for the name of somebody who signed, when the owner's side is among the signers or there are two, and no line is empty."""
    lines, words, counted = "\n".join(spot.lines), spot.words, spot.paper.signatures
    if re.search(r"\b(?:agreement|contract)\b.{0,80}\bdated\b", fold(lines).text):
        return False  # "The agreement between the owner and the contractor dated March 2, 2024"
    if _BLANK.search(lines) or counted["blank"] or spot.paper.is_voided(spot.row) or any(_is_said(status, spot) for status in ("rejected", "void")):
        return False
    signs = any(not _DATE_OF_MORE.search(fold(lines[: d.start].split("\n")[-1]).text) for d in find_dates(lines)) or re.search(r"(?i)/s/|\bsign(?:s|ed)\b", f"{lines}\n{spot.heading()}")
    for name in _NAME.finditer(words) if signs else ():
        label = spot.named(name.start(), words)
        near = f"{label}\n{spot.heading(name.start(), words)}\n{fold(lines).text}"
        by = re.findall(r"\b\w+ by\b", fold(f"{spot.lead}{words[:name.start()]}".split("\n")[-1]).text)[-1:]
        if _NOT_SIGNING.search(label) or by and _NOT_BY.match(by[0]) or not (_SIGNER.search(near) or "/s/" in lines.lower()):
            continue
        if counted["enough"] or _DECIDES.search(near):
            return True
    return False


# Waiting ------------------------------------------------------------------------

_STILL_OPEN = any_of(
    rf"\bwait\w* (?:for|on) (?:\w+ ){{0,4}}?(?:sign\w*|approv\w*|decision|answer|word|ok|go ahead|you|your|him|her|them|{_DECIDER})\b", r"\b(?:pending|draft|await\w*|not (?:yet )?(?:been )?(?:signed|approved|executed|issued|released|accepted|decided|voted on|acted on)|no (?:decision|answer|response|reply)(?! (?:is |was )?(?:needed|required|necessary))|to be (?:approved|accepted|signed|decided|voted on|reviewed|considered)|(?:partially|partly|half) (?:signed|executed)|unsigned|undecided|still (?:thinking|looking|deciding|considering)|signed by (?:the )?(?:contractor|builder|\w+) only|(?:is|are|was|were|be|been|being) held(?! by)|held (?:for|over|until|in abeyance)|tabled|postponed|deferred|put off)\b",
    r"(?:\bnot|n't) (?:yet )?(?:responded|replied|answered|heard)\b", r"\b(?:on hold|(?:in|under|being) (?:your )?(?:review|consideration|negotiation|discussion)|for discussion|subject to)\b", r"\b(?:no|not|nobody|never|has|have)\b[^.;]{0,30}\byet\b", r"^\W*(?:proposed|submitted|open|held|preliminary)\W*$",
    rf"{_STATUS_LABEL}\W*(?:\w+ )?(?:open|proposed|submitted|in review|(?:sent|routed) to|tb[da]|to be determined|signed by (?:the )?contractor)\b", rf"\b{_ORDER} (?:is|are|remains?) (?:still )?(?:open|in review)\b")
_ASKS_FOR_IT = any_of(  # which says little once somebody has signed
    r"\bfor (?:your |the \w+'?s? )?(?:review|approval|signature|decision|consideration)\b", r"^\W*proposed change (?:order|request)\b", r"\bplease (?:return|send|sign(?! in\b)|advise|respond|reply|review|confirm|approve|authorized?|accept|decide|get back|issue)\b", r"\b(?:reply|respond|(?:counter)?sign(?! in\b)|signing|approv(?:e|es|al|ing)|accept(?:s|ance|ing)?|authoriz(?:e|es|ation|ing)|decid(?:e|es|ing)|decision|agree|go ahead|(?<!notice to )proceed|ok(?:ay)?|confirm|confirmation|the word)\b(?! form)",
    r"\b(?:to be|be|once|when|if|until|unless|before|get|have|not (?:valid|binding|in effect)) (?:\w+ ){0,5}?(?:signed|approved|accepted|authorized|executed|decided|confirmed|agreed)\b",
    r"\blet (?:me|us) know\b", r"\bget back to (?:me|us)\b", r"\byes or (?:a )?no\b", r"\bagenda\b", r"\bsignatures?\b", rf"\b(?:will|to|shall) (?:vote|decide|consider|act|rule|review)\b|\bgo(?:es)? (?:to|before) (?:the )?{_DECIDER}\b")


def _waits(spot: Spot) -> bool:
    """True when the words show that a signature or a decision is still missing."""
    if any(_is_said(status, spot) for status in _SAID):
        return False
    return _says_it_waits(_STILL_OPEN, spot) or not spot.paper.is_decided_after(spot.row) and (_has_an_empty_line(spot) or _says_it_waits(_ASKS_FOR_IT, spot))


_ANY_ORDER = re.compile(r"\b(?:an?|any|every|each|no) (?:\w+ ){0,2}?(?:change orders?|changes?|orders?|requests?|claims?)\b|\bchange orders\b(?! (?:no|\d))")  # "only when a change order is executed"
_IS_A_TERM = re.compile(r"\bby signing\b|\bdays? (?:after|from|of) (?:\w+ )?(?:signing|signature|approval|acceptance)\b")  # "By signing here the parties agree"
_PRICE_IS_OPEN = re.compile(  # "The cost is not yet known."
    r"\b(?:price|cost|amount|sum|value|time|days|schedule|impact|effect|quote)\b[^.;]{0,40}\b(?:open|(?:not|yet|to be) (?:yet )?(?:known|priced?|figured|determined|set|agreed)|follows?)\b")


def _says_it_waits(pattern: re.Pattern, spot: Spot) -> bool:
    words = ticked(spot.words)
    said = fold(words).text
    if _IS_A_TERM.search(said) or _ANY_ORDER.search(said) and not re.search(rf"\b{_THIS_ORDER}\b", said) or _PRICE_IS_OPEN.search(said) and not re.search(r"\b(?:sign\w*|approv\w*|decision|decide\w*)\b", said):
        return False
    folded = fold(words)
    for m in pattern.finditer(folded.text):
        front, rear = spot.front(folded.original_start(m.start()), words), spot.rear(folded.original_end(m.end()), words)
        settled = m[0].endswith("ed") and _DATED_THEN.match(rear) or _another_thing_waits(f"{front} {m[0]}", rear)  # "when it was signed on 3/14"
        names_it = re.search(rf"\b{_THIS_ORDER}\b", m[0])  # "We will not buy the pipe until this change order is approved."
        if not settled and (names_it or not _is_of_another_thing(front, rear, m[0]) and not re.search(rf"\b{_THING}\W*$", front)):
            return True
    return bool(re.search(_STATUS_LABEL, spot.label()) and pattern.search(f"{spot.label()} {folded.text}"))


_NEEDS = re.compile(r"\W*(?P<what>(?:[\w'/-]+ ){1,5}?)(?:(?:is|are|was|were) )?(?:(?:still|also|now) )?(?:(?P<needs>needs?|requires?|required)|waiting|awaiting|pending)\b(?! to (?!be\b))")
_A_DECISION_ON = re.compile(rf"\W*(?:to|on|about|regarding) (?:the |this |your |our )?(?!(?:[\w'-]+ )?(?:{_ORDER}|approve|accept|sign|proceed|go)\b)[a-z]")
_ANSWERS_IT = re.compile(r"\b(?:answer|appeal|respond to|protest|object to|challenge) (?:this|the|our) decision$")


def _another_thing_waits(said: str, rear: str) -> bool:
    """True for "The tile needs approval from the architect." and "The decision to close the road"."""
    found = _NEEDS.match(said)
    if found and re.search(rf"\b{_THING} $" if not found["needs"] else rf"^(?!.*\b(?:{_ORDER}|{_DECIDER}|approvals?|signatures?|answer|response|reply|review) $)", found["what"]):
        return True
    return said.endswith("decision") and bool(_A_DECISION_ON.match(rear) or _ANSWERS_IT.search(said))


def _has_an_empty_line(spot: Spot) -> bool:
    """True for "Owner: ________", for "Approved:        Date:", and for the name of a signer while a line on the page is empty."""
    lines, counted = " ".join(spot.lines), spot.paper.signatures
    if _BLANK.search(lines):
        called = _NOT_BY.sub(" ", fold(lines if ":" in lines else f"{spot.heading()} {lines}").text)  # "Phone: ______" is nothing to sign
        if _IS_A_FIGURE.search(lines):
            return False
        return bool(_SIGNER.search(called)) or not re.search(r"[a-z]{3}", fold(spot.words).text)
    words = ticked(spot.words)
    if not counted["signed"] and any(_SIGNER.search(fold(line).text) and _is_to_fill_in(line) for line in words.split("\n")):
        return True
    return bool(counted["blank"] and _SIGNER.search(_NOT_BY.sub("", fold(words).text))) and max(len(line.split()) for line in spot.lines) < 15
