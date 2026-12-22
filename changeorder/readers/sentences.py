"""What a sentence in a change order is about: the work, the reason, the time, the price, or none of these."""

from __future__ import annotations

import re
from functools import lru_cache

from ..parse import find_days, find_money
from ..wording import any_of, fold
from .messages import DOING

_SHORT = "".join(rf"(?<!\b(?i:{word})\.)" for word in ("approx", "incl", "temp", "misc", "max", "min", "no", "st", "co", "inc", "mr", "mrs", "ms", "dr", r"\d in", r"\d ft", r"\d sq"))
_STOPS = re.compile(rf"(?:(?<=[a-z]{{3}}[.!?;])|(?<=[a-z0-9)][.!?;])(?=\s+[A-Z(\"])|(?<=[A-Z]{{3}}[.!?;])(?=\s+[A-Z(\"])){_SHORT}\s+")

# Verbs that are not on the list count as well when they stand where only a verb can stand and do something
# to a thing: "We need to laminate the beam", "Stain the deck dark brown", "We cased both holes". They are
# only good for a guess. In "Often the door is stuck" the first word is no verb, since "is" comes behind it.
_A_THING = r"(?:the|a|an|all|both|each|every|one|two|three|four|five|six|seven|eight|nine|ten|twelve|\d+|new|existing|more|these|those|it out|them)\b(?! (?:price|cost|sum|amount|contract|time|schedule|date|copy|copies|form|change|order|office|board|owner|bill|invoice|minutes|meeting|permit|money|difference|same|best|first|next|last|numbers?)\b|\.)"
_A_VERB = r"(?P<{0}>[a-z][a-z-]{{2,}})(?: (?:in|out|up|off|down))?(?: and [a-z-]{{3,}}(?: (?:in|out|up|off|down))?)?"
_OTHER_WORDS = r"(?: (?!(?:that|which|who|where|so|because|since|as|if|when|until|before|after|and)\b)[\w'’/-]+){1,6}?"
_UNLISTED = [
    re.compile(rf"^\W*{_A_VERB.format('verb')} (?=(?:the|an?|all|both|each|every|new|existing|these|those|it out|(?:\w+ )?more)\b){_A_THING}(?!{_OTHER_WORDS} (?:is|are|was|were|has|had|have|does|did|will|would|can|could|should|must|shall|may|needs?|wants?)\b)"),
    re.compile(rf"\b(?:(?:need|want|propos|plan|hav|ha[sd]|are|is|ask|direct|decid|like|going|request|instruct|requir|agree(?!ment)|order)\w*(?: (?:us|you|them|me|him|her|(?:the|a) (?:change order|\w+)|for a change order))? to|will|shall|must) (?:then |also |just |now )?{_A_VERB.format('verb')} {_A_THING}"),
    re.compile(rf"\b(?:wants?|asks? for|asked for|needs?) {_A_THING}(?: [\w/'-]+){{1,6}}? to (?:be |get )?(?P<verb>[a-z-]{{3,}})\b"),
    re.compile(rf"\b(?:we|they|i)(?: are| am| were|['’]re|['’]m| have| had|['’]ve)? {_A_VERB.format('verb')} {_A_THING}"),
    re.compile(r"\b(?:it|this|change|(?:order|request|variation|co|cor|pco)(?: (?:no\.? ?|# ?)?\w{1,6})?) (?:is|was|would be|will be) (?P<verb>for) (?:an?|one|two|three|four|five|six|seven|eight|nine|ten|twelve|\d+|new|more|extra|additional) (?!(?:total|price|lump|sum|credit|amount|cost|time|change|day|days|week|weeks|calendar|working|net|deduct|copy|meeting)\b)"),
    re.compile(rf"\b(?:covers?|for|includes?|including|means) (?P<verb>[a-z]{{3,}}ing)(?: (?:in|out|up|off|down))?(?: and [a-z-]{{3,}})? {_A_THING}"),
]
_NO_WORK_WORDS = frozenset((
    # what people do with paper, money and each other
    "accept acknowledg adopt advis affect agree allow answer appreciat approv arriv ask attach attend authoriz award bas bill bring buy call caus charg check clos com complet confirm consider contact cost cover dat deal decid declin delay direct instruct "
    "deliver deni describ deserv discuss do email enter exceed execut expect explain fax feel figur fil find finish forward get giv go got ha had handl happen hav hear help hold hop includ indicat initial insert invoic issu keep kept know leav let lik list log look lose lost lov mail mak mark "
    "mean meet mention met miss need not notic notif notifi offer order ow paid pay pick plan pleas post present pric print proceed promis propos put quot rais ran read receiv recommend refer reject remain remind repli reply report request requir return review ring said saw say schedul see seem "
    "seen send sent serv show sign sit sound speak spen spoke stand start stat stay stop submit suppos table take talk tell text thank think thought told track try turn typ understand updat us wait walk want was wer will wish withdr wond work writ "
    "achiev amend analyz assess assign assist assum avoid benefit cancel certif clarif compensat complicat comply constitut coordinat correspond creat defin depend determin disrupt docum earn eliminat ensur establish evaluat examin exercis expedit fund gain guarante honor "
    "honour identif impact impl improv incur inform inspect insur interrupt investigat involv justif locat maintain manag match maximiz minimiz monitor negotiat observ obtain occup oper own permit prevent process procur prov purchas pursu reach record reflect "
    "reimburs releas rely represent reserv resolv respect respond resum reveal risk satisf sav secur seek select settl shar specif spend split start stat stipulat study supervis support suspend terminat threaten transf trigger trust us utiliz valu verif violat vot warn warrant "
    # words that open a sentence and are no verbs
    "about abov across after against also although among and any are around because been before behind below beneath beside between beyond both but despit during each eith ever every except for from here how however if inside into is just near neith nor off onc only onto or our outside over "
    "per perhaps since some such than that their then there thes they this thos though through thus till toward under unless until upon we what when where wheth which whil who why with within without yes yet you your "
    "again all almost along alongsid alread also always amid anoth anywa apart asid barr besid concern consequent dear eith els enough even excluding few first follow half hello henc hereb herewith his her inde instead its last less likewis low mayb meanwhil minus mor moreov "
    "most much neverth never next none noth notwithstand now often okay opposit oth otherwis partl pend plus quit rath regard regardless sam second sever sometim soon sorr still such sure therefor third throughout today tomorrow tonight too toward twic underneath unlik versus very via "
    "well whenev whereas wherev whom whos worth yesterday monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november december").split())

# What stands behind "add" or "extend" when nothing is done on the site: "$500", "the contract time by 4 days", "its bond".
_NOT_THE_SITE = re.compile(
    r"(?: (?:the|this|that|its|our|your|another|an|a|some|extra|additional|about|up|to|by|it|for|in|of|new|revised|original|current|total|net|substantial|final)){0,4} "
    r"(?:<sum>|<days>(?! of (?!time|delay|extension))|(?:(?:contract|subcontract|agreement|project|completion|finish|order) )+(?:price|sum|amount|total|value|time|duration|schedule|period|date|completion)s?\b"
    r"|(?:price|cost|amount|time|schedule|duration|days|completion|change order)s?\b"
    r"|(?:\w+ )?(?:bonds?|insurance|warranty|permits?|drawings?|documents?|cop(?:y|ies))\b(?! (?!(?:and|or|to|for|from|of|in|on|at|by|with|as|that|which|until|so|within|if|when|before|after|no|dated|is|are|shall|will|must|may|through|per)\b)\w))"
    r"|(?: (?:it|this|that))? to (?:the|this|your|our|her|his|their) (?:\w+ )?(?:contract|agreement|order|bill|invoice|total|log|list|file)\b")
_CHANGES = re.compile(r"add|reduc|exten|expand|tak|mov|chang|adjust|modif|revis|remov|delet|short|length|lower|rais|put|cut|replac")
_NOT_DONE = re.compile(  # what stands before it then: "we could not pour", "5 days are added", "the contract sum is reduced", "entered into an agreement to build"
    r"(?:\b(?:(?:could|can) ?not|can['’]t|couldn['’]t|unable to)(?: be)?|(?:<sum>|<days>|\b(?:time|days?|date|sum|price|amount|cost))(?: (?:is|are|was|were|will be|shall be|has been|have been))?"
    r"|(?:\bentered into (?:(?:an?|the|this) (?:\w+ ){0,2})?|^\W*(?:the|our|your|this) (?:\w+ )?)(?:contract|subcontract|agreement)"
    r"(?: (?:dated|no\.?|number|of)(?: (?!(?:is|are|was|were|be|shall|will|has)\b)[\w.,/#-]+){1,8})? (?:to|for(?: the)?)) $")
_BARE_SUM = re.compile(r"\b\d{1,3}(?:,\d{3})+\.\d\d\b|\b\d{3,}\.\d\d\b|\b\d{1,3},\d{3}(?= (?:back|less|extra)\b)")  # "14,310.00" and "2,465 back"

# Print of the form, questions and decisions.
_NEVER = any_of(
    r"^\W*(?:note|nb|hint|sample|instructions?|(?:for )?examples?)\b(?= ?:)", r"\bnot (?:a )?(?:part of|included in|covered by) this (?:change|order|request|proposal|variation|amendment)\b", r"\bnot (?:valid|effective|binding|in force) (?:until|unless)\b", r"\bshall (?:conform|become|comply|apply to)\b", r"\b(?:becomes?|made) (?:a )?part of\b",
    r"\b(?:following|described|above|below) (?:described )?(?:changes?|work|modifications?)\b[^:]{0,60}:?\W*$",  # "You may start the following work:"
    r"\b(?:full|final|complete)(?:,? (?:and|&) (?:full|final|complete))? (?:payment|settlement|compensation|satisfaction)\b|\bcompensation in full\b|\bwaives?\b",
    r"^\W*(?:there (?:is|are|will be) )?no (?:change|other|additional|extra|further|cost|increase|work|days?|time)\b|\b(?:all|no) other (?:terms|provisions?)\b|^\W*nothing else\b",
    r"^\W*(?:not included|excluded|exclusions?)\b|\bdo(?:es)? not include\b",
    r"^\W*(?:declined|rejected|denied|approved|accepted|authorized|voided|withdrawn) (?:by|on)\b|\bmotion (?:was |is )?(?:carried|passed|failed|seconded)\b|^\W*moved by\b",
    r"\b(?:change|request|proposal|claim|order|bid|quote|it|this|work)\b.{0,40}?\b(?:is|are|was|were|has been|have been) (?:hereby |not )?(?:declined|rejected|denied|turned down|withdrawn|approved|accepted|voided)\b",
    r"\b(?:approved it|can go ahead|may proceed|more than (?:i|we) (?:want|wanted|can|planned)|do(?:es)? not (?:agree|accept|approve))\b",
    r"\byou asked (?:where|who|when|how|what|why|if|whether)\b", r"\bplease (?:ring|call|phone|text|e?mail|contr?act)\b", r"\b(?:confidential|intended recipient|unsubscribe)\b", r"\bout of (?:the|your|our|my) (?:\w+ )?(?:log|billing|books)\b",
)
_A_REQUEST = re.compile(r"\bplease (?:sign|return|confirm|initial|advise|let|call|reply|approve|review|see|find|send|update|note|issue)\b")
_NOT_FILLED_IN = re.compile(r"^\W*\[[^\]]*\]\W*$|[$£€][\s_]*$|\bwill be changed by\b(?!.*\d)|\bsubstantial completion\b.*\bis\W*$", re.I)
_DECISION = re.compile(r"(?i)\W*(?:declined|rejected|denied|approved|accepted|voided|withdrawn) (?:by|on)\b")

# "The contract time is extended by 3 days", "Six days are added for the late steel", "This adds a week to the job".
_THE_TIME = any_of(
    r"^\W*(?:and |also |the |this |new |final |substantial |added |additional )*(?:contract |completion |project |construction )?(?:time|duration|period|completion|completion date|finish date)(?! (?:and|&) material| of)\b",
    r"^\W*(?:and |also |the )*schedule(?: ?:| (?:is|will|moves|stays|slips|does|goes))",
    r"^\W*(?:extend|increas|reduc|shorten|add|grant)\w* (?:the |this )?(?:contract |completion |project )?(?:time|duration|schedule|date)\b",
    r"^\W*(?:\w+ ){0,2}<days> (?:\w+ )?(?:are|is|was|were|will|added|granted)\b", r"\bfor the days\b",
    r"\b(?:stretch|push|extend|delay|lengthen|prolong)\w* (?:out |back )?(?:the |this |our )?(?:job|project|schedule|finish|completion|work|opening)\b.{0,12}<days>",
)
_MORE_OR_LESS = re.compile(r"\b(?:add\w*|extra|more|exten\w+|increas\w+|reduc\w+|decreas\w+|shorten\w*|grant\w*|sav\w+|contract|schedule|job|completion|finish\w*)\b")

# "The contract sum will be ...", "The price for this work is ...", "Net credit to the owner".
_THE_PRICE = any_of(
    r"^\W*(?:the |this |our |my |new |revised |original |current |total |net )*(?:(?:contract|subcontract|agreement) (?:sum|price|amount|value|total)|(?:(?:unit )?prices?|cost|amount|sum|total|credit) (?:of|for|to|is|are|will|comes|stays?|remains?|constitutes)\b|effect on)",
    r"^\W*(?:the |this )?sum constitutes\b", r"^\W*[\d,.]+ all in\b",
)
_ONLY_THE_PRICE = re.compile(  # "Add to contract: $14,275.00" is no work
    r"\W*(?:add(?:ed|ition)?|deduct(?:ed|ion)?|credit(?:ed)?|extra|increased?|decreased?)(?: (?:to|from|in|of|for|the|this|our|your|net|original|current|contract|subcontract|agreement|price|sum|amount|cost|owner|change|order))*\W*<sum>\W*")
_OF_THE_PRICE = re.compile(r"\b(?:(?<!unit )(?<!same )price[ds]?|pricing|budget\w*|quotes?|quoted|estimates?|estimated|allowance|credit)\b")
_A_FIELD = re.compile(
    r"^\W*(?:name of (?:the )?)?(?:project|contract|subcontract|job|site|scheme|(?<=name of )works?|(?<=name of the )works?|location|building|facility|premises|owner|contractor|client|customer|vendor|agency|title|from|sent|to|cc|att(?:n|ention)|subject|re|regarding|date|(?:original|base|existing|previous|prior)(?: contract)? (?:scope|work))"
    r"(?: (?:name|title|address|location|description|no|number))? ?:")  # "Project: Repair of the water tower" is a name
# What a contractor always has to do: "repair any damage", "remove all rubbish at the end of each day".
_A_DUTY = re.compile(r"\b(?:repair|replace|correct|remedy|make good)(?: or \w+)? any (?:\w+ )?(?:damages?|defects?|defective)\b|\bat the end of (?:the|each|every) (?:day|shift)\b|\b(?:each|every) (?:day|shift)\b|\bat all times\b")
_CAUSE = re.compile(r"\b(?:because|due to|caused by|as a result|on account of|owing to|since|while|held up|lost|for (?:the )?(?:late|delays?|weather|rain)|wait of|lead time)\b")
_A_WAIT = re.compile(r"\b(?:wait\w*|lead time|back ?order\w*|deliver\w*|ship\w*|out of stock)\b")  # "The oak has a wait of 14 weeks" is a reason
_ASIDE = re.compile(r"\b(?:from|sent|to|subject|date|job|project)\s*:|\bchange order\b|\brequested by\b|\b(?:sub)?contract\b|\bentered into\b|\bdated\b|\b(?:cost|extra|all in)\b")

# Small talk around a change and small print, which counts against a sentence only in running text.
_SMALL_TALK = re.compile(
    r"\b(?:retainage|invoice|all other terms|accepts? (?:this|as|and|the (?:above|change|terms|price|sum|amount|offer|proposal|work|conditions?))|acceptance|shall furnish all labor|same terms|sincerely|price (?:holds|is good)|good for|sit tight|call you|let you know|took photos|till i hear|tell you|this form|"
    r"you (?:get|are getting|received) this|signed|pay app\w*|by and between|is made on|replaced by|satisfactory|workmanlike|referenced? documents?|considered a part|terms and conditions|understood and agreed|"
    r"hereby agree|sign (?:both|it|this|them|here|below|and (?:send|return))|(?:finish|complet|start)\w* .{0,60}(?:last|this) week|paid|never filled in|dear|thank you|in writing|call me|liquidated|holdback|written notice)\b")
_CHAT = re.compile(
    r"\b(?:hope|thanks|talked|spoke|discussed|mentioned|e?mailed|texted|let (?:me|us) know|sent (?:you|it|over)|sorry|see you|good (?:morning|afternoon)|get back to|questions?|if you|looking forward|appreciate\w*|refer to|"
    r"asked for (?:this|it)|(?:proposed|requested|prepared) by|(?:i|we) (?:told|said|promised|asked|called|sent|think|guess|will send|will call))\b|\bi['’]ll\b|^\W*\w+_\w+ ?:")
_OR_WORK = re.compile(r"\b(?:insurance|insured|warranty|valid|signature|payment|void|meeting|phone|attached|enclosed|copy of)\b")  # but "Fill the void under the slab" is work

_ASKED = r"\b(?:use|insert|attach|list|includ(?:e|ing)|continued?|describe|give|additional|reference|specific|detailed|organized)\b"
INSTRUCTION = re.compile(rf"^\s*\([^()]*{_ASKED}[^()]*\)\W*", re.I)  # "(Attach more sheets if needed)"
ITEM = re.compile(r"(?i)^\W*(?:item #?\d+\W*|\d{1,2}[.)]|[a-z][.)]|\d+\.\d+)\s+")
_PRICE_AT_THE_END = re.compile(
    r"(?i),? (?:at|for|(?:he|she|we|they|you) gets?)(?: an? (?:cost|price|total) of)? (?:[$£€]\s?\d[\d,]*(?:\.\d\d)?|\d{1,3}(?:,\d{3})+(?= back))(?: back| (?:per|a|an|each)\b(?: [a-z]+)?)?(?=[.;]?$)")


@lru_cache(maxsize=256)
def _masked(text: str) -> str:
    """The text with <sum> for every sum of money and <days> for every number of days."""
    if len(text) > 3000:
        return text  # no sentence is that long
    for find, word in ((find_money, "<sum>"), (find_days, "<days>")):
        pieces, end = [], 0
        for found in find(text):
            if found.start >= end:
                pieces += text[end:found.start], word
                end = found.end
        text = "".join(pieces) + text[end:]
    return _BARE_SUM.sub("<sum>", text)


def _is_unlisted_work(verb: str) -> bool:
    if verb.endswith("ly") and verb != "apply":  # "Currently the pump ..."
        return False
    stems = {re.sub(ending, r"\1", verb) for ending in (r"()(?:es|e|s)$", r"()(?:ed|ing|es|e|s|y)$", r"(\w)\1(?:ed|ing)$")}
    return not {verb, *(s for s in stems if len(s) > 2)} & _NO_WORK_WORDS


_A_NOUN = re.compile(r"\w+(?:ment|tion|al)\b|(?:paint|grout|patch|fill|backfill|overlay|weld|splice|cut|supply|haul)\w*\s*(?:[,;:(-]|$)")  # "Replacement of ..." and "Grout, 2 bags"


def starts_with_work(text: str) -> bool:
    """True for "Replace the pump ..." and "Stain the deck ..."."""
    text = text.lower().lstrip(" \"'“*-•")
    listed, found = DOING.match(text), _UNLISTED[0].match(text)
    return bool(listed) and not _A_NOUN.match(text) or bool(found) and _is_unlisted_work(found["verb"])


def work_words(text: str) -> list[str]:
    """The words for work done on the site. "Add $500", "extend the contract time" and "could not pour" do not count."""
    return [word for sentence in _STOPS.split(text) for word in _work_in(_masked(re.sub(r"\s+", " ", sentence.lower())))]


def names_known_work(text: str) -> bool:
    """True when a verb on the list speaks of work, and not only one that looks like a verb."""
    return any(_listed_work(_masked(re.sub(r"\s+", " ", sentence.lower()))) for sentence in _STOPS.split(text))


def _listed_work(sentence: str) -> list[str]:
    return [m.group() for m in DOING.finditer(sentence) if not _NOT_DONE.search(sentence[max(m.start() - 120, 0):m.start()]) and not (_CHANGES.match(m.group()) and _NOT_THE_SITE.match(sentence, m.end()))]


def _work_in(sentence: str) -> list[str]:
    return _listed_work(sentence) or [m["verb"] for pattern in _UNLISTED for m in pattern.finditer(sentence) if m["verb"] == "for" or _is_unlisted_work(m["verb"])]


def about(sentence: str) -> str:
    """Say what a sentence is about: "work", "why", "time", "price", "aside" or "nothing".

    An aside only belongs to the change when it stands under a caption that asks for it.
    """
    sentence = ITEM.sub("", sentence)
    words = _masked(fold(sentence).text)
    work = work_words(sentence)
    if sentence.rstrip("\"'”) ").endswith("?") or _NEVER.search(words) or _NOT_FILLED_IN.search(sentence) or not work and _A_REQUEST.search(words):
        return "nothing"
    if _A_FIELD.match(words) or _A_DUTY.search(sentence.lower()):
        return "aside"
    if _THE_TIME.search(words) or "<days>" in words and not work and _MORE_OR_LESS.search(words):
        return "time"
    if _THE_PRICE.search(words) or _ONLY_THE_PRICE.fullmatch(words) or "<sum>" in words and (not work or len(words.split()) < 15 and not starts_with_work(sentence)) or not work and _OF_THE_PRICE.search(words) and not _CAUSE.search(words):
        return "price"
    if work:
        return "work"
    return "aside" if _ASIDE.search(words) or "<days>" in words and not _A_WAIT.search(words) or len(words.split()) < 4 else "why"


def the_price_starts(text: str) -> bool:
    """True for "The contract sum will be ...", also behind an item number."""
    return bool(_THE_PRICE.search(fold(ITEM.sub("", text)).text))


_WHAT_FOR = re.compile(r"(?i)(?=.*\b(?:change order|change request|variation|amendment)\b).*[$£€]\s?\d[\d,.]*,? (?:for|to) ((?-i:[a-z]).{12,})$")


@lru_cache(maxsize=64)
def _split(text: str) -> tuple[tuple[str, str], ...]:
    """The sentences of a text with what each is about.

    "Change order 4: we will move the pump" starts behind the colon, and "Approve change order 4 for $900.00 for moving the pump" behind the sum.
    """
    text = re.sub(r"(?<=\w)\s+(?=[.;!?]\s)", "", text)  # a scan has "is cornplete . The next"
    said = [s for s in _STOPS.split(re.sub(r"(?i)(?<=;) and(?= whereas\b)", "", text)) if s.strip()]
    for i, sentence in enumerate(said):
        lead, colon, rest = sentence.partition(": ")
        what = _WHAT_FOR.match(sentence)
        if what:
            said[i] = what[1]
        elif colon and len(lead.split()) < 13 and not _A_FIELD.match(fold(lead + ":").text) and not _NEVER.search(fold(lead + ":").text) and work_words(rest) and not work_words(lead):
            said[i] = rest
    return tuple((s, about(s)) for s in said)


def is_small_talk(sentence: str) -> bool:
    words = fold(ITEM.sub("", sentence)).text
    if _SMALL_TALK.search(words):
        return True
    return bool(_OR_WORK.search(words)) and not starts_with_work(sentence) or bool(_CHAT.search(words)) and not work_words(sentence)


def the_work(text: str) -> str:
    """The sentences of a paragraph that say what changes and why."""
    if _DECISION.match(text):
        return ""
    return _tidy([s for s, topic in _split(text) if topic in ("work", "why") and not is_small_talk(s)])


def the_delay(text: str) -> str:
    """The same for a change that is only about time, where the sentences about time say what changes."""
    said = _split(text)
    if not any(topic == "time" for _, topic in said) or not any(topic == "why" or topic == "time" and _CAUSE.search(s.lower()) for s, topic in said):
        return ""
    return _tidy([s for s, topic in said if topic in ("time", "why") and not is_small_talk(s)])


_ONLY_A_SUM = re.compile(r"\W*(?:(?:add|deduct|credit|increase|decrease|extra|total|of|by|a|an|the|and|<sum>|<days>)\W*)*")


def the_answer(text: str) -> str:
    """What stands under a caption, without the sentences about the price, the time and the decision."""
    said = [(s, topic) for s, topic in _split(INSTRUCTION.sub("", text)) if topic != "nothing"]
    delay = bool(said) and said[0][1] == "time"  # "Six days are added for the late steel" is the change itself
    kept = [s for s, topic in said if topic not in ("time", "price") or topic == "time" and delay]
    return _tidy(kept or [s for s, _ in said if not _ONLY_A_SUM.fullmatch(_masked(fold(s).text))])


def _tidy(said: list[str]) -> str:
    """Put the sentences together, without item numbers, prices and the marks around them."""
    text = re.sub(r"\s+", " ", " ".join(_PRICE_AT_THE_END.sub("", s.strip()) for s in said))
    text = INSTRUCTION.sub("", ITEM.sub("", re.sub(r"(?i)^\W*whereas,? ", "", text)))
    return re.sub(r"^[\s:;,]+|[\s;:,'’|]+$", "", text)
