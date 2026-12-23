"""What a sentence says about the approval of a change order.

"The Council approved Change Order 3" says it, "please approve this change" asks for
it, and "not valid until approved" is only a term of the form. A status word alone
proves little: "the oak sample was rejected" is about something else, and "void fill"
is concrete. So the patterns look at what the word is said of, and said_in() looks at
what it hangs on.
"""

from __future__ import annotations

import re

from ..parse import find_dates
from ..wording import any_of, fold

NAMED = (
    r"(?:change orders?|change requests?|requests?|cors?|cos?|pcos?|vos?|vrs?|modifications?|amendments?|variations?|proposals?|notices?|(?<!insurance )(?<!warranty )claims?|changes?)"
    r"(?: no)?(?: \W?\d[\w-]*)?")
_ORDER = rf"(?:{NAMED}|it|this|that)"
_IS = r"(?:is|are|was|were|be|been|has been|have been|got|gets)(?: (?:now|hereby))?"
BODY = r"(?:board|council|commission|committee|court|trustees|directors|supervisors|commissioners|selectmen|aldermen|members|authority|owner|client|customer|district|city|county|town|village|agency)"
_THEY = rf"(?:{BODY}|parties|mayor|manager|president|superintendent|homeowner|they|he|she)"
_WHO = rf"(?:{_THEY}|we|i)"
_PANEL = r"(?:board|council|commission|committee|trustees|supervisors|commissioners|selectmen|aldermen)"  # they vote on changes, and not on the color of the tile

MENTIONED = re.compile(r"\b(?:change order|change request|request|modification|variation|co|cor|pco|vo)(?: no)?\W{0,2}(?:0*)(\d{1,4}[a-z]?(?:r\d)?)\b")
_IN_ITS_PLACE = re.compile(  # "Superseded by CO 4", "Void, use CO 4 instead"
    r"\b(?:replaced|superseded) (?:by|with)\b|\breplaces (?:it|this)\b|\breissued as\b|\b(?:it|this|this one|this (?:change order|request|form)) (?:is|was) (?:void|cancell?ed|withdrawn|superseded)\b"
    r"|^\W*(?:void(?:ed)?|cancell?ed|withdrawn|superseded|duplicate)\b(?!\W+(?:change|co|cor|pco|vo|request)\b)")


def about_another(text: str, own: str) -> bool:
    """True when the text only speaks of change orders with a different number."""
    words = fold(text).text
    mentioned = set() if _IN_ITS_PLACE.search(words) else set(MENTIONED.findall(words))
    return bool(own and mentioned) and own not in mentioned


# What decides -----------------------------------------------------------------------

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
_DAY = re.compile(rf"\b{_MONTH} \d{{1,2}}\b|\b\d{{1,2}}/\d{{1,2}}\b")
_IN_TURN = re.compile(r"\b(?:resubmitted|then|later|finally)\b")
_NEXT = r"(?:(?<=, )|(?<=; )|(?<=\band )|(?<=\bbut )|(?<=\bthen ))(?:then |later |finally |now |was |is )*"  # "Rejected May 9, approved May 16"
_ON_A_DAY = rf"\b(?= (?:on )?(?:\d{{1,2}}/\d|{_MONTH} \d))"
_NO_TO = r"\b(?:can ?not|can['’]?t|unable to|(?:will|do|does|did|would) not|(?:won|don|doesn|didn)['’]?t|declined? to|declines to|refuse[sd]? to|not (?:able|going|willing|prepared) to)"
_GONE = r"(?:void(?:ed)?|withdrawn|cancell?ed|superseded|rescinded)"
_TAKEN_BACK = r"(?:withdr[ae]w\w*|cancel\w*|void\w*)"
_REFUSED = r"(?:rejected|refused|denied|declined|disapproved|turned down|voted down)"
_SIGNED = r"(?:approved|accepted|ratified|authorized|signed|executed)"
_DECIDER = r"(?:approval|answer|signature|decision|word|vote|go ahead|you|your|him|her|them|both|board|owner|council|commission|city|county|town|district|client|architect|engineer|administrator)"
_THEN = rf"(?=\W*(?:$|\d|(?:as|at|because|by|due|for|in|on|per|see|since|this|today|with|and)\b|{_MONTH} \d)|\W{{2}}|[,;:(])"  # "Rejected May 9" but not "Rejected items"
_WORDS = r"(?: \$?\w+(?:[.,/&'’-]\w+)*){0,10}?"  # "Your request | for $4,250.00 | is approved"
_IT = rf"(?:(?:it|this)\b(?=\W*(?:$|\d|[,;:]|(?:on|at|by|last|yesterday|today|and|but|so|for|in|as|because|since|due|from|with|until|unless|if|when)\b))|(?:(?:the|this|your|our|said) )?(?:\w+ )?{NAMED}\b)"  # "signed it" but not "signed this agreement"
_ABOUT_IT = (  # what may stand between "until" and "approved" in "until this change order has been approved by the owner"
    r"(?:(?:an?|the|this|that|it|its|our|your|his|her|their|we|you|they|he|she|is|are|was|has|have|been|be|by|of|to|from|both|all|parties|party|fully|duly|properly|formally|written|verbal|prior|final|formal|receiv\w+|receipt|obtain\w*"
    r"|chang\w+|orders?|co|cor|pco|requests?|proposal|amendment|modification|no(?= \W?\d)|\W?\d[\w-]*|owner|client|customer|homeowner|board|council|commission|committee|city|county|town|district|village|authority|architect|engineer|agency"
    r"|administrator|manager|director|superintendent)(?:['’]s?)? ){0,8}")
_VOTES = r"\W+(?:\w+ )?(?:\d{1,2} ?(?:[-\u2013/]|to) ?\d{1,2}\b|unanimous)"
_BESIDES = re.compile(  # they are sent in for approval as well
    r"\b(?:drawings?|submittals?|samples?|colou?rs?|permits?|shop|mock ?ups?|products?|minutes|invoices?|payments?|layouts?|substitut\w+|materials?|inspect\w+|plans)\b")
_ON_IT = rf"(?! (?:on|about) (?:the|an?|which|what) (?!(?:\w+ )?(?:{NAMED}|price|cost|matter)\b))"  # "will decide" but not "will decide on the color"

_DECISION = [  # status, score, whether it is said, asked for or only a term of the form, and the words
    ("void", 3.4, "said", any_of(
        rf"\b{_TAKEN_BACK} (?:the |our |this |your )?{NAMED}\b",
        rf"\b(?:please|(?:we|you|they|i|contractor|owner) (?:are|is|have|has|had|must)?) ?{_TAKEN_BACK} {_IT}",
        rf"\b(?:{NAMED}(?: \w+){{0,3}}?|it|this|that|this copy|this form|this one) {_IS} (?:null and )?{_GONE}\b",
        rf"^(?:this |the |our )?{NAMED}\W{{1,3}}{_GONE}\b(?=\W*(?:$|\d|(?:by|on|per|at|because|and|before)\b|{_MONTH} \d))",
        r"\btreat (?:it|this) as (?:void|cancell?ed|withdrawn)\b|^(?:voided|withdrawn|cancell?ed|rescinded)\b(?= (?:before|prior|in|under|for|from|with|without|until)\b)",
        r"^(?:void\W*)+$|\bduplicate\b.{0,40}\W void\W*$",
        rf"^{_GONE}\b(?!: (?:the|an?|all|both) (?!owner|client|contractor|city|county|town|district|board|council|work|change|project))"  # not "Cancelled: the second gate"
        rf"(?=\W*(?:$|\d|(?:by|per|on|at|as of|and|see|if|unless|after|since|because|due|this|replaced|reissued|do not|not|never|copy|in favou?r)\b|{_MONTH} \d)|\W{{2}}|[,;:(])",
        rf"{_NEXT}{_GONE}{_ON_A_DAY}",
        r"\b(?:replaced|superseded) (?:by|with) (?:\w+ ){0,2}?(?:change order|change request|c ?\W?[o0]|pco|cor|modification|amendment|variation|revision)\b",
        rf"\b{NAMED} (?:now )?replaces (?:it|this)\b",
        rf"\bdisregard (?:(?:this|the|our|your) )?{NAMED}\b",
        rf"\b{NAMED} (?:was|were|has been|is) (?:issued|sent|made) in error\b",
        rf"\bno longer (?:needs?|wants?) (?:the |this |your )?{NAMED}\b|\b{NAMED} is no longer (?:needed|wanted|required|valid)\b")),
    ("pending", 3.3, "said", any_of(
        rf"\b(?:draft|preliminary|unsigned|proposed|only)\b\W+(?:\w+ ){{0,3}}?not (?:yet )?{_SIGNED}\b|\bnot (?:yet )?{_SIGNED}\W+(?:draft|preliminary)\b",
        r"\bneither approved nor\b")),
    ("rejected", 3.3, "said", any_of(
        rf"\b(?:rejecting|denying|declining|refusing|{_REFUSED}) (?:the |our |this |your )?{_ORDER}\b",
        rf"\b{NAMED}{_WORDS} {_IS} {_REFUSED}\b|\b(?:it|this|that|we) {_IS} {_REFUSED}\b|\b{_ORDER}\W+{_REFUSED}$",
        rf"^(?:{_REFUSED}|not (?:approved|accepted))\b{_THEN}|\bnot (?:approved|accepted)\W*$|\brequest denied\b",
        rf"{_NEXT}{_REFUSED}{_ON_A_DAY}",
        rf"\b{_WHO} (?:hereby |must |have to |has to )?(?:reject|refused?|declined?|deny|denie|denied)s? {_IT}|\bwe (?:must|have to) declined?\b",
        rf"\b{BODY} (?:has |have |had )?(?:{_REFUSED}|disapproved)\b(?=\W*(?:$|\d|(?:it|this|on|at|by)\b|the (?:change|request)\b)|[,;])",
        rf"\bturned (?:us|(?:the |our |your |this )?(?:\w+ )?{NAMED}) down\b|\b{_THEY} (?:has |have )?turned it down\b",
        rf"\bit['’]?s a no\b|\bsay no to {_IT}|\banswer (?:from (?:the )?\w+ )?is no\b|\b{_WHO} (?:has |have )?sa(?:id|ys?) no\b(?! \d)",
        r"\bapproval (?:(?:is|was|has been) )?(?:not (?:granted|given)|denied|refused|withheld|rejected|declined)\b",
        rf"(?<!has )(?<!have )\bnot (?:be )?(?:approving|approved)\b(?! (?:until|unless|yet))|\bnot (?:be )?(?:signing|accepting) {_IT}",
        rf"\b{_ORDER}(?: \w+){{0,4}}? (?:is|was|are|were) not (?:accepted|authorized|ratified)\b(?! (?:until|unless|yet))",
        rf"{_NO_TO} (?:\w+ ){{0,2}}?(?:approve|accept|authorize|sign|ratify|agree to|agree with) (?:(?:the|this|our|your|that|said) )?(?:\w+ )?{_ORDER}\b",
        r"\brefuse[sd]? to (?:approve|accept|authorize|sign|ratify)\W*$",
        rf"\b(?:decided|chose|chosen|elected|opted) (?:not to (?:go ahead|go forward|move ahead|move forward|proceed|continue) with|against) (?:the |this |your )?(?:\w+ )?{NAMED}\b",
        rf"\bnot (?:be )?(?:going|moving|proceeding) (?:ahead |forward )?with (?:the |this |your )?(?:\w+ )?{NAMED}\b",
        r"\bvoted (?:[\w-]+ ){0,5}(?:against|down)\b|\bvoted (?:[\w-]+ ){0,4}(?:to (?:reject|deny|decline|refuse|turn down)|not to (?:approve|accept|authorize))\b",
        rf"\bmotion (?:[\w'’-]+ ){{0,12}}?(?:failed|defeated|lost)\b|^(?:motion |vote |it )?(?:failed|defeated|lost){_VOTES}")),
    ("pending", 3.3, "said", any_of(
        rf"\b(?:put off|tabled?|postponed?|defer(?:red)?) (?:(?:the|its|their|your|this) )?(?:decision|vote|action|{NAMED}|it|this)\b|\b{BODY} (?:has )?(?:put|held|pushed) (?:it|this) (?:off|over|back)\b",
        rf"\b{NAMED}{_WORDS} {_IS} (?:tabled|postponed|deferred|put off|held over|on hold)\b",
        rf"^(?:tabled|deferred|postponed|held over)\b(?=\W*(?:$|\d|(?:to|until|by|on|at|for)\b|{_MONTH} \d))|^continued (?:to|until) (?:the )?(?:\w+ ){{0,4}}(?:meeting|agenda)\b",
        r"\bno (?:decision|answer|vote|action)(?: (?:has|was|is))?(?: yet)?(?: been)?(?: yet)? (?:made|taken|given|received)\b" + _ON_IT + r"|^no (?:decision|answer|vote) yet\b",
        rf"\b{BODY} (?:made|took) no (?:decision|vote|action)\b{_ON_IT}",
        r"\bonly (?:the |one )?(?:contractor|subcontractor|party|side) (?:has |have )?signed\b|\bsigned (?:only )?by (?:the |our )?contractor(?: only\b|,? (?:but )?not (?:yet )?by\b)")),
    ("approved", 3.1, "said", any_of(
        rf"^(?:motion |vote |it )?(?:carried|passed|adopted){_VOTES}|^all (?:(?:were|voted) )?(?:in favou?r|ayes?)\W*$",
        rf"\b(?:resolution|ordinance|motion)\b[^.;]{{0,80}}?\b{_IS} (?:\w+ly )?(?:adopted|passed|carried|approved)\b")),
    ("approved", 3.0, "said", any_of(
        rf"\b{NAMED}{_WORDS} {_IS} (?:approved|executed|accepted|signed)\b|\b(?:it|this|that) {_IS} (?:approved|executed|accepted|signed)\b|\byou are approved\b|\bconsider (?:it|this) approved\b",
        rf"^(?:this |the |our )?{NAMED}\W{{1,3}}(?:approved|accepted|executed)\b(?=\W*(?:$|\d|(?:as|at|by|on|per)\b|{_MONTH} \d)|[,;])",
        rf"\b{_THEY} (?:(?:has|have|had) )?(?:now |\w+ly )?{_SIGNED} {_IT}",
        rf"\b(?:approved|accepted|ratified|authorized) (?:it|this|(?:the|this|your) (?:\w+ )?{NAMED})\b",
        rf"\b{BODY} (?:has )?signed\b(?=\W*(?:on )?(?:\d|{_MONTH} \d))|\b{BODY} (?:has )?(?:\w+ly )?approved (?:it )?(?:by|over|on) (?:the )?(?:tele|e ?)?(?:phone|mail|text)\b",
        rf"\b{BODY} (?:has )?authorized (?:the |its )?(?:\w+ ){{1,3}}?to (?:sign|execute) {_IT}",
        rf"\b(?:{_SIGNED}|adopted) by (?:the |our )?(?:[\w'’]+ ){{0,4}}?{BODY}\b.{{0,40}}\d|\b(?:signed|executed) by (?:the |our )?contractor\b.{{0,40}}\band (?:by )?(?:the |our )?(?:\w+ )?{BODY}\b",
        r"\b(?:both|all)(?: (?:the )?(?:parties|sides))? have (?:now |already )?signed\b|\b(?:signed|executed) by (?:all|both|everybody|everyone)\b|\bfully (?:executed|signed)\b|\bsigned copy is\b",
        r"\ball (?:the |required )?signatures (?:are in|(?:were|are|have been) (?:received|obtained|collected))\b",
        r"\bapproval (?:(?:is|was|has been|hereby) )?(?:granted|given|received|obtained)\b|\breceived (?:\w+ )?approval\b|\byou have (?:our|my|the \w+) approval\b|\b(?:i am|we are) (?:happy|glad|pleased) to approve\b",
        rf"\bsigned off on (?:the |your )?{_ORDER}\b|\bverbal (?:ok|okay|go ahead) (?:from|by)\b|\bso (?:voted|ordered)\b|\byou may proceed\b",
        rf"{_NEXT}approved{_ON_A_DAY}|\bapproved at \W?\d",
        r"^approved ?[-,/] ?(?:[a-z'’.-]+,? ){1,3}(?:/ ?)?\d",
        rf"\b(?:ok|okay|yes),? approved\b|^[\w.'’-]+(?: [\w.'’-]+){{0,6}}, approved\W*$|^approved, (?!(?:owner|contractor|architect|engineer|manager|president|{BODY})\b)[\w.'’-]+\W*$",
        r"\bmotion (?:[\w'’-]+ ){0,12}?(?:carried|passed|approved|adopted)\b|\bvoted (?:[\w-]+ ){0,5}(?:to|in favou?r of|for) (?:approve|accept|authorize|approval)\b",
        r"\bgo ahead\b.{0,120}\bapproved\b|\bapproved\b.{0,120}\bgo ahead\b",
        r"^(?:[a-z]+ed (?:and |& )?|(?:hereby|conditionally|verbally|orally|unanimously|formally) )?approved(?: (?:verbally|orally|unanimously|electronically))?\b"
        r"(?=\W*(?:$|\d|(?:as|with|on|at|in|per|and|subject|today|this|by|via|for|under|please|thank|go|you|see|not to exceed)\b|(?!no )[a-z]{2,9} \d))")),
    ("approved", 2.6, "said", any_of(
        rf"(?:^|\W |\band )(?:we|i) (?:hereby |do )?approve (?:it|this|that|the|your|{NAMED})\b", rf"(?:\b{BODY}|\band) (?:hereby )?approves (?:it|this|the|your|{NAMED})\b")),
    ("pending", 2.6, "said", any_of(
        r"^draft\b|\bdraft\b(?! (?:seal|stop|tube|hood|fan|damper|curtain)).{0,20}$|\bnot yet issued\b|\b(?:is|are|still|remains?|returned) unsigned\b|\bnothing to sign yet\b",
        rf"\b{_ORDER}(?: \w+){{0,3}}? (?:is|are|will be|goes|go|comes) (?:on the (?:\w+ )?agenda\b|(?:to|before) the (?:\w+ ){{0,2}}?{BODY}\b)|^on the (?:\w+ ){{1,4}}agenda\b",
        rf"\b(?:please|kindly) (?:approve|review|issue|advise|confirm|let (?:us|me) (?:know|have))\b|\byes or (?:a )?no\b|\bfor your (?:approval|decision|review)\b|\bapprove {_IT}",
        r"\b(?:grateful for|look\w* forward to(?: \w+)?|until (?:we|i) (?:have|get|receive\w*)|await\w*) your (?:\w+ )?(?:instructions?|approval|agreement|decision|reply|response|answer)\b",
        r"\b(?:needs?|wait\w*|await\w*|pending) (?:[\w'’]+ ){0,3}(?:approval|(?:counter)?signatures?|decision|(?:counter)?signed|decide|ok|okay)\b",
        rf"\bnot (?:been )?{_SIGNED} yet\b|\bnothing (?:is|has been) (?:approved|signed|decided)\b|^(?:going|goes|headed) (?:back )?(?:to|before) the (?:\w+ ){{0,2}}?{_PANEL}\b",
        rf"\brecommend\w*\b.{{0,40}}\bapprov\w+|\bwaiting (?:for|on) (?:[\w'’]+ ){{0,3}}?{_DECIDER}\b",
        r"\bneeds? (?:an? )?(?:answer|pricing)\b|\bown?er has to ok\b|\breply\W+(?:with )?\W*(?:approved|ok|yes)\b|\bsend (?:it|this|that) to \w+(?: \w+)? to sign\b",
        rf"\b(?:has|have)(?: not| yet to|n['’]t) (?:yet )?(?:\w+ )?(?:sign|approv|accept|execut|decid)\w*\b(?! (?:the |any |all |our |these )?(?:\w+ ){{0,2}}?{_BESIDES.pattern})|\bnobody has (?:yet )?(?:signed|approved)\b",
        rf"\b{BODY} (?:will|is to|is going to|plans to) (?:\w+ )?(?:(?:vote|decide|rule|act)\b{_ON_IT}|(?:consider|discuss|hear) {_IT}|take (?:it|this) up\b)",
        rf"\b(?:still|is|are|am) (?:still |now |currently )?(?:reviewing|considering|looking at) {_IT}|\b(?:it|this|{NAMED}) (?:is|are) (?:still |now |currently )?(?:under review|in review|under consideration|being reviewed)\b",
        r"^(?:held|holding|scheduled|set) (?:for|until) (?:\w+ ){1,5}(?:meeting|agenda|vote|decision|approval|signature)\b|\b(?:decision|answer|vote|approval) (?:is )?(?:expected|anticipated|scheduled|due)\b|\bexpect(?:s|ed|ing)? (?:\w+ )?approval\b")),
    ("pending", 2.6, "asked", any_of(
        r"\b(?:please|kindly|(?:can|could|would|will) you(?: please)?) (?:sign(?! for\b)|countersign|return|ok|okay|approve|authorize)\b|\bsign below\b|\bfor your signature\b|\bif you agree\b",
        rf"\b(?:{BODY} (?:is )?|needs? (?:\w+ ){{0,2}}?|has |have )to (?:\w+ )?(?:sign|countersign|approve)\b(?= {_IT}|\W*(?:$|[,;]|(?:first|next|on|by|before)\b))",
        r"\blet (?:me|us) know if (?:this|it|that) is (?:ok|okay|acceptable|approved)\b",
        rf"\b(?:for|requests?|requested|requesting|seeking|(?<!not )requires?) {_ABOUT_IT}(?:approval|signatures?|decision)\b",
        r"\b(?:approval|signatures?|decision)\W+(?:(?:is|are|still|now) )*(?:pending|requested|required|needed|outstanding|missing|in (?:progress|process))\b",
        r"^un(?:approved|signed)\b(?=\W*(?:$|\d|(?:copy|copies|draft|version|form|change|request|as|at|by|on|for|until|and|but)\b))|\bis not an? (?:approved|executed|signed)\b",
        rf"^(?:(?:{_ORDER}) )?(?:(?:has|is|are) )?(?:yet )?(?:to|will) be (?:approved|signed|ratified)\b|\b{_ORDER} (?:(?:has|is) (?:yet )?to|will) be (?:approved|signed|ratified)\b",
        rf"\b(?:take|bring|present|submit|send|forward)\w* (?:it|this|{NAMED}) to (?:the |our )?(?:\w+ )?{_PANEL}\b|\b(?:with|to) (?:the |our )?{BODY} for (?:review|approval|signature|(?:a )?(?:vote|decision))\b",
        rf"\bbefore (?:it|{_WHO}|the {BODY}) (?:can |could |will )?(?:approve|sign|decide|vote)s?\b|\bso (?:that )?{_WHO} can (?:approve|sign|decide|vote)\b",
        rf"\b(?:hope|expect|plan|intend)s? to (?:approve|sign|decide|vote)\b|\bget back to you\b|\bplease (?:revised? and )?resubmit\b|\b{NAMED} (?:is|are) (?:still )?with (?:the |our )?(?:{BODY}|engineer|architect|attorney|lawyer)\b",
        rf"^sent to (?:the )?{BODY}\b|\bno (?:reply|response|answer)(?: yet)?\W*$")),
    ("pending", 2.0, "term", any_of(
        r"\b(?:until|without) (?:[\w'’]+ ){0,3}(?:approval|signature|decision|signed|decide)\b|\bhas no effect until\b|\btakes effect (?:only )?(?:when|once)\b",
        rf"\b(?:until|unless|without|if|when|once|after|upon|before|subject to|contingent (?:up)?on|conditional (?:up)?on) {_ABOUT_IT}(?:not )?"
        r"(?:approved?|signatures?|signed|decision|executed|ratified|approval(?! (?:date|deadline|process|procedures?|letter|limits?|levels?|period)\b))\b",
        rf"\b{_ORDER}(?: \w+){{0,4}}? (?:must|shall|should|may|can|needs? to|has to|have to) be (?:approved|signed|ratified|executed|authorized)\b",
        rf"\b(?:{BODY}|parties) (?:must|shall|has to|needs to) (?:approve|sign|authorize)\b")),
]


# What a decision hangs on -------------------------------------------------------------

EITHER = re.compile(r"(?<!not )\b(?:approved?|accept(?:ed)?)\b\W{0,3}(?:or )?\W{0,2}\b(?:not approved|not accepted|reject(?:ed)?|den(?:y|ied)|declined?|disapproved?)\b")  # both are printed, for somebody to choose
KIND = re.compile(r"\bapproved (?:equal|changes|drawings|plans|submittals?|alternates?|vendors?|materials?|products?|list|work|funds?|budget|as to (?:form|legal\w*|content|availability|funds?|funding))\b")
_OTHERS = any_of(
    r"\b(?:change orders|changes|cors|orders) (?:no )?\w+ (?:through|thru|to|and|&|,)", r"\b(?:other|earlier|previous|prior|past) (?:change orders|changes|orders|cors|requests)\b",
    KIND.pattern, r"\bpreviously approved\b", r"\breplaces?\b", r"\bas (?:it was )?signed\b", r"\bapproval (?:of|to) (?:the )?(?:drawings|submittal)\b",
    r"\b(?:drawings?|plans|submittals?|permits?|samples?|schedule|budget|minutes|invoice)\b.{0,25}\b(?:approved|accepted)\b",
    r"\bsatisfactory\b")  # "The above prices are satisfactory and are hereby accepted" is printed for somebody to sign
BLANK_BEHIND = r"\b(?:approved|accepted|authorized)(?: (?:by|for)\b[^:_\d]*)?\W*[:_]"
TO_SIGN = re.compile(  # "Approved by the Owner:" asks for a signature, and so does "Approved, District Engineer"
    rf"{BLANK_BEHIND}|\b(?:approved|accepted|authorized) (?:(?:by|for|on)\b[^\d]*|(?:at|via|per|with|in)\W*)$"
    r"|^(?:approved|accepted),? (?:[\w'’]+ ){0,4}(?:owner|architect|engineer|manager|director|contractor|officer|administrator|superintendent)$")
ONE_MISSING = re.compile(  # "Approved by the architect, awaiting the owner's approval", "but the owner has not signed yet"
    r"\b(?:await\w*|waiting (?:for|on)|pending|subject to|needs?|requires?|still (?:has|have) to)\b[^.;]{0,40}\b(?:approval|(?:counter)?signatures?|(?:counter)?sign(?:ed)?|decision|ratif\w+)\b"
    rf"|\b(?:has|have|is|are)(?: not|n['’]t)(?: yet)? (?:\w+ )?{_SIGNED}\b|\bnot yet {_SIGNED}\b|\b(?:has|have) yet to\b")
_SENT_ALONG = re.compile(  # "and it now goes to the full council"
    rf"\bplease (?:counter)?sign\b|\bfor (?:your|his|her|their) (?:approval|(?:counter)?signature)\b|\b(?:goes|moves|going|sent|forwarded|referred) (?:on )?to the (?:\w+ ){{0,2}}?{_PANEL}\b")
_WAITS = re.compile(
    r"\b(?:until|till|unless|if|whether|should|provided|without|before|by signing|subject to|pending|in which case|in that case)\b"
    r"|\b(?:hop(?:e|es|ing)|expect(?:s|ing)?|assum(?:e|es|ing)|would like|wants?|wish(?:es)?|unclear|not sure|(?:do not|don['’]?t) know)\b"
    r"|\b(?:once|when|whenever|after|as soon as|upon)\b(?!.*\b(?:was|were|had|has (?:determined|decided)|(?<!has )(?<!have )approved (?:it|this))\b)")
_COULD = re.compile(r"\b(?:may(?! \d)|might|can|could|how to|(?:right|free|able|entitled|allowed) to)\b|^to\b")  # "The owner may cancel this change order", "To cancel this change order, call us"
_ONLY_IF = re.compile(  # "We approve this change if the price comes down", but not "if you have any questions"
    r"[^,;:]{0,60}\b(?:if|once|as soon as|unless)\b(?! (?:otherwise|noted|you have|there (?:is|are)|any|anything|needed|necessary|possible|required|applicable)\b)")
_LAPSES = re.compile(r"^\W*(?:if|unless|should|after \d|in \d|within)\b|^[^.;]{0,40}\b(?:until|unless|without|yet)\b")
_NOT = re.compile(r"\b(?:not|never)\b|n['’]t\b")
_NOT_SO = re.compile(r"(?:\b(?:not|never|nor)|n['’]t)(?: (?:be|been|yet|\w+ly)){0,2} $")  # "has not been cancelled"
_DONE_AWAY = re.compile(rf"\b(?:{_GONE}|{_REFUSED}|rejecting|{_TAKEN_BACK})\b")
_A_FIELD = re.compile(r"[a-z]+(?: down)?(?: by)? ?:(?:\W|\b(?:by|dated?|name|title|reason|signature|signed|print(?:ed)?|initials?)\b)*")  # "Rejected by: ________   Date: ________"
_NOT_ONE = re.compile(r"\b(?:no|none|nobody|neither)\b(?!\W{0,3}(?:[a-z]{1,4}\W?)?\d)(?: [\w'’]+){0,3} $")  # "No later | claim will be accepted", but not "change order no 3"
TO_COME = re.compile(r"\bbe (?:\w+ )?(?:approved|accepted|executed|signed|ratified|authorized|adopted)\b")  # "will be approved in June", "must be approved in writing"
_ANY_ONE = re.compile(r"\b(?:an?|any|each|every) $")
_OF_ALL = re.compile(rf"^(?:{_GONE}|rejected|refused|denied|declined)\b|\b(?:is|are)\b")
_MANY = r"(?:change orders|change requests|orders|requests|changes|modifications|amendments)\b(?! \W?\d)"  # "Rejected change orders are returned", "Change orders approved by the manager are listed"
_OF_MANY = re.compile(rf"(?:{_GONE}|{_REFUSED}) {_MANY}|{_MANY} {_SIGNED}\b.{{0,60}}\b(?:are|must|shall|may|will|can)\b")
_MANY_ARE = re.compile(rf"{_MANY} are (?:\w+ly )?(?:{_SIGNED}|{_REFUSED}|{_GONE})\b")  # "Field changes are signed by the superintendent"
_THESE = re.compile(r"\b(?:the|these|those|your|our|my|both|following|above|listed)(?: \w+){0,2} $")
_BY_SIGNING = re.compile(r"\bby (?:\w+ )?(?:signing|signatures?|executing)\b|\bundersigned\b|\bsignatures? (?:below|hereon|indicates?|constitutes?|means)\b")
_OF_ELSE = re.compile(  # "the agreement approved by the Council on January 5"
    r"\b(?:agreement|contract|project|bid|budget|award|resolution|grant|plans?|loan|lease|policy|(?<!extra )(?<!additional )(?<!added )(?<!this )work)\b,?(?: (?:that|which))?(?: (?:was|is|were|are|(?:has|have|had) been))? $")
_VERB_FIRST = re.compile(rf"(?:fully |duly |not )?(?:{_SIGNED}|adopted|{_GONE}|{_REFUSED})\b")
_OURS = re.compile(rf"\b(?:it|this|{NAMED}|(?:extra|additional|added|changed) work|price|cost|amount|sum|scope|you (?:are|were|have been))\b")
_SUBJECT = re.compile(r"([^,;:]{1,90}?)\b(?:was|were|is|are|has been|have been|had been|got)\b")
_PASSIVE = re.compile(r"\b(?:was|were|is|are|has been|have been|had been|got)(?: \w+ly)? $")
_OBJECT = re.compile(r"(?: [\w'’-]+){0,4}")
_IN_GENERAL = re.compile(rf"\b(?:an?|any|each) (?:\w+ ){{0,3}}?{NAMED}\b")  # "without a signed change order"
ADVISER = re.compile(  # their approval does not decide when the owner has still to sign
    r"\b(?:(?<!city )(?<!county )(?<!town )(?<!district )engineer|architect|consultant|designer)(?: of record)?(?: (?:has|have|had))?(?: \w+ly)? (?:approved|accepted|signed)\b"
    r"|\b(?:approved|accepted|signed) by (?:the |our )?(?:architect|engineer|consultant|designer)\b")
CONTRACTOR_ONLY = re.compile(
    r"\b(?:sub)?contractor(?: (?:has|have|had|already|hereby))* (?:approved|accepted|signed|executed)\b"
    rf"|\b(?:approved|accepted|signed|executed) by (?:the |our )?(?:general |prime )?(?:sub)?contractor\b(?!.{{0,40}}\b(?:and|&) (?:by )?(?:the |our )?(?:\w+ )?{BODY}\b)")


_REACH = 200  # letters before and after a status word that can still belong to it


def depends(words: str, m: re.Match, status: str) -> bool:
    """True when the sentence only says what happens once, until or unless there is a decision."""
    clause = re.split(r"[,;:]", words[max(0, m.end() - 300): m.end()])[-1]
    behind = {"approved": _ONLY_IF, "rejected": _LAPSES, "void": _LAPSES}.get(status)
    return bool(_WAITS.search(clause) or status == "void" and _COULD.search(clause) or behind and behind.match(words[m.end(): m.end() + 80]))


def _is_beside_the_point(words: str, m: re.Match, status: str, kind: str, own: str) -> bool:
    """True when the words are about another change order, about all of them or about something else, or when they only name a field to fill in."""
    if about_another(m.group(), own):
        return True
    if status == "pending":
        before, near = words[max(0, m.start() - _REACH): m.start()], words[max(0, m.start() - 80): m.end() + 20]
        if kind == "said":
            near = "" if _OURS.search(before) else before + _OBJECT.match(words, m.end())[0]  # "The sample is waiting for approval"
        return bool(_BESIDES.search(near) or kind == "term" and _IN_GENERAL.search(words[max(0, m.start() - 10): m.end() + 30]))
    if _is_said_of_all(words, m) or _is_said_of_else(words, m):
        return True
    if status == "approved":
        return _is_no_approval(words, m)
    away = _DONE_AWAY.search(words, m.start(), m.end())
    return bool(away and _NOT_SO.search(words[max(0, away.start() - 30): away.start()]) or _A_FIELD.fullmatch(words[m.start(): m.end() + 80]))


def _is_said_of_all(words: str, m: re.Match) -> bool:
    """True for "any change order is void without a signature", "rejected change orders are returned" and "changes are signed by the manager"."""
    before = words[max(0, m.start() - 40): m.start()]
    if _ANY_ONE.search(before) and _OF_ALL.search(m.group()) or _OF_MANY.match(words, m.start()):
        return True
    return bool(_MANY_ARE.match(words, m.start())) and not _THESE.search(before)


def _is_said_of_else(words: str, m: re.Match) -> bool:
    """True for "the color was approved by the owner" and "the permit was denied on May 2 and approved on May 9", where the status is that of something else."""
    before = words[max(0, m.start() - _REACH): m.start()]
    if not _VERB_FIRST.match(m.group()) or _OURS.search(before):
        return bool(re.search(rf"\b{_MANY} $", before))
    if _PASSIVE.search(before):
        return bool(_BESIDES.search(before)) or not re.search(rf"\bby (?:the |our )?(?:\w+ ){{0,4}}?{_PANEL}\b", m.group())
    subject = _SUBJECT.match(before)
    return bool(subject) and not re.search(rf"\b{_WHO}\b", subject[1])


def _is_no_approval(words: str, m: re.Match) -> bool:
    """True for "no claim will be accepted", "will be approved in June", "by signing you agree that it is approved", "the agreement approved by the board" and "signed by the contractor"."""
    to_come = any(found.end() > m.start() for found in TO_COME.finditer(words, max(0, m.start() - 12), m.end()))
    before = words[max(0, m.start() - 60): m.start()]
    of_else = _VERB_FIRST.match(m.group()) and _OF_ELSE.search(before)
    return bool(to_come or of_else or _BY_SIGNING.search(before) or _NOT_ONE.search(before) or _meets(CONTRACTOR_ONLY, words, m))


def _meets(pattern: re.Pattern, words: str, m: re.Match) -> bool:
    """True when the pattern shares some of its words with this match."""
    return any(found.start() < m.end() and found.end() > m.start() for found in pattern.finditer(words, max(0, m.start() - 60), m.end() + 100))


def _words_of(sentence: str) -> str:
    """The folded words from the first letter on, with "VOID - duplicate" as "void, duplicate", and "approves" as it was, which folds to "approve"."""
    words = re.sub(r"^\W+", "", fold(re.sub(r"(?<=\w)\s+[-\u2013\u2014]+\s+(?=\w)", ", ", sentence)).text)
    return re.sub(r"\bapprove\b", "approves", words) if re.search(r"\bapproves\b", sentence, re.I) and not re.search(r"\bapprove\b", sentence, re.I) else words


def said_in(sentence: str, is_heading: bool, own: str = "") -> tuple[str, float, str] | None:
    """What a sentence says about the change order. Over a signature line it is only the text of the form."""
    words = _words_of(sentence)
    if EITHER.search(words):
        return None
    full = sentence.rstrip().endswith(".")
    to_sign = is_heading and not (full and find_dates(sentence)) or TO_SIGN.search(words) and not full
    told, waits = [], 0.0
    for status, score, kind, pattern in _DECISION:
        if status in ("approved", "rejected") and _OTHERS.search(words):
            continue
        for m in pattern.finditer(words):
            if _is_beside_the_point(words, m, status, kind, own):
                continue
            denied = status == "approved" and bool(_NOT.search(words[max(0, m.start() - 12): m.end()]))
            if status != "pending" and (denied or depends(words, m, status)):
                waits = max(waits, 2.6 if denied else 2.0 if status != "void" else 0)
            elif status != "approved":
                told.append((m.end(), status, score, kind))
            elif not to_sign:
                told.append((m.end(), *_as_approved(words, m, score), kind))
    if told:
        in_turn = [t for t in told if t[3] == "said" and t[2] >= 3] if len(_DAY.findall(words)) > 1 or _IN_TURN.search(words) else []
        return (max(in_turn) if in_turn else told[0])[1:]  # "Tabled on May 6 and approved on May 20"
    return ("pending", waits, "said" if waits > 2 else "term") if waits else None


def _as_approved(words: str, m: re.Match, score: float) -> tuple[str, float]:
    """An approval, or "pending" when the sentence goes on that somebody else has still to sign."""
    before, behind = words[max(0, m.start() - _REACH): m.start()], words[m.end(): m.end() + _REACH]
    if (ONE_MISSING.search(before) or ONE_MISSING.search(behind) or _SENT_ALONG.search(behind)) and not _BESIDES.search(behind):
        return "pending", score
    return "approved", score - 0.6 * _meets(ADVISER, words, m)
