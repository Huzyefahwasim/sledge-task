"""What is the name of a person, a company or a public body, and what only stands near one."""

from __future__ import annotations

import re

from ..fields import JOB_TITLE
from ..labels import clean, is_label, says_nothing
from ..parse import find_dates
from ..wording import VOCABULARY, ticked

_SUFFIX = r"(?:(?:Inc|LLC|L\.L\.C|Ltd|Co|Corp|Company|PLLC|LLP|LP|PC|P\.C|Pty)\b|(?:Jr|Sr|III|II)\b(?!\.? [A-Z]))\.?"
_DATED = r"(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d|(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day\b)"
WORD = rf"(?!{_DATED})[A-ZÀ-ÖØ-Þ][\w.'’&-]{{0,30}}"
NAME = rf"(?:\d{{1,2}}[A-Z]? )?{WORD}(?: (?:&|and|of|the|for|{WORD})){{0,7}}(?:,? {_SUFFIX})*"

# A part that somebody plays in the contract. It is an answer as well, but a name says more.
PARTY = r"(?:owner|homeowner|contractor|subcontractor|architect|engineer|client|customer|consultant|tenant|landlord|developer|designer|builder|a/e)"
PARTY_ONLY = re.compile(rf"(?:(?:general|prime|main|project|design) )?{PARTY}(?:['’]s (?:representative|rep|agent))?", re.I)
_PARTIES = re.compile(rf"(?:the )?{PARTY}(?:\s*(?:&|\band\b)\s*(?:the )?{PARTY})+|(?!.*contractor){PARTY}\s*/\s*{PARTY}", re.I)
# "Owner / Architect / Contractor (circle one)" and "__X__ Owner   ____ Architect", printed for somebody to choose from
_CHOICE = re.compile(rf".*(?:\bx_|_x\b|_x_|[a-z]\W*__+\W*[a-z])|\W*(?:the )?{PARTY}(?:\s*(?:/|,|\bor\b)?\s*(?:or )?(?:the )?{PARTY}\b)+|.*\((?:please )?(?:circle|check|mark|select|choose|pick|tick) ", re.I)
_OTHER = re.compile(r"\W*other\b\s*(?:\([^)]*\)\s*:?|:|-|(?:please )?specify\s*:)\s*(?=\w)", re.I)  # "Other (specify): Fire Marshal"
OFFICE = r"(?:manager|superintendent|inspector|marshal|official|principal|district|city|county|state|town|village|board|authority|agency|department)"
ROLE = re.compile(rf"(?i:(?:[\w'’]+ ){{0,2}}(?:{PARTY}|{OFFICE})(?:['’]s (?:representative|rep|agent))?)(?: of (?:record|[A-Z][\w'’-]*(?: [A-Z][\w'’-]*){{0,3}}))?")

# Words in the name of a company or a public body that are not part of a person's name.
_FIRM = re.compile(
    r"&|\b(?:paving|roofing|plumbing|heating|cooling|painting|flooring|building|engineering|consulting|contracting|landscaping|excavating|trucking|framing|glazing|welding|planning|purchasing|surveying"
    r"|testing|drilling|coating|fencing|lighting|wiring|rigging|hauling|grading|training|manufacturing|marketing|inc|llc|ltd|co|corp\w*|compan\w+|llp|pllc|group|partner\w*|associat\w+|assn|bros|brothers|sons|builders?|construct\w+|contractors|electric\w*|mechanical|masonry|concrete|steel"
    r"|drywall|millwork|carpentry|engineers|architects|designs?|services?|systems|solutions|supply|lumber|industries|enterprises|holdings|properties|realty|developers?|development|management|homes|bank|trust"
    r"|foundation|works|city|town(?:ship)?|village|county|state|borough|parish|district|department|dept|division|authority|agency|board|commission|committee|council|office|bureau|ministry|schools?|elementary|academy"
    r"|university|college|library|hospital|clinic|church|museum|club|society|cent(?:er|re)|institute|police|fire|public|parks|housing|transit|team|crew|staff|branch|plant|campus|yard|friends|trustees|residents|league|legion|lodge|united way|(?:arch)?diocese|jv)\b", re.I)
_CHURCH = re.compile(r"(?:our lady|saints?|sts?\b\.?|holy|sacred|blessed)(?!\w)", re.I)  # "Our Lady of Mercy School" is one name, "Dana Whitlock of Harlow Schools" is a person
_FIRM_WITH_COMMAS = re.compile(r"[A-Z][\w'’-]+(?:, [A-Z][\w'’-]+)*,? (?:&|and) [A-Z]")                            # "Adler, Boone & Crane LLP"
_SURNAME_FIRST = re.compile(r"(?:(?:de|la|van|von|der|den|del|di|da) ){0,2}[A-Z][\w'’-]+, (?P<first>[A-Z](?:[\w'’-]+|\.))(?: [A-Z]\.?)?(?=\s*(?:$|[,(;]))")  # "Whitlock, Dana"
_SEPARATOR = re.compile(rf"\s*[()\[\]<>:;|]\s*|\s*,(?!\s*{_SUFFIX})\s*|\s+[-\u2013\u2014/]\s+")
_UNIT = re.compile(r"\b(?:division|department|dept|office|branch|section)\b", re.I)  # "Engineer, Water Division" names no one else
_NUMBERED = re.compile(r"\b(?:district|division|region|ward|zone|local|station|school|post|precinct|council|department)\.? (?:no\.? ?|# ?)?\d{1,4}\b", re.I)  # "Fire District 2"
_JOINING = {"and", "of", "the", "for", "de", "la", "van", "von", "der", "den", "del", "di", "da", "y"}

SHORT = r"(?:Dept|Univ|Corp|Const|Constr|Assoc|Bros|Engr|Mgmt|Natl|Intl|Supt|Admin|Auth|Dist|Distr|Elec|Mech|Tech|Govt|Bldg|Serv|Comm|Contr|Asst|Prof|Capt|Inc|Ltd|LLC|Rev|Gen|Sgt|Hon|Ing|Arq|Lic|Sra|Eng|Arch|Insp|Cllr|Col|Maj|Dir|Chas|Geo|Jas)"
_END = re.compile(rf"\b(?!{SHORT}\.)[A-Za-z]*[a-z]{{3}}(?P<dot>\.)\s+(?=[A-Z])", re.I)
# What can follow a name: "Dana Whitlock 555-0142", "Dana Whitlock on behalf of the Owner", "Dana Whitlock last week"
_BEHIND = re.compile(
    rf"\s+(?:(?:tel|phone|fax|date|signature|initials|verbal\w*)\b|(?:ext\b\.?|x|#)\s*\d|(?:cell|mobile|e-?mail)\s*[:.]?\s*[\d(]|\(?\d{{1,3}}\)?[-./]\s*\d|\(\d{{3}}\) \d|{_DATED}|\S{{1,60}}@|(?:dated|via|per|c/o|on behalf of)\b|by (?:phone|e-?mail|letter|text)\b).*$", re.I)
_AFTER_INC = re.compile(r"^(.*?\b(?:Inc|LLC|Ltd|LLP|PLLC)\b\.?)\s.*$")
_GOES_ON = re.compile(
    rf"^((?i:{PARTY}|{OFFICE})|[A-Z][\w.'’-]*(?: (?:(?:of|the|and|&|de|la|van|von|der) )*[A-Z][\w.'’-]*)+)"
    rf" (?:because|due|last|this|(?:on|in|at)(?= (?:(?!the [A-Z])[a-z\d]|(?i:{_DATED}|site|field|suite|unit|room|rfp|rfi|asi|meeting)\b))|after|before|when|who|which|as|since|during|by|to|yesterday|today|so|while|from|with"
    r"|is|was|has|includes?|requires?|and (?:the|his|her|their|others|i|a))\b.*$")
# Words that are never part of a name. In a line of capitals only they can show where a name ends.
_CAPITALS = re.compile(r"(?<![\w.'’-])[^\Wa-z_][^a-z\s]*(?: [^a-z\s]+){2,}(?!\S)")
_SMALL_WORDS = re.compile(
    r"(?<=\s)(?:AN?|THE|THIS|THAT|THESE|THOSE|AND|OR|OF|FOR|TO|IN|ON|AT|BY|FROM|WITH|PER|VIA|AS|SO|WE|YOU|HE|SHE|THEY|WHAT|HOW|WHY|WHERE|WHEN|WHO|WHICH|BECAUSE|DUE|SINCE|AFTER|BEFORE|DURING|LAST|IS|ARE|WAS|WERE|BE|BEEN|HAS|HAVE|HAD|SHALL|MUST|CAN|SHOULD"
    r"|NOT?|REQUEST(?:ED|S)?|ASK(?:ED|ING)|WANT(?:ED|S)|WOULD|LIKE|ORDERED|PROPOSE[DS]|SUGGESTED|INITIATED|ORIGINATED|INCLUDES?|REQUIRES?|TWO|THREE|FOUR|FIVE|SIX|SOME|MORE|ADDITIONAL|EXTRA|NEW|ALL)\b|(?<=['’])S\b")

# Words that stand next to an empty field on a form, or in it instead of a name. A name has at least one word that is not among them.
_ON_A_FORM = VOCABULARY | frozenset(
    """
    accounting action affected allowance area at attached background below bond building bulletin category cause class closed code copies copy created decision discipline
    disposition distribution drawing drawings due duration emergency enclosed end entered equipment exhibit fee figure finish firm floor funding grant high hold hours in
    index initials insurance kind labor level line list log low lump major medium meeting method milestone minor mobile needed next no normal notes old on or overhead package
    paid pay permit phase plan plans printed priority private profit progress purpose qty quality rate recommendation remarks reply response rev reviewed room routine
    safety sent source spec start table tax to type types unforeseen urgency urgent version visit weather week weekly wing witness year zip zone
    anonymous blacked checked confidential crossed data default deleted ditto done down drop dummy empty example false first here hidden illegible individual initial last later
    missing nan nk obscured ok one organization out person pick placeholder redacted removed sample sign somebody someone specify specimen string struck telephone test text true
    unavailable unidentified unk unreadable unsigned walkthrough withheld
    """.split())
NOBODY = {
    "i", "me", "we", "you", "he", "she", "they", "it", "this", "that", "who", "nobody", "please", "our", "your", "if", "when", "as", "there", "what", "how", "why", "where", "to", "see", "per", "not",
    "click", "tap", "enter", "insert", "select", "choose", "intentionally", "left"}
# "Name withheld" and "illegible" answer a caption without naming anybody.
_LEFT_OUT = re.compile(r"\W*(?:(?:name|signature) (?:is )?)?(?:redacted|withheld|illegible|not legible|unreadable|unknown|left out|left blank|tb[dac] (?:by|at|per|from|with|after|when))\b.*", re.I)
_NO_NAME = re.compile(
    r"\W*(?:lorem ipsum\b.*|first\W+(?:(?:m\w*|and)\W+)?last|(?:([^\W\d_])\1{2,}\W*)+|na|none \w+|no|no ?one|yes|various|multiple|several|others?|pending|open|verbal\w*|e-?mail|phone(?: call)?|letter|meeting|(?:signature )?on file|signature|unassigned|unnamed|(?:intentionally )?left blank"
    r"|asap|today|weather|law|code|test|null|undefined|ref|(?:\w+ ){0,3}names?(?: .*)?|last\W?(?:name)?\W+first\W?(?:name)?|(?:mon|tues|wednes|thurs|fri|satur|sun)day"
    r"|(?:january|february|march|april|may|june|july|august|september|october|november|december)(?: \d.*)?)\W*", re.I)
_COVERED = re.compile(r"\bx{3,}\b|[*#]{3,}|[\u2580-\u259f\u25a0-\u25ff]{2,}", re.I)  # "Dana XXXXXXX" and "D*** W*****" in a copy for the public
# "Field condition" and "RFI" say why and not who, "Replace roof drains" is the change itself, and "Owner is" begins a sentence.
_NO_PERSON = re.compile(
    r"\b(?:conditions?|errors?|omissions?|delays?|scope|requirements?|compliance|revisions?|changes?|requests?|directives?|instructions?|RFI|RFP|ASI)\b"
    r"|^(?:replace|remove|install|furnish|provide|relocate|add|delete|repair|extend|revise|reroute|demolish|excavate|omit|modify|upgrade|increase|decrease)\b"
    rf"|^(?:new|additional|extra)\b(?!.*(?:{_FIRM.pattern}))"
    r"|(?-i:\b(?:is|are|was|were|has|have|will|shall|must|may|can|should)\b)", re.I)


def as_name(text: str) -> str | None:
    """A person or company, without job titles and notes.

    A name counts for more than the role or the company in front of it, as in "Owner, Dana
    Whitlock" and "Marlow Paving (Dana Whitlock)".
    """
    text = _OTHER.sub("", ticked(text[:300]))
    if names_nobody(_SEPARATOR.split(text, maxsplit=1)[0]) or names_nobody(text) or _NO_NAME.fullmatch(text) or _CHOICE.match(text) and not _PARTIES.fullmatch(clean(text).rstrip(".")):
        return None
    end = _END.search(text)
    text = text[: end.start("dot")] if end else text
    name = _best_name(calm(text))
    return (name.upper() if text.isupper() else name) if _names_somebody(name) else None


def names_nobody(text: str) -> bool:
    """True for "TBD", "name withheld" and a name that is blacked out. A hint such as "print name" still waits for its answer."""
    return says_nothing(text) or bool(_LEFT_OUT.fullmatch(text) or _COVERED.search(text))


def _best_name(text: str) -> str:
    if _PARTIES.fullmatch(clean(text).rstrip(".")):
        return clean(text).rstrip(".")
    two = re.fullmatch(r"([^/]+)/([^/]+)", text)
    if two and (is_person(two[1]) or is_person(two[2]) and (PARTY_ONLY.fullmatch(two[1]) or _FIRM.search(two[1]))):
        text = " / ".join(two.groups())  # "Dana Whitlock/Owner", but "Whitlock/Boone JV" is one name
    (_, name), *others = _pieces(text)
    if PARTY_ONLY.fullmatch(name):
        name = next((other for _, other in others if is_proper(other) and not _UNIT.search(other)), name)
    elif JOB_TITLE.fullmatch(name):
        name = next((other for _, other in others if is_person(other)), name)
    elif _FIRM.search(name) or " " not in name:
        name = next((other for mark, other in others if mark != "," and is_person(other)), name)
    return name


def calm(text: str) -> str:
    """Capitals with the small words in small letters, as in "the OWNER asked for a NEW DOOR"."""
    return _CAPITALS.sub(lambda run: _SMALL_WORDS.sub(lambda m: m[0].lower(), run[0]), text)


def _pieces(text: str) -> list[tuple[str, str]]:
    """The parts of "Dana Whitlock, City Engineer (Harlow)" with the mark in front of each. "Marlow Paving, Inc." is one part."""
    turned = _SURNAME_FIRST.match(text)
    if turned and (JOB_TITLE.fullmatch(turned["first"]) or re.match(_SUFFIX, turned["first"]) or PARTY_ONLY.match(text)):
        turned = None
    whole = _FIRM_WITH_COMMAS.match(text) or turned
    pieces, mark, start = [], "", 0
    for found in [*_SEPARATOR.finditer(text, whole.end() if whole else 0), None]:
        piece = _bare(text[start: found.start() if found else len(text)])
        if piece and not (pieces and names_nobody(piece)):  # "Owner (name withheld)" is still the owner
            pieces.append((mark, piece))
        if found:
            mark, start = found.group().strip(), found.end()
    return pieces or [("", "")]


def _bare(text: str) -> str:
    """Without the article in front of a name and without what is said behind it."""
    text = clean(re.sub(rf"^\W*(?:/?s/\s*)?(?:(?:by|from) (?=(?:the )?{PARTY}\b))?(?:(?:the|our(?! lady\b)|per) )?", "", text, flags=re.I)).rstrip(" /")
    text = _GOES_ON.sub(r"\1", _AFTER_INC.sub(r"\1", _BEHIND.sub("", text)))
    for titled in re.finditer(r"(?<!\S)((?:[a-z][\w'’]* ){1,4})(?=[A-Z])", text):
        if JOB_TITLE.fullmatch(titled[1].strip()) and is_person(text[titled.end():]):
            text = text[titled.end():]  # "project manager Dana Whitlock"
            break
    joined = re.search(r" (of|for|at|in) ", text)
    if joined and not _CHURCH.match(text) and is_person(text[: joined.start()]) and (joined[1] != "of" or _FIRM.search(text, joined.end())):
        text = text[: joined.start()]  # "Dana Whitlock of Marlow Paving"
    text = clean(re.sub(r"(?: (?:and|&|of|the|for|or|on|in|at|P\.?E|PMP|AIA|RA)\.?)+$", "", text))
    return text if re.search(rf"(?:\b{SHORT}|\b{_SUFFIX}|\b\w{{1,2}}\.)$", text) else text.rstrip(".")


def is_proper(text: str) -> bool:
    """True for two or more capitalised words that are no job and no caption, so probably somebody's name."""
    words = text.split()
    return 2 <= len(words) <= 8 and all(w[0].isupper() or w in _JOINING for w in words) and not JOB_TITLE.fullmatch(text) and not is_label(text)


def is_person(text: str) -> bool:
    return is_proper(text) and len(text.split()) <= 5 and not re.search(r"\d", text) and not _FIRM.search(text)


def _names_somebody(text: str) -> bool:
    words = text.split()
    if not 1 <= len(words) <= 8 or len(text) > 120 or not re.search(r"[^\W\d_]{2}|\bA/E\b", text) or "@" in text or find_dates(text):
        return False
    if re.search(r"\d", text) and not _NUMBERED.search(text) and not (re.match(r"\d{1,2}|[A-Z]\d", text) and _FIRM.search(text)):
        return False  # "3M Company" and "Fire District 2" are names, "RFI 12" is not
    if words[0].lower() in NOBODY and words[0] not in ("IT", "ME") and not _CHURCH.match(text) or "X" in (words[0], words[-1]) or says_nothing(text) or _NO_NAME.fullmatch(text):
        return False
    if ROLE.fullmatch(text) or _PARTIES.fullmatch(text):
        return True
    lettered = words[:-1] if len(words) > 1 and re.fullmatch("[A-Z]", words[-1]) else words  # "Exhibit A"
    if all(w.lower().rstrip(".,") in _ON_A_FORM or w in _JOINING for w in lettered) and not (len(words) > 1 and _FIRM.fullmatch(words[-1])):
        return False  # "Work Area", but "Old Line Construction" is a company
    capital = next(w for w in [*words, words[0]] if w not in _JOINING or w is words[-1])[0]  # "van der Berg"
    if is_label(text) or _NO_PERSON.search(text) or not (capital.isupper() or capital.isdigit()):
        return False
    small = [w for w in words if w[0].islower() and w not in _JOINING and not _FIRM.fullmatch(w) and not JOB_TITLE.fullmatch(w)]
    return not small or len(small) == 1 and len(small[0]) <= 4  # "Marlow Construct ion" comes off a scan, "Mill Street parking area" is not somebody's name
