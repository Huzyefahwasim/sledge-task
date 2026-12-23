"""Find what a form says next to a given label.

A label can be followed by its value in the same cell, in the next cell to the
right, or in the cell underneath. A label with nothing in any of those places is
worth knowing about too: the form asked and nobody answered.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace

from .layout import Cell, Document, Row
from .parse import MONTHS, find_money
from .wording import VOCABULARY, fold, ticked

# Label wording for each field with a score for how surely the label means this
# field. It is matched on folded text, where "No.", "Nbr" and "#" are all "no" and
# "CHG ORD" is "change order".
_CHANGE = (
    r"(?:change order(?: request| proposal| directive)?|(?:sub)?contract change(?: order| request)?|change(?: notice| request| directive| proposal)?|contract modification"
    r"|modification|amendment(?: ?/ ?modification)?|variation(?: order| request)?|(?:extra )?(?:work )?order (?:change|sequence)|extra (?:work )?order|(?:field )?directive|supplemental agreement"
    r"|co|cor|pco|sco|cco|rco|vo|vr|fd|notice|request)"
)
_WHEN = (
    r"(?:change orders?|co|cor|pco|sco|contract change|change|order|notice|modification|amendment|variation|revision|request|issue|issued|submission|directive|recap)"
)
_ITS_OWN = rf"(?:{_WHEN}|proposal|entry|form|initiation|initiated|requested|created|creation|prepared|preparation|written|effective|draft|document|doc|memo|letter|submittal|submitted|ticket|slip|the|this|a|or|and|of|by|on|its|c/o)"  # "Order date", but not "Storm date"
_NO = r"(?:no|id|identifier|ref|reference|code|seq|sequence)\.?"
_BUILDING_WORK = r"(?:project|job|contract|improvement|scheme|development|works?|site)"
_ASKED_AS_WELL = r"(?:location|address|site|name|no|phase|description)"  # "JOB NAME / LOCATION"

# "Description of the proposed change", and what can stand between such words and the colon: "... and its cause:".
_THE_WORK = (
    r"(?:(?:the|this|any|all|proposed|requested|contract|extra|additional|added|revised|changed) ){0,3}"
    r"(?:changes?(?! orders\b)(?: order| request)?|work|modifications?|amendments?|variations?|revisions?|request)(?:\(s\))?"
)
_THE_REST = (
    r"(?:(?: ?[,/&(]|(?= (?:and|or|of|for|to|in|being|with|performed|requested|proposed|required|completed)\b))"
    r"(?![^:]{0,60}\b(?:add|delete|furnish|install|move|provide|relocate|remove|repair|replace)\b)[a-z ,/&()'’-]{1,60}(?=\s*(?::|$)))?"
)

LABELS: dict[str, list[tuple[str, float]]] = {
    "project_name": [
        (rf"(?:\w+ )?{_BUILDING_WORK} (?:name|title|identification)(?: and [a-z ]+| ?/ ?{_ASKED_AS_WELL})?", 3.0),
        (rf"(?:name|title) of (?:the )?{_BUILDING_WORK}", 3.0),
        (r"which project is this for ?\?", 2.6),
        (rf"(?:(?:school|house|subdivision|building|capital|city|town) ?/? ?)?(?:project|job)(?! description)(?: or site| ?/ ?{_ASKED_AS_WELL})?(?: \((?:name|title)[^)]*\))?", 2.4),
        (r"^(?:contract for|contract works|construction of|facility|site|job ?site|work at|works|scheme|development|location of work)", 2.2),
        (r"^(?:\w+ )?improvement", 2.1),
        (r"^(?:about|topic|work)", 2.0),
        (r"(?:project|job) description", 1.9),
        (r"(?:re|regarding|subject)", 1.5),
    ],
    "contract_number": [
        (rf"(?:[\w/'’]+ )?(?:sub)?(?:contract|agreement)(?: agreement| ?/ ?(?:order|agreement|project|po)| or (?:po|purchase order))? {_NO}(?: {_NO})?(?: being modified)?", 3.0),
        (r"(?:\w+ )?(?:subcontract agreement|subcontract|contract|agreement)", 1.9),
    ],
    "change_order_number": [
        (rf"(?:[\w'’]+ )?{_CHANGE} {_NO}(?: \([^)]*\))?", 3.0),
        (rf"no\.? {_CHANGE}", 2.4),
        (rf"order {_NO}", 2.2),
        (r"(?:change order|modification|amendment|contract change|directive|this order)", 2.2),
        (r"^no(?! (?:change|additional|extra|cost|time|other|work|later|more|days?)\b)", 1.6),
    ],
    "date": [
        (rf"(?<!effective )date of (?:this |the )?{_WHEN}", 3.0),
        (rf"(?:{_WHEN} )?{_WHEN} date", 3.0),
        (r"date (?:issued|prepared|written|raised|submitted|requested|initiated)|date of (?:issue|issuance|preparation)", 2.9),
        (rf"{_WHEN} dated", 2.9),
        (r"day ?/ ?month ?/ ?year|month ?/ ?day ?/ ?year", 2.7),
        (r"(?<!effective )(?<!created )date(?! created)(?: \([^)]*\))?", 2.3),
        (r"dated|filled out|issued|raised on|written(?: up)?", 2.1),
        (r"^on(?=\s*(?::|$))", 1.9),
        (r"created date|date created|created(?: on)?(?! by\b)|posted(?=\s*:)", 1.75),
        (rf"effective date(?: of (?:this |the )?{_WHEN})?", 1.7),
    ],
    "requested_by": [
        (r"(?:\w+ ){0,3}(?:requested|req['’]?d|rqstd|ordered|asked for|initiated|originated|proposed|suggested|raised|put forward) by(?: ?/ ?(?:date|title|name|company))?"
         r"(?: ?\((?:print|type|full|name|person|party|company|firm)[^)]{0,30}\)| ?\([^)]{1,60}\)(?=\s*:))?(?: (?:the )?(?:homeowner|owner|architect|contractor|engineer|client|customer|tenant)(?=\s*:))?", 3.0),
        (r"(?:\w+ )?(?:requesting (?:party|person)|requestor|requester|originator|initiator)(?:['’]?s)?(?: name)?", 3.0),
        (r"(?:person|party) requesting(?: (?:the|this))?(?: change)?", 3.0),
        (r"request(?: was)? (?:made by|originated (?:with|by)|(?:received |came )?from)|asked by|who (?:asked|is asking|requested)(?: for)?(?: (?:it|(?:the|this) change|this))?|your name"
         r"|(?:source|origin) of (?:the )?request|(?:raised )?at the request of", 3.0),
        (r"(?:request )?submitted by|submitter|caller", 2.7),
        (r"requesting (?:department|dept|office|agency|division|organi[sz]ation|company|contractor)", 2.5),
        (r"from", 1.6),
    ],
    "description": [
        (rf"(?:[\w/]+ ){{0,2}}(?:description|explanation|statement) of {_THE_WORK}{_THE_REST}(?: \([^)]*\))?", 3.0),
        (rf"(?:\w+ )?summary of (?:the )?(?:change|work|modification|changes)(?! orders?\b){_THE_REST}|scope of {_THE_WORK}{_THE_REST}", 3.0),
        (rf"(?:describe|nature of|details? of) {_THE_WORK}{_THE_REST}", 3.0),
        (r"(?:work|what) (?:changed|changes(?: and why)?|affected[a-z ]*|is (?:being \w+|changing))|what is the change", 2.9),
        (r"what (?:needs to change ?,? and why|do you want to change|we are (?:adding|pricing|asking for)) ?\??", 2.9),
        (r"(?:the |this )?(?:contract|subcontract|agreement) (?:is|shall be|will be) (?:hereby )?(?:changed|modified|amended) as follows", 2.9),
        (r"(?:make|perform|do|carry out|execute|implement|comply with|proceed with) the (?:following (?:described )?(?:changes?(?:\(s\))?|work|variations?|modifications?|revisions?|alterations?)|changes?(?:\(s\))? (?:specified|described|listed) below)[a-z ,/()'’-]{0,160}(?=[:.])", 2.9),
        (r"(?:the )?following (?:changes?|work|items?|modifications?|revisions?)(?: of work)? (?:is|are|shall be|will be) (?:hereby )?(?:added|made|included|deleted|authorized|ordered|required)[a-z ]{0,60}(?=:)", 2.9),
        (r"(?:this|the) (?:change order|change|modification|amendment|variation) (?:is for|adds|(?:provides for|includes|covers|consists of)(?: the following[a-z ]{0,40})?)(?=:)", 2.1),
        (r"scope narrative|added work|work to be (?:done|changed)|work covered[a-z ]*|(?:[a-z ]+ and )?proposed work|scope(?: changes?)?|changes? in (?:the )?(?:scope|work)", 2.7),
        (rf"(?:(?:brief|detailed|general|short|full|work|scope|change|change order) )?description{_THE_REST}|details?|explanation|explain|narrative|particulars(?: of {_THE_WORK})?|change wanted", 2.6),
        (r"(?:[a-z/]+ ){1,6}explanation(?=\s*(?::|$))|(?:extra )?work (?:performed|completed)(?=\s*(?::|$))|(?:requested|proposed) change(?=\s*(?::|$))|change (?:requested|proposed)(?=\s*:)|(?:extra|added|additional) work(?: (?:at|by|on) [a-z ]{4,40})?(?=\s*:)", 2.6),
        (r"basis of request|substitution|(?:construction|field|architect['’]?s?|engineer['’]?s?|change) instruction|instruction(?!s)", 2.6),
        (r"change text|the (?:change|variation)(?! (?:orders?|requests?|notices?|in|to)\b)", 2.4),
        (r"reason and scope|^change(?! (?:no|orders?|requests?|notices?|in|to)\b)|^works?(?! (?:orders?|title|days?|changed hours)\b)", 2.1),
        (r"reference", 1.4),
    ],
    "job_number": [
        (r"(?:project|job) no", 1.9),
    ],
    "reason": [
        (rf"(?:reason|reasons|justification|need|cause|purpose)(?:\(s\))? (?:for|of) {_THE_WORK}{_THE_REST}|(?:reason|justification)(?: for request)?|why (?:is it|it is) needed ?\??", 1.7),
        (r"(?:[a-z/]+ ){1,6}justification(?=\s*(?::|$))|^why(?=\s*:)", 1.7),
    ],
}

# Wording that comes close to a label we want but means something else.
_DECOYS = {
    "project_name": r"\b(?:project|job|site|contract) (?:no|manager|engineer|address|location|code|cost|architect|owner|id|office|accountant|site|phone)\b|\bcontract for\W*\d",
    "contract_number": r"\bcontract (?:sum|price|amount|time|date|type|value|total|for|duration|documents|work|status|change|information|title|is|was|with|stays|completion|allowance|limit)\b|\bpurchase\b(?! order (?:no|id))|\b(?:loan|grant|lease|funding|license) agreement\b|\bgeneral contractor\b|\bdays\b|\bsupplemental agreement\b",
    "change_order_number": r"\b(?:previous|prior|original|requisition|purchase|account|grant|loan|vendor|cost|drawing|phone|project|bid|owner|work) (?:change )?(?:no|orders?|code)\b(?! change)|\bchange orders\b|\bmodification of contract\b",
    "date": r"\b(?:contract|agreement|quote|quotation|tender|award|compl\w*|finish|meeting|due|start|proceed|received|signed|printed|run|expir\w+|opening|warranty|invoice|bid|purchase|response|council|today|complete|entered|modified|voided|status|decision|print|hearing|expiration|ship|delivery)\b.{0,12}\bdate"
    r"|\bdate (?:signed|received|due|before|after|completion|opened|started|printed|approved|accepted|authorized|executed|paid|reviewed|returned|closed|posted|required|needed)\b|\bdated \(see\b"
    r"|\b(?:rfi|rfp|rfq|asi|itb|bulletin|permit|drawings?|plans|proposal|certificate|invoice|bond) (?:was |were |is )?(?:issued|written|dated)\b"
    rf"|\bdate of (?!(?:this |the )?{_ITS_OWN}\b|issuance\b)[a-z]|\b(?!{_ITS_OWN} )[a-z][a-z'’-]* date\b",
    "requested_by": r"\b(?:prepared|issued|checked|signed|entered|approved|exported) by\b|\bfrom (?:the|this|a|our|\d)\b|\b(?:delivery|response|reply|answer|completion|payment|inspection|information|decision) requested by\b",
    "job_number": r"\bno project no\b",
    "reason": r"\breasonable\b|\breason(?:\(s\))? codes?\b|\b(?:void|rejection|denial|cancellation|withdrawal|return)[ _]?reason\b|\breason for (?:the )?(?:void|rejection|denial|cancellation|withdrawal)",
    "description": r"\bno (?:change|details)\b|^\W*(?:original|base|existing|previous|prior)(?: contract)? (?:scope|work)\b|\b(?:value|cost|amount|price|total|date|effect|status) of (?:this|the) (?:change|instruction|variation|work)\b|\bwork changed hours\b|\b(?:project|job|site|property|legal|account) description\b|\bdescription of (?:the )?(?:project|job|site|property)\b",
}
_TAIL = r"(?P<stop>\s*:|\s*\?|\.(?=\s+[a-z])|\s*$|(?=\s*[(_\[])|(?=\s(?:no\b|\S*\d))|\s)"
_COMPILED = {
    name: [(re.compile(rf"(?<![\w.'’-])(?:{pattern}){_TAIL}"), score) for pattern, score in table]
    for name, table in LABELS.items()
}
_DECOYS = {name: re.compile(pattern) for name, pattern in _DECOYS.items()}
_ANY_LABEL = re.compile("|".join(
    rf"(?:{p})" for p in [
        *(pattern for table in LABELS.values() for pattern, _ in table),
        r"(?:the )?(?:owner|contractor|(?:general|main|prime|paving) \w+|architect|engineer|consultant|vendor|builder|customer|client|subcontractor|inspector|to|cc|phone|fax|attention|attn|signature|title|name|(?:\w+ )?contacts?(?: (?:person|name|no|phone|id))?)",
        r"(?:prepared|checked|entered|issued|signed|approved|reviewed|drawn up|made out) by", r"contract (?:for|date|sum|price|time|amount)[a-z ]*",
        r"(?:project|job|city project|town project|bid|purchase order|po|account|loan|grant) (?:no|site)", r"[a-z ]{0,20}date", r"cost code|budget line|notice to proceed|trade|sheet|where|lot|fund|ward",
    ]
))
# Labels that turn up behind the value of another label on the same line.
_MORE_LABELS = re.compile(
    r"(?:project|construction|site|contract|general|field) (?:manager|engineer|architect|superintendent|coordinator|owner|address|location|title|supervisor)"
    r"|(?:calendar |working |additional |added |extra |total )?days(?: (?:added|requested|approved|extended|granted))?(?: (?:to|by) (?:the |this )?(?:contract|change|change order))?"
    r"|(?:contract |added |additional |extra )?time(?: (?:extension|added|impact|change))?|extension of time|schedule(?: impact| change)?"
    r"|(?:total )?(?:amount|cost|price|value|total)(?: (?:of|for) (?:this )?change(?: order)?)?|this change(?: order)?|status|terms|notes?|remarks|comments|address|email|location|cost code"
    r"|(?:sub)?contract (?:sum|price|amount|value|time|duration)|(?:date|day) of (?:issuance|issue)|(?:accepted|authorized|recommended|ordered|requested|submitted|initiated) by|sent"
)
_TWO_LABELS = re.compile(r"[a-z ]*\b(?:no|date|name|title|by)\.? ?/ ?[a-z. ]{1,20}")  # "CCO NO. / SUPPL."
_ENDS_A_NAME = {"project", "improvement", "improvements", "development", "scheme", "construction", "work", "works", "site", "jobsite", "location", "design"}
_JOINS_ON = re.compile(r"\b(?:the|a|an|by|of|to|for|our|your|per|and|or|with|from|each|any|this)\s*$|&\s*$", re.I)
_IN_A_LABEL = {"no", "of", "the", "to", "by", "for", "in", "co", "cor", "pco", "sco", "id", "phone", "fax", "cc", "attn", "time", "superintendent", "inspector", "homeowner", "coordinator", "architect",
               "email", "address", "status", "days", "email", "sent", "re", "builder", "owner's", "job", "po", "issuance", "supervisor", "extra", "more", "notes", "remarks"}

_CODE = re.compile(r"[A-Z]{0,4}[-/]?\d[\w./-]*")
_OWN_LABEL = re.compile(r"[A-Za-z][^\d:]{0,30}:\s")  # "for: Skarpness Drywall" answers its own question
_ITEM_NO = re.compile(r"^\s*(?:\(?(?:\d{1,2}[a-zA-Z]?|[a-zA-Z])[.)]|\d{1,2}\.\d{1,2})\s+")
_ANY_BOX = re.compile(r"[\[(]\s*[xX]?\s*[\])]")
_RULED = re.compile(r"^[_\s.-]{6,}$")
_RULE = re.compile(r"_{3,}|\.{4,}")  # the line to write on, or the dots that lead to a value
_ONLY_A_MARK = re.compile(r"\W*[xX\u2713\u2714]?\W*")
_FILLER = re.compile(r"^[\s_.:\-\u2013\u2014|~*#]+|[\s_:\-\u2013\u2014|~*]+$")


@dataclass
class Hit:
    """One place where a label was found."""

    score: float
    text: str       # what answers the label, or "" when the place for the value is empty
    where: str      # "same", "right", "below", "above" or "blank"
    row: int
    cell: int       # which cell of the row holds the label
    label: str      # the text of that cell

    @property
    def quote(self) -> str:
        return self.label if self.where == "same" else f"{self.label} {self.text}".strip()


_PLACEHOLDER = re.compile(r"^\s*(?:\[[^\[\]]{2,}\]|<[^<>]{2,}>|\{[^{}]{2,}\})\s*$")
_ASKS = re.compile(r"\b(?:name|number|no|date|amount|insert|enter|describe|description|type|select|choose|your|title|address|reason|representative|days)\b|mm|dd|yy|#", re.I)


def clean(text: str) -> str:
    """Trim the dots, rules and underscores that forms put around a value.

    "[Project Name]" on a form that nobody has filled in counts as empty.
    """
    if _PLACEHOLDER.match(text) and _ASKS.search(text):
        return ""
    text = re.sub(r"_{2,}|\.{3,}", " ", text)
    previous = None
    while previous != text:
        previous, text = text, _FILLER.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


_NO_ANSWER = re.compile(
    r"\W*(?:none|n ?/? ?a|n\.a\.?|nil|(?:various|multiple)(?: (?:projects|jobs|sites|locations))?|tb[dac]|t\.b\.[dac]\.?|unknown|blank|not (?:applicable|known|available|provided|given|stated|specified|listed|assigned|determined|yet \w+)|to be (?:determined|confirmed|advised|assigned|provided|filled in)"
    r"|same(?: as (?:above|below|before))?|(?:as|see|refer to) (?:the )?(?:above|below|attach(?:ed|ment)s?|enclos(?:ed|ure)|reverse|next page|other side)(?: [a-z]+){0,3}"
    r"|(?:click|tap)(?: or (?:click|tap))? (?:here )?to (?:enter|add|choose|select)\b.*|(?:enter|insert|type|select|choose) (?:text|name|description|date|here|one|an?|the|your)\b.*|x{3,})\W*", re.I)


def says_nothing(text: str) -> bool:
    """True for "N/A", "TBD", "see attached" and the grey hints of a form, which stand where an answer should be."""
    return bool(_NO_ANSWER.fullmatch(text[:120]))


def is_label(text: str) -> bool:
    """True when a cell holds a label and not a value."""
    folded = re.sub(r"\b(?:usd|cad|gbp|eur|aud|nzd)\b|[%$£€*]|(?<=\w )\([^)]*\)", "", fold(_ITEM_NO.sub("", text)).text).strip(" ._")
    if not folded:
        return False
    if folded.endswith((":", "?")):
        return True
    if _ANY_LABEL.fullmatch(folded) or _TWO_LABELS.fullmatch(folded):
        return True
    words = re.findall(r"[a-z]{2,}", folded)
    known = [w for w in words if (w in VOCABULARY or w == "no") and w[:3] not in MONTHS]
    return bool(words) and not re.search(r"\d", folded) and len(known) >= 0.75 * len(words) and len(words) <= 6


def is_label_of(name: str, label: str) -> bool:
    """True when a folded label plainly names this field."""
    return any(score >= 2.5 and pattern.search(label) for pattern, score in _COMPILED[name])


def is_about_another(name: str, label: str) -> bool:
    """True when a folded label comes close to this field but means something else, as "contract date" does for the date."""
    return bool(_DECOYS[name].search(label)) and not is_label_of(name, label)


def is_header(row: Row) -> bool:
    """True for a row of headings, where the values sit underneath."""
    return len(row.cells) >= 2 and sum(is_label(c.text) for c in row.cells) >= max(2, 0.6 * len(row.cells))


def _in_pairs(rows: list[Row], i: int) -> bool:
    """True for "Contract | 4410-01 | Status | Submitted", which looks like a row of headings but has its values beside them."""
    cells = rows[i].cells
    if len(cells) < 4 or len(cells) % 2 or not all(is_label(c.text) for c in cells[::2]) or all(is_label(c.text) for c in cells[1::2]):
        return False
    return i + 1 == len(rows) or len(rows[i + 1].cells) != len(cells) or is_label(rows[i + 1].cells[0].text)


def _next_label(text: str, after: int = 0) -> int | None:
    """Where the next "Label:" starts, when it stands behind other text on the same line.

    Only words that forms are made of can be part of the label. In "Mill Street Garage
    Change Order No: 5" the garage belongs to the value in front.
    """
    folded = fold(text)
    for colon in re.finditer(r"\s?:(?=\s|$)", folded.text):
        words = [m for m in re.finditer(r"[^\s]+", folded.text[: colon.start()])][-6:]
        best = None
        for n in range(1, len(words) + 1):
            first = words[-n]
            if first.group() not in VOCABULARY and first.group() not in _IN_A_LABEL:
                break
            span = folded.text[first.start(): colon.start()]
            whole = _ANY_LABEL.fullmatch(span) or _MORE_LABELS.fullmatch(span)
            start = folded.original_start(first.start())
            if whole and start > after and not text[start].islower() and not (best is not None and first.group() in _ENDS_A_NAME and n > 2):
                best = start
        if best is not None and text[:best].strip() and not _JOINS_ON.search(text[:best]):
            return best
    return None


def cut_at_label(text: str) -> str:
    """Drop everything from the next "Label:" onwards, for cells that run together."""
    return text[: _next_label(text)]


def split_labels(rows: list[Row]) -> None:
    """Give every "Label: value" its own cell where a line holds several with single spaces between them."""
    for row in rows:
        cells = []
        for cell in row.cells:
            cells.append(cell)
            while opens_with_label(cells[-1].text):
                text = cells[-1].text
                cut = _next_label(text, text.index(":"))
                while cut is not None and not text[cut - 1].isspace():  # "Owner:____Contractor:" is one word on the page
                    cut = _next_label(text, cut)
                if cut is None:
                    break
                words, n = cells[-1].words, len(text[:cut].split())
                cells[-1:] = [Cell(words[:n]), Cell(words[n:])]
        if len(cells) > len(row.cells):
            row.cells = cells
            row.__dict__.pop("text", None)


def opens_with_label(text: str) -> bool:
    """True for "Change amount: $5,000.00" and every other line that starts with a label and a colon."""
    label = fold(text.partition(":")[0]).text.strip()
    return ":" in text and 0 < len(label.split()) <= 7 and (bool(_ANY_LABEL.fullmatch(label)) or all(w in VOCABULARY or w in _IN_A_LABEL for w in re.findall(r"[a-z']{2,}", label)))


def find(rows: list[Row], name: str, accept: Callable[[str], bool], running: frozenset[int] = frozenset()) -> Iterator[Hit]:
    """Every place where the field's label appears, with the text that answers it.

    accept says whether a piece of text could be a value of this field at all, so
    that a date is not taken for a name and a heading is not taken for either.
    running holds the rows that continue a sentence from the row above.
    """
    for i, row in enumerate(rows):
        for k, cell in enumerate(row.cells):
            text = _ITEM_NO.sub("", ticked(cell.text))
            if not clean(text):
                continue
            folded = fold(text)
            matches = [(m, score) for pattern, score in _COMPILED[name] for m in pattern.finditer(folded.text)]
            if not matches:
                continue
            m, score = max(matches, key=lambda pair: pair[1] - 0.02 * pair[0].start() + 0.6 * (":" in pair[0]["stop"]))
            stop = m["stop"].strip()
            if i in running and stop != ":" or not stop and re.match(r"\s*(?:was|is|are|has|have|had|will|in|of)\b", folded.text[m.end():]):
                continue  # the words of a sentence, not a label
            if stop == "." and m.start() > 0:
                continue  # "1. Work. The brick wall is deleted" has a heading in front, other full stops do not
            if _DECOYS[name].search(folded.text[max(0, m.start() - 25): m.end() + 14]):
                continue
            if m.start() > 0 and stop != ":" and len(folded.text.split()) > 9:
                continue  # deep inside a sentence
            if m.start() > 0 and stop != ":" and folded.text[m.start() - 2: m.start()] != "/ ":  # "Datum / Date" is one label
                score -= 1.0  # in the middle of a line, so perhaps not a label at all
            rest = clean(cut_at_label(text[folded.original_end(m.end()):]))
            rest = re.sub(r"^(?:[^=]{0,30}\s)?=\s+", "", rest)  # "project name on the paperwork = Fenwick Self Storage"
            rest = clean(re.sub(r"^\((?:name|title|check|mark|continue|give|leave|if|office|district|may|use)[^)]*\)?|^\([^)]{1,40}\)$", "", rest, flags=re.I))
            if stop == ":" and says_nothing(rest):
                yield Hit(score, "", "blank", i, k, cell.text)
                continue
            value = _whole(rows, _spot(rows, i, k, rest, cell.x0), name, rest, accept) if rest else None
            if value:
                yield Hit(score - (0.0 if stop else 0.3), value, "same", i, k, cell.text)
                continue
            if rest and not (_CODE.fullmatch(rest) and k + 1 < len(row.cells)) or (m.start() > 0 and stop != ":" and len(folded.text.split()) > 6):
                continue
            yield _beside_or_below(rows, i, k, name, score, accept)


def answers_itself(text: str) -> bool:
    """True for "Owner: City of Harlow", which is no answer to an empty "Requested by:" on its left."""
    return bool(_OWN_LABEL.match(text))


def _is_another_field(name: str, text: str) -> bool:
    """Like answers_itself, but a project or a description may hold a colon of its own."""
    label = _OWN_LABEL.match(text)
    if not label or name not in ("project_name", "description", "reason"):
        return bool(label)
    return opens_with_label(text) and not is_label_of(name, fold(label.group()).text)


def _beside_or_below(rows: list[Row], i: int, k: int, name: str, score: float, accept: Callable[[str], bool]) -> Hit:
    row = rows[i]
    beside = row.cells[k + 1].text.rstrip() if k + 1 < len(row.cells) else ":"
    header = not (row.cells[k].text.rstrip().endswith(":") and len(row.cells) == 2 and not beside.endswith((":", "?"))) and is_header(row) and (len(row.cells) >= 4 or k + 1 >= len(row.cells) or is_label(row.cells[k + 1].text)) and not _in_pairs(rows, i)
    if not header:
        for n, other in enumerate(row.cells[k + 1: k + 3], k + 1):
            if re.fullmatch(r"\([^)]*\)", other.text):
                continue  # "(mark one)"
            text = clean(cut_at_label(ticked(other.text)))
            answers = n == k + 1 and row.cells[k].text.rstrip().endswith(":") and not other.text.rstrip().endswith((":", "?"))  # "Requested by:   Owner"
            if answers and says_nothing(text):
                return Hit(score, "", "blank", i, k, row.cells[k].text)
            if not text or _is_another_field(name, other.text) or is_label(other.text) and not answers:
                break
            value = _whole(rows, _spot(rows, i, n, text, row.cells[k].x0), name, text, accept)
            if value:
                return Hit(score, value, "right", i, k, row.cells[k].text)
            if not _CODE.fullmatch(text):
                break  # only a code may stand between a label and its value, as in "JOB  25-031  Tallowick Offices"
    over = _above_the_line(rows, i, k)
    if over and accept(over):
        return Hit(score, over, "above", i, k, row.cells[k].text)
    under = below(rows, i, k)
    spot = _spot_below(rows, i, k, under) if under else None
    caption = spot and spot.cell.text.rstrip().endswith(":") and name not in ("description", "reason")  # "Requested by:" over "Retainage:"
    if under and not caption and not is_label(under) and not _OWN_LABEL.match(under):
        value = _whole(rows, spot, name, under, accept)
        if value:
            return Hit(score - 0.1, value, "below", i, k, row.cells[k].text)
    return Hit(score, "", "blank", i, k, row.cells[k].text)


def _above_the_line(rows: list[Row], i: int, k: int) -> str:
    """The value when the form prints its labels underneath the ruled lines."""
    if i < 2 or rows[i - 1].page != rows[i].page:
        return ""
    cell = rows[i].cells[k]
    if not any(_RULED.match(c.text) and c.x0 <= cell.x1 and c.x1 >= cell.x0 for c in rows[i - 1].cells):
        return ""
    return clean(" ".join(c.text for c in rows[i - 2].cells if c.x0 <= cell.x1 + 10 and c.x1 >= cell.x0))


# Values that go on in the next line -----------------------------------------------

@dataclass(frozen=True)
class _Spot:
    """Where a line of a value stands, and the edges of the space it can fill."""

    row: int
    cell: Cell
    start: float  # where the value starts
    left: float   # where its label starts
    right: float  # where the next column starts

    @property
    def letter(self) -> float:
        """The width of one letter."""
        return (self.cell.x1 - self.cell.x0) / max(len(self.cell.text), 1)


def _spot(rows: list[Row], i: int, k: int, text: str, left: float, right: float = float("inf")) -> _Spot | None:
    """The place of a value that fills its cell up to the end, or None when something else follows it there."""
    cell, beside = rows[i].cells[k], rows[i].cells[k + 1:]
    words = cell.words[-40:]
    start = next((words[n].x0 for n in range(len(words) - 1, -1, -1) if clean(" ".join(w.text for w in words[n:])) == text), None)
    return _Spot(i, cell, start, left, min([right, *(c.x0 for c in beside[:1])])) if start is not None else None


def _spot_below(rows: list[Row], i: int, k: int, text: str) -> _Spot | None:
    """The place of a value that was found underneath its label."""
    right = min([float("inf"), *(c.x0 for c in rows[i].cells[k + 1: k + 2])])
    under = ((j, n, c) for j in range(i + 1, min(i + 4, len(rows))) for n, c in enumerate(rows[j].cells) if clean(c.text) == text)
    return next((_spot(rows, j, n, text, c.x0, right) for j, n, c in under), None)


def _whole(rows: list[Row], spot: _Spot | None, name: str, text: str, accept: Callable[[str], bool]) -> str | None:
    """The value that starts with text and the lines below that it goes on in, or None when it is no value of this field.

        Project:  Mill Street Garage Roof     Grant No.:  12-0034
                  and Drain Repairs
    """
    best = text if accept(text) else None
    if name in ("description", "reason") or name == "date" and best:
        return best  # a description is read line by line in its own reader
    for _ in range(3):
        under = _next_line(rows, spot) if spot else None
        if not under or not _belongs(rows, spot, under, name):
            break
        said, spot = spot.cell.text.rstrip(), under
        dash = re.search(r"(\s?)[-\u2013]$", said)
        between = dash[0] + dash[1] if dash else "" if re.search(r"\S/$", said) else " "
        text = f"{text}{between}{clean(under.cell.text)}"
        if accept(text):
            best = text
        elif best:
            break
    return best


def _next_line(rows: list[Row], spot: _Spot) -> _Spot | None:
    """The line close below, when it has nothing else in it between the edge of the label and the next column."""
    row = rows[spot.row]
    for j in range(spot.row + 1, min(spot.row + 4, len(rows))):
        if rows[j].page != row.page or rows[j].top - row.bottom > 0.7 * max(row.bottom - row.top, 0.9):
            return None
        inside = [c for c in rows[j].cells if c.x1 > spot.left and c.x0 < spot.right - spot.letter]
        if inside:
            right = inside[1].x0 if len(inside) > 1 else spot.right
            return _Spot(j, inside[0], inside[0].x0, spot.left, right) if right > spot.cell.x1 + spot.letter else None
    return None


# A value that ends like this is not finished: "Repairs to the", "Fire Station No.", "Reroofing (Phase 2".
_UNFINISHED = re.compile(r"(?:\b(?:and|of|the|a|an|for|at|in|to|on|over|under|near|between|from|by|with|along)|&|/|[-\u2013]|\bno\.)$|\([^()]*$", re.I)
_MORE_OF_THE_WORK = re.compile(r"(?:site |building )?(?:additions?|improvements?|development|extension)", re.I)  # labels in other places, but here the end of a name
_SUFFIX = r"(?:inc|llc|l\.l\.c|ltd|llp|pllc|lp|corp|corporation|co|company|pty|plc)\b\.?"
_FIRM = rf"(?:builders?|contractors?|contracting|constructors?|construction|engineers?|engineering|architects?|associates|partners|group|services|consultants?|surveyors|{_SUFFIX})"
_REST_OF_A_FIRM = re.compile(rf"(?:(?:&|and) )?(?:{_FIRM}[\s,.]*)+", re.I)  # "Constructors, Inc.", but not "Construction Manager"
_SOMETHING_ELSE = re.compile(
    r"\b(?:(?:sub)?contract|agreement|job|project|bid|proposal|change order|purchase order|p\.?o\.?|license|permit|file|account)\b\W*(?:(?:no|number)\b)?\W*(?:[A-Z]+ )?[\w./-]*\d"  # "our subcontract 0417-B"
    r"|^\W*(?:attn|attention|c/o|tel|phone|fax|e-?mail|license[ds]?)\b"
    rf"|\s{_SUFFIX}\W*$|^(?:the )?(?:city|town|township|county|village|borough|state|province|university|college|department|dept|office|board) of\b"
    rf"|\w \w.*\b(?:district|authority|department|commission|council|association|board|committee|agency|trust|foundation)$|\w \w.*\b{_FIRM}$"
    r"|^(?:replace|install|remove|furnish|provide|add|relocate|delete|construct|demolish|revise|modify)\b", re.I)


def _belongs(rows: list[Row], spot: _Spot, under: _Spot, name: str) -> bool:
    """True when the line below is the rest of a value and not the next thing on the form."""
    said, more = spot.cell.text[-200:].rstrip(), clean(under.cell.text[:200])
    unfinished = bool(_UNFINISHED.search(said))
    if min(abs(under.start - spot.start), abs(under.start - spot.cell.x0)) > 0.6 * spot.letter and not (unfinished and under.start > spot.left + spot.letter):
        return False
    of_a_name = name not in ("date", "contract_number", "change_order_number", "requested_by")
    if is_label(more) and not (of_a_name and _MORE_OF_THE_WORK.fullmatch(more)) or opens_with_label(more) or _OWN_LABEL.match(more) or not more or says_nothing(more):
        return False
    if len(more) > 120 or _ITEM_NO.match(rows[under.row].text) or _ANY_BOX.search(more) or _RULE.search(under.cell.text):
        return False
    if name == "date":
        return True  # "November 6," over "2025"
    if name in ("contract_number", "change_order_number"):
        return bool(re.search(r"\w[-/]$", said))  # "MS-2025-" over "1187"
    if unfinished:
        return True
    if not said.endswith(",") and not _had_no_room(rows, spot, under):
        return False
    if name == "requested_by":
        return bool(_REST_OF_A_FIRM.fullmatch(more))  # "Bell Ridge" over "Constructors, Inc.", but not a person over a company
    return not is_address(more) and not _SOMETHING_ELSE.search(more)


def _had_no_room(rows: list[Row], spot: _Spot, under: _Spot) -> bool:
    """True when the first word of the next line would not have fitted behind the value."""
    first = under.cell.words[0]
    end = spot.cell.x1 + spot.letter + first.x1 - first.x0
    if end > under.right - 2 * spot.letter:
        return True
    if under.start <= spot.left + spot.letter:
        return False
    # Nothing stands under the label, so the widest value nearby shows how wide this column is.
    near = [c for row in rows[max(0, spot.row - 12): spot.row + 13] if row.page == rows[spot.row].page for c in row.cells]
    return end > max((c.x1 for c in near if abs(c.x0 - under.start) <= 0.6 * spot.letter), default=0.0) + 0.1 * spot.letter


_STATE = r"(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])"
_ADDRESS = re.compile(
    r"^\W*(?:\d+|(?i:p\.? ?o\.? box))\b|\d{3}[-.]\d{4}|@"                                                             # "410 Fern Avenue"
    r"|^(?:[A-Z][\w.'’-]* ){1,3}(?i:street|st|road|rd|avenue|ave|lane|ln|drive|dr|boulevard|blvd|highway|hwy)\b\.?(?:,|$)"  # "Station Road, Harlow"
    rf"|\b[A-Z]{{2}} \d{{5}}\b|[a-z],? \d{{5}}(?:-\d{{4}})?$|, {_STATE}\.?$"                                                # "Harlow, Vermont 05999"
    r"|\b[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}\b|\b[A-Z]\d[A-Z] \d[A-Z]\d\b|(?i:\b(?:suite|floor) \d+$)")


def is_address(text: str) -> bool:
    """True for a line of an address: a street, a town with its state, a postcode, a phone number."""
    return bool(_ADDRESS.search(text))


_HINT = re.compile(r"\([^()\d$]*\b(?:name|address|number|date|describe|check|mark|list|insert|enter|attach|include|use|if|see)\b[^()\d$]*\)", re.I)


def is_hint(text: str) -> bool:
    """True for "(name, address)" and other instructions in brackets that a form prints under its labels."""
    return len(text) < 300 and bool(_HINT.fullmatch(text.strip()))


def below(rows: list[Row], i: int, k: int) -> str:
    """The text under a cell, limited to the width of its column. A printed hint such as "(name, address)" is passed over."""
    row, cell = rows[i], rows[i].cells[k]
    left = row.cells[k - 1].x1 + 1 if k else float("-inf")
    right = row.cells[k + 1].x0 - 1 if k + 1 < len(row.cells) else float("inf")
    for under in rows[i + 1: i + 4]:
        if _ONLY_A_MARK.fullmatch(under.text):
            continue
        if under.page != row.page or under.top - row.bottom > 3.5 * max(row.bottom - row.top, 1):
            break
        sets = [c for c in under.cells if len(_ANY_BOX.findall(c.text)) >= 2]  # a set of boxes for every column, or one across the page
        own = next((c.text for c in sets if cell.x0 - 40 <= c.x0 < right), "") if len(sets) > 1 else under.text
        options = ticked(own) if len(_ANY_BOX.findall(own)) >= 2 else None
        picked = re.sub(r"(?i)^other\W+(?:name|specify)?\W*", "", options) if options is not None else _in_column(under, cell, left, right)
        if not is_hint(picked):
            return clean(picked)
    return ""


_GOES_ON = re.compile(
    r"(?:\b(?:of|for|to|by|in|on|at|as|from|with|per|and|or|the|an?|this|before|after|including|incorporating|through|thru|under|upon|is|was|be|will)|[,&])$", re.I)
_NAME_TO_COME = re.compile(  # "Approved by" is a caption of its own
    r"\b(?:requested|prepared|approved|submitted|signed|authorized|authorised|issued|reviewed|accepted|recommended|checked|ordered|proposed|written|received|sent|made|drawn|executed) (?:by|to|for)$", re.I)


def began_above(rows: list[Row], i: int, cell: Cell, depth: int = 2) -> str:
    """The text above a cell when its label began there, as in "Contract sum prior to" over "this change order   $100,000.00"."""
    if not i or not depth or rows[i - 1].page != rows[i].page or is_header(rows[i - 1]):
        return ""
    above = rows[i - 1]
    over = next((c for c in above.cells if abs(c.x0 - cell.x0) < 15), None)
    text = ticked(over.text).strip() if over else ""
    if not text or re.search(r"[\d.:]", "".join(c.text for c in above.cells if c.x0 >= over.x0)) or rows[i].top - above.bottom > 0.7 * max(above.bottom - above.top, 0.9):
        return ""
    value = next((c for c in rows[i].cells if c.x0 > cell.x0), cell)
    if any(over.x0 < c.x0 < value.x1 for c in above.cells):
        return ""  # "Invoice to      Mill Street Partners" has its answer
    runs_on = _GOES_ON.search(text) and not _NAME_TO_COME.search(text) or cell.text[:1].islower() and text[:1].isupper() and " " in text
    return f"{began_above(rows, i - 1, over, depth - 1)} {text}".strip() if runs_on else ""


def heading_over(rows: list[Row], i: int, cell: Cell) -> str:
    """The folded heading of a block that a cell stands in, such as "Change in Contract Times"."""
    for row in reversed(rows[max(0, i - 20): i]):
        for over in row.cells if row.page == rows[i].page else []:
            words = fold(over.text).text.strip(" .:")
            if over.x0 <= cell.x1 and over.x1 >= cell.x0 and not re.search(r"\d", row.text) and re.match(r"(?:change|adjustment|effect)s? (?:in|to|of|on)\b", words):
                return words
    return ""


def under_a_caption(rows: list[Row], i: int, k: int) -> Iterator[tuple[int, str]]:
    """Row and text of the lines below a caption, in a form with one column for the price and one for the time."""
    row = rows[i]
    right = row.cells[k + 1].x0 if k + 1 < len(row.cells) else float("inf")
    for j in range(i + 1, min(i + 5, len(rows))):
        if rows[j].page != row.page:
            return
        text = " ".join(c.text for c in rows[j].cells if row.cells[k].x0 - 15 <= c.x0 < right)
        if text:
            yield j, text


def _in_column(row: Row, label: Cell, left: float, right: float) -> str:
    """The part of a row that sits in the column of a heading."""
    inside = [c for c in row.cells if c.x0 < right and c.x1 > left]
    if not inside:
        return ""
    cell = min(inside, key=lambda c: abs(c.x0 - label.x0))
    if cell.x0 - label.x1 > 40 or label.x0 - cell.x1 > 25:
        return ""
    if re.fullmatch(r"\(?(?:\d{1,2}|[a-z])[.)]", cell.words[0].text):
        return ""  # the first item of a list, not an answer
    if cell.x1 <= right + 1 or (len(row.cells) == 1 and cell.x0 <= label.x1):
        return cell.text
    return " ".join(w.text for w in cell.words if left <= w.x0 < right)


# Labels that go on in the next line -----------------------------------------------

def join_labels(doc: Document) -> Document:
    """A copy in which a label that a narrow column broke in two or three stands on one line.

        Date of          June 3, 2025
        Change Order:

    The document itself keeps its printed lines, because the answers of a model are held against those.
    """
    pages = []
    for page in doc.pages:
        rows = [replace(row, cells=list(row.cells)) for row in page.rows]
        for i, first, rest in _broken_labels(rows):
            words = [w for c in (first, *rest) for w in c.words]
            step = (max(c.x1 for c in (first, *rest)) - first.x0) / len(words)
            whole = Cell([replace(w, x0=first.x0 + n * step, x1=first.x0 + (n + 1) * step) for n, w in enumerate(words)])
            for row in rows[i: i + 3]:
                row.cells = [whole if c is first else c for c in row.cells if not any(c is part for part in rest)]
                row.__dict__.pop("text", None)
        pages.append(replace(page, rows=[row for row in rows if row.cells]))
    return Document(pages, doc.problems)


def _broken_labels(rows: list[Row]) -> list[tuple[int, Cell, list[Cell]]]:
    """Row, first line and further lines of every label that goes on underneath, beside the value on its right."""
    found = []
    for i, row in enumerate(rows):
        for k in range(0 if is_header(row) else len(row.cells) - 1):
            rest = _rest_of_a_label(rows, i, k)
            kind = _how_it_is_broken(rows, i, k, rest) if rest else ""
            if kind:
                found.append((kind, i, row.cells[k], rest))
    # Where a form breaks one label for sure, it breaks the likely ones above and below too, if every other label there ends in a colon.
    breaks = {round(first.x0) for kind, _, first, _ in found if kind == "sure"}
    pieces = {id(c) for _, _, first, rest in found for c in (first, *rest)}
    others = [c for row in rows for c in row.cells[:-1] if round(c.x0) in breaks and id(c) not in pieces]
    breaks -= {round(c.x0) for c in others if is_label(c.text) and not c.text.rstrip().endswith(":")}
    return [(i, first, rest) for kind, i, first, rest in found if kind == "sure" or round(first.x0) in breaks]


def _rest_of_a_label(rows: list[Row], i: int, k: int) -> list[Cell]:
    """The lines underneath that finish a label, up to the one with the colon. "Change Order:" finishes "Date of"."""
    first, value = rows[i].cells[k: k + 2]
    spot, said, rest = _Spot(i, first, first.x0, first.x0, value.x0), first.text, []
    while len(rest) < 2 and re.fullmatch(r"[^\d:?()_]{2,40}", spot.cell.text):
        under = _next_line(rows, spot)
        if not under or abs(under.start - first.x0) > 0.6 * spot.letter:
            break
        rest.append(under.cell)
        said, spot = f"{said} {under.cell.text}", under
        if re.search(r":\s*$", said) or re.fullmatch(r"(?i)(?:no|number)\.?", under.cell.text):
            return rest if is_label(said.rstrip(" :.")) and not re.search(r"\d", said) else []
    return []


def _stands_alone(label: str) -> bool:
    return bool(_ANY_LABEL.fullmatch(label) or _MORE_LABELS.fullmatch(label))


def _how_it_is_broken(rows: list[Row], i: int, k: int, rest: list[Cell]) -> str:
    """Say "sure" when neither half means anything alone, "likely" when only the value does not object, or nothing."""
    first, value = rows[i].cells[k: k + 2]
    spot = _spot(rows, i, k + 1, clean(value.text), max(c.x1 for c in (first, *rest)))
    under = _next_line(rows, spot) if spot else None
    unfinished = bool(under and _UNFINISHED.search(value.text))
    aligned = under and abs(under.start - value.x0) <= 0.6 * spot.letter
    if under and under.row < i + 1 + len(rest) and not (aligned and (unfinished or _had_no_room(rows, spot, under))):
        return ""  # the second line has an answer of its own
    ahead, behind = (fold(text).text.strip(" .:") for text in (first.text, " ".join(c.text for c in rest)))
    if re.fullmatch(r"no|name", behind):
        return "sure" if not aligned and re.search(r"\d" if behind == "no" else r"[A-Za-z]{3}", value.text) and (behind == "name" or len(value.words) == 1) else ""
    if unfinished or re.search(r"\w (?:of|in|to|for|by|the|and)$", ahead) and not _stands_alone(ahead) or rest[0].text[0].islower() and not _stands_alone(behind):
        return "sure"
    return "likely"


def pair_columns(doc: Document) -> Document:
    """Put labels and values side by side when they were read one column after the other.

    Text copied out of a PDF often lists five labels and then the five answers.
    """
    for page in doc.pages:
        split_labels(page.rows)
        rows, i = page.rows, 0
        while i < len(rows):
            n = _column_length(rows, i)
            for j in range(i, i + n):
                rows[j].cells.append(_moved(rows[j + n].cells[0], rows[j].cells[0]))
                rows[j].__dict__.pop("text", None)
            del rows[i + n: i + 2 * n]
            i += max(n, 1)
        page.__dict__.pop("text", None)
    for name in ("rows", "text"):
        doc.__dict__.pop(name, None)
    return doc


_A_STATUS = re.compile(r"(?i)\W*(?:approved|pending|rejected|denied|void|draft|open|accepted)\W*")


def _column_length(rows: list[Row], i: int) -> int:
    """How many single labels start at row i and are followed by as many single values."""
    run = 0
    while i + run < len(rows) and len(rows[i + run].cells) == 1 and len(rows[i + run].text) < 60:
        run += 1
    for n in range(min(run // 2, 12), 2, -1):
        labels, values = rows[i: i + n], rows[i + n: i + 2 * n]
        only_money = all(len(find_money(r.text, need_symbol=False)) == 1 and not re.search(r"[A-Za-z]{3}", r.text) for r in values)
        if only_money and not any(find_money(r.text) for r in labels):
            return n
        if n >= 4 and sum(is_label(r.text) for r in labels) >= n - 1 and not any(is_label(r.text) and not _A_STATUS.fullmatch(r.text) or opens_with_label(r.text) for r in values):
            return n
    return 0


def _moved(value: Cell, label: Cell) -> Cell:
    """A copy of the value cell that stands to the right of the label."""
    shift = max(label.x1 + 20 - value.x0, 0)
    return Cell([replace(w, x0=w.x0 + shift, x1=w.x1 + shift) for w in value.words])
