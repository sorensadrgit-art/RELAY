"""Does the page say that the fee a field names is free? (owner decision, 2026-12-25)

"Free" counts as a price of zero only when the text ties it to that same fee, for everyone it
names and without a condition. The clause that says so must consist entirely of words known to
be harmless: one unknown word ("Sundays", "pass", "shop") and it does not count. Looking for
words that restrict instead would miss the next phrasing nobody thought of. A missed "free"
costs one answer; a wrong one is a false VERIFIED."""

import re
from itertools import pairwise


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# "There is no entrance fee" says that admission is free (owner decision, 2026-12-25). It is read
# as "free entrance", so every limit on "free" applies to it too.
_NO_FEE = re.compile(
    r"\b(?:(?:there(?: is| are|['\u2019]s)|has|have) )?no "
    r"(?:(?P<fee>(?:general )?(?:admission|entrance|entry)) (?:fees?|charges?)"
    r"|(?:fee|charge) for (?P<for>admission|entrance|entry))"
    r"(?: (?:is |are )?(?:charged|required|collected))?(?![\w-])",
    re.IGNORECASE,
)
# Other plain ways to say it, read as "free entrance" too: "does not charge an entrance fee",
# "entrance fees are not charged", "there is no fee to enter the park".
_NEVER_CHARGED = re.compile(
    r"\bdo(?:es)?(?: not|n['\u2019]t) charge (?:an? |any )?(?:general )?"
    r"(?:admission|entrance|entry)(?: (?:fees?|charges?))?(?![\w-])"
    r"|\b(?:admission|entrance|entry) (?:fees?|charges?) (?:is|are) (?:not|never) "
    r"(?:charged|collected|required)(?![\w-])",
    re.IGNORECASE,
)
# "An entrance pass is not required" says nobody needs a pass to get in: free entrance, read
# with the same limits as every other wording ("on Sundays", "for members" withdraw it).
_NO_PASS_REQUIRED = re.compile(
    r"\b(?:an?|the|our)? ?(?:entrance|entry|admission) (?:pass(?:es)?|ticket(?:s)?) "
    r"(?:is|are) not (?:required|needed|necessary)\b",
    re.IGNORECASE,
)
_NO_FEE_TO_ENTER = re.compile(
    r"\b(?:(?:there(?: is| are|['\u2019]s)|has|have) )?no (?:(?:admission|entrance|entry) )?"
    r"(?:fees?|charges?|cost) (?:to (?:enter|visit)|for (?:entering|visiting))"
    r"(?P<to> (?=\w))?(?![\w-])",
    re.IGNORECASE,
)
_AT_NO_CHARGE = re.compile(
    r"\b(?:open )?(?:at no (?:charge|cost)|without charge)(?![\w-])", re.IGNORECASE
)
FREE_VALUE = re.compile(
    r"(?:(?:admission|entry|entrance) )?free(?: (?:admission|entry|entrance|of charge))?"
    rf"|(?i:{_NO_FEE.pattern})"
)
_ADMISSION = _words("admission admissions admittance entry entrance ticket tickets")
_EXTRAS = _words(
    "shipping delivery trial trials cancel cancellation cancellations refund refunds return "
    "returns parking wifi internet shuttle shuttles"
)
FREE_EXTRA = re.compile(rf"\b(?:{'|'.join(sorted(_EXTRAS))}|wi-fi)\b", re.IGNORECASE)
AUDIENCE = {
    word: group
    for group, words in {
        "adult": "adult adults",
        "child": "child children kid kids",
        "infant": "infant infants baby babies toddler toddlers",
        "youth": "youth youths teen teens",
        "senior": "senior seniors",
        "student": "student students",
        "member": "member members",
        "military": "military veteran veterans",
        "teacher": "teacher teachers educator educators",
        "resident": "resident residents",
    }.items()
    for word in words.split()
}
# Words in a field name that do not say which fee it is.
_NEUTRAL = _words(
    "fee fees price prices pricing cost costs general regular standard base total amount "
    "museum park visit visitor visitors online onsite is"
)
_NOT_A_NAME = _words("phone number hours address url link in on for contact daily annual")
_BE = _words("is are be remains always currently completely absolutely totally entirely")
# Harmless anywhere in the clause.
_PLAIN = _words(
    "free the this our we all general regular standard basic museum to at for of fee fees price "
    "prices cost costs everyone everybody visitors guests enjoy it and"
)
_PLAIN_PHRASES = re.compile(
    r"\b(?:every day (?:of the year|we(?:['\u2019]re| are) open)|every day|each day|all day"
    r"|all year(?:[ -]round)?|year[ -]round|daily|of charge"
    r"|open to (?:the public|all|everyone)|(?:to|for) the public|for all ages"
    r"|(?:we|(?:the )?museum) (?:always )?offers?|national military park"
    r"|at all times|in any season)\b"
)
_FREE_TO_VISIT = re.compile(
    r"\bfree (?:to (?:visit|enter|attend)|(?:and )?open to (?:the public|all|everyone)"
    r"|(?:to|for) (?:all(?! ages)|everyone)(?: (?:visitors|guests))?)\b"
)
_AGE_WORDS = _words("under over and ages age aged years old up younger older")
_AGE_NEUTRAL = _words("and ages age aged years old")
# Sold apart from admission: a sentence made of these and plain words prices only them.
_SEPARATE = _words(
    "special exhibition exhibitions exhibit exhibits tour tours guided audio guide guides film "
    "films imax planetarium"
)
# Parts of a place, not the place: "the library" at the Morgan Library & Museum.
_PARTS = _words(
    "memorial library garden gardens park gallery galleries shop store cafe restaurant theater "
    "theatre zoo house tower grounds collection aquarium planetarium center annex plaza"
)
_EXTRAS_OR_SEPARATE = dict.fromkeys(_EXTRAS | _SEPARATE, "")
# In an institution's name, but too common to tell two of them apart.
_GENERIC_NAME = _words(
    "art arts center centre institute museum museums national american city state historic "
    "historical site battlefield of the and"
)
# Part of a name that the own page often leaves out: "Admission is free" at smithplayground
# .org answers for the Smith Memorial Playground.
_NAME_ONLY = _words("memorial building")
_NUMBERS = dict(
    zip(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen twenty twenty-one".split(),
        map(str, range(1, 22)),
        strict=True,
    )
)
_AGE_IN_WORDS = re.compile(
    rf"\b(?:{'|'.join(sorted(_NUMBERS, key=len, reverse=True))})"
    r"(?= (?:(?:and|or|&) (?:under|younger|over|older|up)|years?)\b)",
    re.IGNORECASE,
)
# The whole sentence says that a pass is on sale, and nothing about who pays without one.
_PASS_ON_SALE = re.compile(
    r"\s*(?:the |an? |our )?(?:(?:america the beautiful|national parks?|interagency|annual|senior|"
    r"access|military)(?:,? (?:and |or )?)?){1,4} ?pass(?:es)? (?:is|are|can be|may be) "
    r"(?:also )?(?:sold|bought|purchased|available|for sale)"
    r"(?: (?:here|online|at|in|the|our|visitors?|center|desk|store|shop|gate|entrance))*\s*[.!]?"
)
# Harmless in another clause of the same sentence: "donations welcome", "tickets not required".
_ASIDE = _words(
    "a an donation donations welcome appreciated suggested accepted encouraged recommended "
    "reservation reservations timed advance no or not required needed necessary"
)
_NEEDED = _words("required needed necessary")
# "No passes are required" asks nothing of anyone. Only kinds that say nothing about when or for
# whom: "no Sunday pass is needed" leaves the other days open.
_KIND = (
    r"(?:(?:the|an?|any|and|or|special|separate|timed|timed[- ]entry|advance|entry|entrance"
    r"|admission|library|museum|mansion|park|annual|interagency|general|paper|printed) )"
)
_NOT_NEEDED = re.compile(
    rf"\b(?:you )?(?:do not|don['\u2019]t|never) need {_KIND}{{0,3}}(?:pass|ticket|card)\b"
    rf"|(?<!\w )\b{_KIND}{{0,3}}(?:pass(?:es)?|cards?|tickets?|reservations?) (?:is|are) "
    r"(?:not|never) (?:needed|required|necessary|sold)\b"
    rf"|\bno {_KIND}{{0,2}}card is (?:needed|required)(?: to (?:visit|enter|come in|get in))?"
    rf"|\bno {_KIND}{{0,2}}(?:pass(?:es)?|tickets?|reservations?) (?:is |are )?"
    r"(?:required|needed|necessary)\b"
)
# Beside the statement in one sentence, and harmless: when the place is open, how many come, what
# timed tickets are good for. Any other remark may be the catch: "but the building is a club".
_OWN_BUSINESS = re.compile(
    r"\s*(?:(?:is|are) (?:also )?open"
    r"|(?P<what>(?:[\w'-]+ ){0,5})(?:museum|gallery|library|house|mansion|building|garden"
    r"|park|zoo|cent(?:er|re))s? "
    r"(?:is|are) open"
    r"|welcomes (?:(?:around|about|over|more than|nearly|almost|some|half|a|one|two|three|four|five"
    r"|six|seven|eight|nine|ten|hundreds?|thousands?|millions?|of|[\d,.]+) ){0,5}"
    r"(?:visitors|guests|people)(?: (?:each|every|a|per) year| annually)?"
    r"|(?:timed |advance |timed-entry )?(?:tickets?|reservations?) helps? (?:us|the \w+)"
    r"(?: to)? (?:control|manage|plan)(?: for)?(?: (?:our|the|its|capacity|crowds?|visitor|numbers"
    r"|attendance)){1,3}"
    r"|visitors of (?:every|all|any) (?:ages?|abilities|ability|faiths?|backgrounds?|beliefs?)"
    r"(?: and (?:ages?|abilities|ability|faiths?|backgrounds?|beliefs?))? (?:is"
    r"|are) welcome)\s*[.!]?\s*"
)
_ASKS = re.compile(
    r"\b(?:needs?|must|requir\w*|pays?|paid|limited|if|provided|long as|once|when|where|you|your|"
    r"those|who|some|certain|select\w*|other|with|fees?|charges?|costs?|prices?|sold|sells?|buy|"
    r"buying|bought|included|during|after|discount\w*)\b"
)
# A line that starts with one of these belongs to the statement before it.
_LIMIT = (
    r"(?:for|on|with|when|if|except|excluding|excludes?|excluded|until|till|only|during|after|"
    r"before|unless|from|between|through|while|where|who|by|first|second|third|last|every|"
    r"today|weekdays?|weekends?|holidays?|(?:mon|tues|wednes|thurs|fri|satur|sun)days?|"
    r"mornings?|evenings?|nights?|win|select|selected|some|certain|limited|eligible|qualif\w+)"
)
_LIMITS = re.compile(rf"\b{_LIMIT}\b")
_CONTINUES = re.compile(rf"(?!https?:)\s*(?:[a-z(*\u2020\u2021]|(?i:{_LIMIT}\b))")
_DAYS = re.compile(r"\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\b")
# In a sentence or line beside the statement, one of these may limit it.
_CUE = re.compile(
    r"\b(?:only|except\w*|exclud\w*|unless|not apply|valid|proof|eligib\w*|qualif\w*|member\w*|"
    r"must|offers? ends?|ends|expires?|until|show|present|\w*card|id|groups?|schools?|"
    r"january|february|march|april|june|july|august|september|october|november|december|"
    r"may \d+|\w*residen\w*|weekdays?|weekends?|holidays?|first|second|third|last|this|today|"
    r"tonight|lectures?|concerts?|festivals?|screenings?|workshops?|coupons?|vouchers?|"
    r"everyone else|others|otherwise|regular price|full price|free days?|"
    r"(?:community|family|open|opening|special) days?|event|events|win|purchase|pass|passes)\b"
)
# It says "open", but on one day of the month, for an occasion, or for money.
_OPENS_ONCE = re.compile(
    r"\b(?:first|second|third|fourth|last|other|this|next) (?:mon|tue|wed|thu|fri|sat|sun)"
    r"|\bopen days?\b|\bbefore (?:we open\b|noon\b|\d)|\bopen(?:s|ed)? (?:her|his|their"
    r"|it)\b|\bpaying\b"
    r"|\b(?:our|the) (?:standard|usual|regular|normal|full)\b[^.;]{0,20}\brates?\b"
    r"|\brates? (?:apply|begin)\b"
)
# "You pay" is a price; "you never pay" and "before you go" are not.
_DENIES = re.compile(r"\b(?:not|never|\w+n['\u2019]t|nobody|no one|nothing|without|before)\b")
# Whole sentences only: anything more in one of these may be the condition.
_NO_LIMIT = re.compile(
    r"\s*(?:(?:you|visitors?|guests?|everyone|nobody|no one) (?:(?:do|will|does) not|never"
    r"|\w+n['\u2019]t)?"
    r" ?(?:ever |have to |need to )?pays?(?: nothing)?(?: admission| an? (?:entrance|entry"
    r"|admission) fee)?"
    r"(?: to (?:come in|get in|enter|visit))?(?: here)?(?: again for a whole year)?"
    r"|(?:walk|come) in without paying"
    r"|(?:you|visitors?|guests?) (?:(?:do|will) not|don['\u2019]t|never) (?:need|have) to "
    r"(?:buy|book|get|purchase) (?:an? |any )?(?:advance )?tickets?(?: in advance)?"
    r"|pay nothing"
    r"|(?:know |plan )?before you (?:go|visit|come|arrive|travel))\s*[.!]?\s*"
)
_YOU_NEED = re.compile(
    r"\b(?:visitors?|guests?|everyone|everybody|people|you)(?: (?:will|also|all))? needs? "
    r"(?:\w+ ){0,3}(?:permit|pass|ticket|card|wristband|sticker|invitation|reservation"
    r"|membership)\b"
    r"|\b(?:when|if|while|unless|provided|once|after|until|as long as) you\b|\b(?:is|are) for "
    r"(?!all\b|everyone\b|sale\b)"
    r"|\b(?:buys?|pays?|paid|wristbands?|with a guide|books? an? (?:\w+ )?(?:tour|visit))\b"
)
_HOURS = re.compile(r"\s*(?:we are |the museum is )?(?:closed|open(?! house)|hours)\b")
# "Open to the public" says when; "open to cardholders" says who.
_ACCESS = re.compile(
    r"\b(?:open(?: \w+)? (?:to|for|with|by|if|when|upon)|closed to)\b(?P<who>[^,.;!?]*)"
)
# Limits nobody: "visitors of all ages", "extended hours".
_ANYONE_ANYTIME = re.compile(
    r"\ball ages\b|\b(?:extended|longer|regular|normal|holiday|summer|winter) hours\b"
)
_WHEN = _words(
    "a an am pm noon midnight day days daily week year round season through thru until from in on "
    "public visit mon tue tues wed thu thurs fri sat sun monday tuesday wednesday thursday friday "
    "saturday sunday mondays tuesdays wednesdays thursdays fridays saturdays sundays weekdays "
    "weekends every each hour hours dawn dusk sunrise sunset morning afternoon evening except "
    "holiday holidays thanksgiving christmas eve new january february march april may june july "
    "august september october november december"
)
_DAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?s?"
_DAY_RANGE = re.compile(rf"\b{_DAY}\s*(?:-|\u2013|\u2014|to|thru|through)\s*{_DAY}\b")
_DAY_ROW = re.compile(
    rf"\s*{_DAY}\b[^a-z]*(?:(?:[ap]\.?m|noon|closed|to)\b[^a-z]*)*", re.IGNORECASE
)
# Headings that say nothing about who or when.
_HEADING = _words(
    "visit visiting plan planning your information info hours rates welcome location directions "
    "details overview passes know before you go how much what does faq about a us & policy "
    "daily today admissions getting here open ages"
)
_TITLES = _words(
    "home homepage fees faqs frequently asked questions official hours tickets visitor visitors "
    "information operation opening times contact address map pricing guide accessibility practical"
)
_FREE_START = re.compile(r"\s*free(?![\w-])", re.IGNORECASE)
_FOOTNOTE = re.compile(r"\S\s?[*\u00a7\u2020\u2021\u00b9\u00b2\u00b3]")
_MONEY = re.compile(
    r"[$\u20ac\u00a3]\s?\d|\b(?:usd|eur|gbp)\s?\d|\b\d[\d.,]{0,14}-?\s?(?:usd|eur|gbp|dollars?|euros?|pounds)\b"
    r"|\b(?:two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty)(?:-\w+)? "
    r"(?:dollars|euros|pounds)\b",
    re.IGNORECASE,
)
_AMOUNT = re.compile(rf"(?:{_MONEY.pattern})[\d.,]*(?<![.,])", re.IGNORECASE)
_DONATION = _words("donation donations")
_VISITORS = "|".join(sorted(["visitors?", "guests?", r"non-?\w+", *AUDIENCE]))
_EXTRA_NAMES = "|".join(sorted(_EXTRAS | _DONATION))
# Whose extra it is: "visitor parking", "parking for guests".
_ITS_AUDIENCE = re.compile(
    rf"\b(?:{_VISITORS}) (?=(?:{_EXTRA_NAMES})\b)"
    rf"|\b(?P<extra>{_EXTRA_NAMES}) for (?:all )?(?:{_VISITORS})\b"
)
# Says how an amount is counted, not what it buys.
_COUNTED = re.compile(
    r"\bper [\w-]+|\b(?:including|includes|plus|with) (?:sales )?(?:tax(?:es)?|vat)\b"
)
# Beside an extra, one of these means that the amount buys something else too.
_NOT_JUST = _words(
    "including includes include included with plus pay pays visitor visitors guest guests everyone "
    "everybody else others person people"
)
_MERIDIEM = re.compile(r"\b([ap])\.\s?m\b\.?", re.IGNORECASE)
_TITLE = re.compile(r"^Page title: (.*)$", re.MULTILINE)
_ZERO = re.compile(
    r"(?:[$\u20ac\u00a3]|\b(?:usd|eur|gbp))\s?0(?:\.00?)?(?![.,]?\d)"
    r"|(?<![\d.,])0(?:\.00?)?\s?(?:usd|eur|gbp|dollars?|euros?|pounds)\b",
    re.IGNORECASE,
)
# No digits before the "@": "$25@door" is a price.
_URL = re.compile(r"(?:https?://|www\.)\S+|(?<![\w$.@+-])[A-Za-z][A-Za-z._+-]*@[\w-]+(?:\.[\w-]+)+")
_SENTENCE = re.compile(r"(?:[^.;!?\n]|\.(?=\w))+[.;!?]?")  # keeps its end mark
# "Admission is free.Open daily": two elements of a page, joined. Not "10 a.m.Closed" or "U.S.".
_NO_SPACE = re.compile(r"(?<=[a-z]{2}\.)(?=[A-Z][a-z]|A )")
_CLAUSE = re.compile(
    r",(?!\d)|\b(?:but|while|although|though|plus)\b"
    r"|\bso (?=you|we|come|there)|\band (?=(?:is|are|has|have|welcomes?|offers?"
    r"|no (?:pass(?:es)?|tickets?|reservations?))\b)"
)
_LEADS = re.compile(
    r"\s*(?!from the\b|in the (?:news|press|area)\b|each tour (?:lasts|takes)\b)"
    r"(?:on|during|this|these|that|every|each|for|from|until|after|before|with|when|if|by|in|"
    r"(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*)\b"
)
# House rules about things, large groups booking ahead, and "become a member today" stand on most
# pages and say nothing about who gets in. Whole sentences without a free word in them: anything
# else beside the statement, or joined to one of these, may limit it.
_THING = (
    r"(?:(?:large |all )?(?:backpacks?|bags?|umbrellas?|luggage|strollers?|coats?|food|drinks?"
    r"|tripods?))"
)
_HOUSE_RULE = re.compile(
    rf"\s*(?:{_THING}(?:(?:,| and| or) {_THING}){{0,3}} (?:(?:must|should|may|can) be (?:left"
    r"|checked|stored)|(?:is|are) not (?:allowed|permitted))"
    r"(?: (?:in|at) (?:the |our )?(?:lockers?|cloakroom|coat ?room|coat check|front desk"
    r"|street level|galleries|museum|building))?(?: near the entrance)?"
    r"|groups of \d+ or more (?:should|must) (?:call|book|reserve)"
    r"(?: (?:at least )?(?:an?|one|two|three|four|\d+) (?:days?|weeks?|months?))?"
    r" (?:ahead|in advance)"
    r"|(?:become a member|join)(?: us)? (?:today|now)"
    r"(?: and support (?:our|the) (?:work|mission|museum|collection|programs))?)\s*[.!]?\s*"
)
_EVENTS = re.compile(
    r"\b(?:join us|celebrat\w+|tonight|events?|lectures?|concerts?|festivals?|screenings?|"
    r"workshops?|performances?|opening of|(?:community|family|open|special) days?|"
    r"(?:this|next) (?:mon|tues|wednes|thurs|fri|satur|sun)day)\b"
)
_SHOWS = _words(
    "series film films movie movies show shows concert concerts festival festivals fair fairs camp "
    "camps class classes workshop workshops lecture lectures talk talks event events market "
    "markets night nights party gala club program programs programme exhibition exhibitions "
    "exhibit exhibits performance performances screening screenings hunt contest race "
    "celebration conference symposium"
)
# "Quilt Show at Greer Mansion": what comes before is held there.
_HELD_AT = re.compile(r" (?:at|with|in|from|@) ")
# A child is twelve at most: "children (12 and under)" are all of them, "5 and under" are not.
_EVERY_CHILD = re.compile(
    r"(?<=children )\(?(?:ages? )?(?:(?:1[2-7]) (?:and|&|or) (?:under|younger)|under 1[3-8])\)?"
)
# A door, not the fee: "lockers near the entrance".
_DOOR = re.compile(
    r"\b(?:near|at|by|beside|inside|outside|through|from|use|via) (?:the |our )?(?:\w+ )?entrance\b"
    r"|\b(?:first|second|third) floor\b"
)
_SUNLIGHT = (
    r"(?:(?:\d+ minutes|half an hour|an hour) (?:before|after) )?"
    r"(?:sunrise|sunset|dawn|dusk)"
)
_OPEN_IN_FAIR_WEATHER = re.compile(
    r"\b(open(?: daily| every day| year-round)?)(?:,? weather permitting\b"
    r"| \(weather permitting\))",
    re.IGNORECASE,
)
_OPEN_BY_DAYLIGHT = re.compile(
    rf"\bopen(?: daily| every day)?(?: \(?weather permitting\)?)?(?: from)? {_SUNLIGHT} "
    rf"(?:to|until|till) {_SUNLIGHT}\b"
)
# Something is owed after all, or it is not for everyone.
_OWES = re.compile(
    r"\b(?:mandatory|not optional|obligat\w*|compulsory|payments?|payable|surcharges?|levy"
    r"|deposits?|minimum|"
    r"cover charge|due(?! to\b)|expected|we expect|asked to|suggested price|we charge|invitation"
    r"|nobody else|no one "
    r"else)\b"
)
# After "no tour is required": only words for getting in, or it may be for some days or people.
_TO_GET_IN = r"(?: (?:to (?:enter|visit|come in|get in)|for (?:entry|admission|entrance)))?"
_OWES_NOTHING = re.compile(
    r"\bno (?:(?:further|additional|extra|other|advance|up-?front|entry|entrance|admission) )?"
    r"(?:payment|surcharge|deposit|levy|cover charge|minimum)s? "
    r"(?:(?:is|are) )?(?:required|needed|necessary|due|expected|applies|apply)"
    rf"{_TO_GET_IN}\s*(?=[.!;]|$)"
    rf"|\bnot (?:mandatory|obligatory|compulsory|required){_TO_GET_IN}\s*(?=[.,!;]|$)"
)
_NO_SUCH_CHARGE = re.compile(
    r"\s*(?:there is )?no [$\u20ac\u00a3]\s?\d{1,3}(?:\.\d\d)? (?:admission|entry|entrance) "
    r"(?:charge|fee|price)\s*[.!]?\s*"
)
_MUST_PAY = re.compile(
    r"\b(?:mandatory|not optional|obligat\w*|compulsory|cover charge|gifts?(?! (?:shops?"
    r"|stores?|cards?)\b))\b"
)


_PAYABLE = re.compile(
    r"\bpayable (?:at the (?:machine|kiosk|meter|exit)|(?:by|with) (?:card|cash|app)|online)\b"
)
# "Large crowds are expected": nobody owes that.
_COMES = re.compile(
    r"\b(?:crowds?|queues?|lines?|delays?|waits?|traffic|rain|snow|storms?|closures?) "
    r"(?:is|are|may be|can be|should be) expected\b"
)


def _owes(sentence: str) -> bool:
    return _OWES.search(_COMES.sub(" ", _OWES_NOTHING.sub(" ", sentence))) is not None


# Anywhere on the page: the way in is a tour, or someone pays the usual price.
_NOT_SO_FREE = re.compile(
    r"\b(?:entry|entrance|admission|visits?|access|visited|seen) (?:is "
    r"|are )?(?:only )?(?:by|on|with|"
    r"through) (?:an? )?(?:\w+ )?tours?\b|\btours? (?:tickets? )?(?:is |are )?(?:required|needed)\b"
    r"|\b(?:everyone|everybody|all) else pays?\b|\b(?:all )?others pay\b"
)
_USUAL_PRICE = re.compile(
    r"\b(?:usual|normal|regular|standard|full) (?:admission )?(?:prices?|rates?|fees?|charges?)\b"
    r"(?!\s*(?::|-|\||is|are)?\s*free\s*(?:[.!]|$))"
)
_NO_USUAL_PRICE = re.compile(
    r"\s*(?:there (?:is|are) )?no (?:usual|normal|regular|standard|full) admission "
    r"(?:prices?|rates?|fees?|charges?)(?: (?:apply|applies))?\s*[.!]?\s*"
)
# "Guided tours are at standard rates": about the tours, unless it is "on tour days".
_USUAL_FOR_OTHERS = re.compile(
    r"\s*(?!(?:on|during|for|when|if|after|before|in|at|outside|except|unless|with|without)\b)"
    r"(?P<what>(?:[\w'-]+ ){0,2}(?:tours?|films?|planetarium|workshops?|class(?:es)?|rentals?"
    r"|parking|audio guides?|lockers?|camping))(?::| (?:is|are)\b)"
)
_NO_TOUR_NEEDED = re.compile(
    r"\bno (?:guided )?tours? (?:tickets? )?(?:is |are )?(?:required|needed)"
    rf"{_TO_GET_IN}\s*(?=[.!;]|$)"
)
# "Guided tours" above "Adults $5": what those rows are the price of.
_ACTIVITY = re.compile(
    r"(?:[\w'-]+ ){0,3}(?:tours?|films?|planetarium|exhibitions?|workshops?"
    r"|class(?:es)?|rentals?):?"
)
# "Parking" above "Cars $15", "Gift shop" above "Postcards $5".
_EXTRA_HEADING = re.compile(
    r"(?:[\w'-]+ )?(?:(?P<cars>parking)|gift shop|shop|store|caf[e\u00e9]|restaurant|menu):?"
)
_VEHICLES = re.compile(r"\b(?:cars?|motorcycles?|vehicles?|bus(?:es)?|rvs?|vans?)\b")
_GOODS = (
    r"(?:some )?(?:souvenirs?|gifts?|postcards?|books?|toys|snacks?|drinks?|coffee|food|lunch"
    r"|jewelry|cards|prints)"
)
_TO_THE_SHOP = re.compile(
    rf"\s*(?:(?:you|visitors|guests) (?:can|may) )?(?:buy|purchase) {_GOODS}(?:(?:,| and| or)"
    rf" {_GOODS}){{0,3}} (?:in|at|from) (?:our|the) (?:gift |museum )?(?:shop|store|caf[e\u00e9])"
    r"\s*[.!]?\s*"
)
# Too much for a ticket, or money that was given, won or raised: nobody pays it to get in.
_NO_TICKET_PRICE = re.compile(
    r"[$\u20ac\u00a3]\s?(?:\d{1,3}(?:,\d{3}){1,3}|\d{4,9}|\d{1,4}(?:\.\d{1,2})? ?"
    r"(?:thousand|million|billion))(?!,?\d)(?:\.\d\d)?"
    r"|\b(?:raised|won) [$\u20ac\u00a3]\s?\d{1,3}(?![.,]?\d)"
    r"|[$\u20ac\u00a3]\s?\d{1,3} (?:grant|prize|award|scholarship)s?\b"
)
# Whole sentences about an extra that costs money, and nothing about getting in.
_PAID_EXTRA = re.compile(
    r"\s*(?:paid (?:(?:street |garage |on-?site )?parking|(?:guided |audio )?tours?|audio guides?"
    r"|lockers?|workshops?) (?:is|are) (?:also )?(?:available|offered)"
    r"(?: (?:nearby|on[ -]?site|(?:near|at|next to) the (?:museum|park|entrance)))?"
    r"|(?:you |visitors |guests )?pay for parking (?:at|in|by|with) the (?:kiosk|machine|meter|app"
    r"|garage)|parking is paid)\s*[.!]?\s*"
)
# "Handmade gifts from $5 in our gift shop": for sale there. "A gift of $5" may be owed.
_SHOP = r"(?:gift |museum )?(?:shop|store)"
_ON_THE_SHELF = (
    rf"(?:(?:handmade|unique|local|great|special) )?{_GOODS}(?:(?:,| and| or) {_GOODS}){{0,3}}"
    rf" (?:start )?(?:from|at) (?:{_MONEY.pattern})[\d.,]*"
)
_FOR_SALE = re.compile(
    rf"\s*(?:{_ON_THE_SHELF} (?:(?:is|are) available )?(?:in|at|from) (?:our|the) {_SHOP}"
    rf"|{_SHOP}: {_ON_THE_SHELF})\s*[.!]?\s*",
    re.IGNORECASE,
)
_NUMBER = r"(?:\d{1,3}|an?|one|two|three|four|half an)"
_TIME_TO_ALLOW = re.compile(
    r"\s*(?:please |we (?:recommend|suggest) )?(?:allow|allowing|plan|planning|set aside)"
    rf" a minimum of {_NUMBER}(?: ?(?:to|or|-) ?{_NUMBER})? (?:hours?|minutes)"
    r"(?: (?:for (?:your|a|the) (?:visit|tour)|to (?:see|explore) (?:everything|the \w+)))?"
    r"\s*[.!]?\s*"
)
_WHERE_TO_ASK = re.compile(
    r"\s*for (?:(?:more|further|additional) (?:information|info|details)|information|details"
    r"|directions|questions),? (?:please )?(?:contact|call|email|see|visit|check)(?: us)?"
    r"(?: at| on)?(?: (?:weblink|(?:our|the) (?:map|website|site|calendar)|[\d().\u2013 -]{7,20}))?"
    r"\s*[.!]?\s*"
)
_BOOK_A_TOUR = re.compile(
    r"\s*(?:(?:you|visitors|guests) (?:can|may) (?:also )?)?book a (?:guided )?tour"
    r"(?: (?:online|here|in advance|by phone))?\s*[.!]?\s*"
)
_LETS_IN = re.compile(r"\b(?:wristbands?|pass(?:es)?|permits?|badges?|stickers?|cards?|all)\b")
_RESERVED = re.compile(
    r"\s*(?:is |it is |this is )?(?:available|offered|reserved|restricted|intended|"
    r"limited|open|applies|applicable) (?:only )?(?:to|for)\b(?! (?:the public|all"
    r"|everyone[.!]?$|everybody[.!]?$))"
)
# What an amount buys, when it is not getting in: an item sold beside free admission.
_SOLD = re.compile(
    r"\b(?:tours?|films?|movies?|imax|planetarium|theat(?:er|re)|shows?|exhibits?|exhibitions?|"
    r"simulators?|rides?|class(?:es)?|workshops?|camps?|boats?|ferry|cruises?|"
    r"rentals?|(?:photo\w*|film\w*|hunting|fishing|bonfire|commercial|wedding) permits?"
    r"|audio|guides?|sessions?|lectures?|concerts?|performances?|productions?|"
    r"programs?|trips?|events?|encounters?|part(?:y|ies)|membership|dues|become a member"
    r"|join|dinners?|"
    r"tastings?|feed|feeding|climb|laser|clinics?|lessons?|"
    r"weddings?|cabins?|camping|lockers?|catalog(?:ue)?s?|gift cards?|shop|caf[e\u00e9]"
    r"|maps?|evenings?)\b"
)
_GETS_IN = re.compile(
    r"\b(?:combos?|bundles?|charge|admissions?|admittance|entry|entries|entrance|enter"
    r"|tickets?|general"
    r"|public|visitors?|"
    r"everyone|everybody|else|others?|tourists?|locals?|persons?|people|head|each|vehicles?"
    r"|cars?|motorcycles?|gate|"
    r"fares?|price[sd]?|standard|normal\w*|regular|daily|day|non-?\w+|out-of-\w+|\w*residen\w*|"
    r"over|under|ages?|aged|individuals?|famil(?:y|ies)|concessions?|reduced|only|"
    r"museum|park|zoo|house|gallery|galleries|collections?|gardens?|aquarium|site|pay|pays|"
    rf"{'|'.join(sorted(AUDIENCE))})\b"
)
_GETS_IN_BY_NAME = re.compile(r"\b(?:admission|entry|entrance|tickets?|general|museum)\b")
# Where the next priced thing starts: after a comma that follows an amount, or "and $5", "or $5".
_ITEM_END = re.compile(
    rf"(?<=[\d)a-z$\u20ac\u00a3]),(?!\d)(?=[^,]{{0,80}}(?:{_MONEY.pattern}))"
    rf"|\b(?:and|or|plus)\b(?=[^,]{{0,80}}(?:{_MONEY.pattern}))",
    re.IGNORECASE,
)
_TICKET_TO = re.compile(
    rf"\b(?:tickets?|admission|entry|entrance|prices?) (?:to|for) (?:the |our |all |an? )?"
    rf"(?P<what>(?:\w+ ){{0,2}}{_SOLD.pattern})"
)
_FOR_A_TOUR = re.compile(r"\s*for an? (?:guided |audio )?tour\s*[.!]?\s*")
# "Free; 18+": the number belongs to the statement, though a semicolon ends a sentence.
_ONLY_NUMBERS = re.compile(
    r";(?=[ \t]*\d[\d:/+\u2013 -]*(?:[ap]m[\d:/+\u2013 -]*){0,2}(?:[.\n]|$))"
)
_LINKING = _words("of the and at in for")
_NO_INITIALS = _words("art the www com org net gov edu")


_GETS_IN_FREE = re.compile(
    r"\b(?:everyone|everybody|anyone|all visitors) (?:gets? in|comes? in|enters?|is admitted) "
    r"(?:for )?free(?: of charge)?(?![\w-])",
    re.IGNORECASE,
)
_COSTS_NOTHING = re.compile(
    r"\b(?:(?P<fee>admission|entrance|entry) (?:costs nothing|is complimentary)"
    r"|charges? (?:nothing for|no) (?:admission|entrance|entry)(?: fees?)?"
    r"|no (?:admission|entrance|entry) is charged)(?![\w-])",
    re.IGNORECASE,
)


_BOTH = re.compile(
    rf"\b(?:(?P<fee>admission|entrance|entry) and (?:{'|'.join(sorted(_EXTRAS))}) (?=(?:is|are) )"
    rf"|(?P<free>free (?:general )?(?:admission|entrance|entry)) and (?:free )?"
    rf"(?:{'|'.join(sorted(_EXTRAS))})(?![\w-]))",
    re.IGNORECASE,
)


def _as_free(text: str) -> str:
    # A capital still starts a new statement; a small letter goes on with the line above.
    def free(m: re.Match[str], entrance: str) -> str:
        return f"{'Free' if m[0][0].isupper() else 'free'} {entrance}"

    text = _OPEN_BY_DAYLIGHT.sub("open", text)
    text = _OPEN_IN_FAIR_WEATHER.sub(r"\1", text)
    text = _BOTH.sub(lambda m: f"{m['fee']} " if m["fee"] else m["free"], text)
    text = _GETS_IN_FREE.sub(lambda m: free(m, "entrance"), text)
    text = _COSTS_NOTHING.sub(lambda m: free(m, "entrance"), text)
    text = _AT_NO_CHARGE.sub("free", text)
    text = _NO_FEE_TO_ENTER.sub(lambda m: free(m, "entrance to " if m["to"] else "entrance"), text)
    text = _NEVER_CHARGED.sub(lambda m: free(m, "entrance"), text)
    text = _NO_PASS_REQUIRED.sub(lambda m: free(m, "entrance"), text)
    return _NO_FEE.sub(lambda m: free(m, m["fee"] or m["for"]), text)


def means_free(field: str, value: str) -> bool:
    """The claimed value says free and states no limit of its own: "free", "$0", "always free",
    "Admission is free". "Free for members" is another claim: it carries its condition."""
    text = re.sub(r"\s+", " ", value).strip().rstrip(".!").lower()
    if _ZERO.fullmatch(text) or says_free(field, value):
        return True
    tokens = set(_tokens(_PLAIN_PHRASES.sub(" ", _FREE_TO_VISIT.sub("free", text))))
    return "free" in tokens and tokens <= _PLAIN | _BE | _ADMISSION


def page_title(document: str) -> str:
    titled = _TITLE.findall(document)
    return titled[-1] if titled else ""


def names_in(field: str) -> list[str]:
    """The words of a field name that can say whose fact it is: "franklin", not "adult fee"."""
    common = _NEUTRAL | _GENERIC_NAME | _ADMISSION | _AGE_WORDS | AUDIENCE.keys() | _NOT_A_NAME
    return [w for w in field.lower().split("_") if w and w not in common]


def quoted_free(field: str, excerpt: str, document: str, host: str = "") -> bool:
    """The excerpt says it, and still does with what surrounds it on the page: the model picks
    the quote, and "Admission is free" may go on "for members", there or on the next line."""
    title = page_title(document).lower()
    # "Fees & Passes" is an ordinary title.
    if _CUE.search(
        re.sub(r"\bpass(?:es)?\b", " ", title)
    ):  # "First Friday at the museum": the page is about an occasion
        return False
    site = f"{host} {title}".strip()
    if not says_free(field, excerpt, site):
        return False
    if admission_priced(field, document):
        return False
    at = document.find(excerpt)
    while at >= 0:
        around = _surroundings(document, at, at + len(excerpt))
        # Longer than any paragraph: what limits it could be anywhere, and reading it is slow.
        if len(around) <= 4000 and says_free(field, around, site, title):
            return True
        at = document.find(excerpt, at + 1)
    return False


def admission_priced(field: str, document: str) -> bool:
    """Somewhere the page asks money for getting in, so "free" there is for some people or some
    days, whatever the lines beside it say. Prices for other things ("parking $15", "tours $5 for
    adults") are no such sign. Only for a fee that is everyone's: a child's may well be free
    where adults pay."""
    words = set(field.lower().split("_"))
    # "five_and_under" is an age; "one_world" and "9_11" are names.
    age = any(w.isdigit() for w in words) and words & _AGE_WORDS
    if words & AUDIENCE.keys() or age or _AGE_IN_WORDS.search(field.replace("_", " ")):
        return False
    # A tour's own fee: only a price that names the tour speaks against it.
    named = {w.rstrip("s") for w in words if _SOLD.fullmatch(w)}
    if words & {"admission", "entrance", "entry"}:
        named = set()
    # Link addresses are no prices, and long runs of spaces only cost time.
    plain_lines = (
        " ".join(_NO_TICKET_PRICE.sub(" ", _URL.sub(" ", line)).split())
        for line in document.split("\n")
    )
    lines = [_NO_SPACE.sub(" ", line).lower() for line in plain_lines if line]
    activity = extra = ""
    for n, line in enumerate(lines):
        if line.startswith(("page title:", "page address:")):
            continue
        if named:
            if any(_prices_activity(sentence, named) for sentence in _SENTENCE.findall(line)):
                return True
            continue
        plain = _ZERO.sub(" free ", line)
        if _NOT_SO_FREE.search(_NO_TOUR_NEEDED.sub(" ", plain)):
            return True
        if any(_usual_price_to_get_in(sentence, words) for sentence in _SENTENCE.findall(plain)):
            return True
        if _ACTIVITY.fullmatch(line) and not _GETS_IN.search(line):
            # One of a list of links heads nothing.
            activity = "" if n and _ACTIVITY.fullmatch(lines[n - 1]) else line
        elif not (_AMOUNT.search(line) and _only_an_audience(line)):
            activity = ""
        if _EXTRA_HEADING.fullmatch(line) and not _GETS_IN.search(line):
            extra = "" if n and _EXTRA_HEADING.fullmatch(lines[n - 1]) else line
        elif extra and not _is_row_of(extra, line):
            extra = ""
        if extra or not _MONEY.search(line):
            continue
        for sentence in _SENTENCE.findall(_MERIDIEM.sub(r"\1m", line)):
            heads = n and _AMOUNT.match(sentence.strip()) and lines[n - 1][-1] not in ".;!?"
            label = lines[n - 1] if heads else activity
            if prices_admission(sentence, words, label):
                return True
    return False


_FOR_ITS_VISITORS = re.compile(r"\bfor (?:the |our )?\w+ (?:visitors|guests|groups)\b")


def _prices_activity(sentence: str, named: set[str]) -> bool:
    """ "Tours $5", but not "tour tickets are free, parking $5"."""
    sentence = _ZERO.sub(" free ", sentence)
    if not _MONEY.search(sentence) or not named & {t.rstrip("s") for t in _tokens(sentence)}:
        return False
    first, *rest = re.split(r"[,;|]", sentence)
    plain = _FOR_ITS_VISITORS.sub("for visitors", sentence)
    if not named & {t.rstrip("s") for t in _tokens(plain)} and _only_for_extras(plain):
        return False  # "parking for tour visitors: $5"
    if "free" not in _tokens(first) or _MONEY.search(first):
        return True
    for part in rest:
        others = {m[0].rstrip("s") for m in _SOLD.finditer(part)}
        other = _only_for_extras(part) or (others and not others & named)
        if _MONEY.search(part) and not other:
            return True
    return False


def _is_row_of(extra: str, line: str) -> bool:
    """ "Cars $15" under "Parking", and nothing in it that may be the price of getting in."""
    heading = _EXTRA_HEADING.fullmatch(extra)
    named = _VEHICLES.sub(" ", line) if heading and heading["cars"] else line
    return (
        _MONEY.search(line) is not None
        and len(_SENTENCE.findall(line)) == 1
        and not _GETS_IN.search(named)
        and not _LETS_IN.search(named)
        and not _people(_tokens(named))
    )


def _usual_price_to_get_in(sentence: str, words: set[str]) -> bool:
    """ "Standard rates apply", but not "guided tours are available at standard rates"."""
    if _NO_USUAL_PRICE.fullmatch(sentence):
        return False
    usual = _USUAL_PRICE.search(sentence)
    if not usual:
        return False
    other = _USUAL_FOR_OTHERS.match(sentence)
    rest = _USUAL_PRICE.sub(" ", sentence).replace("daily", " ")
    return (
        other is None
        or "admission" in usual[0]
        or bool(set(_tokens(other["what"])) & (words - {"general"}))
        or _GETS_IN.search(rest) is not None
    )


def prices_admission(sentence: str, words: set[str] | frozenset[str], label: str = "") -> bool:
    """Some amount in it is what getting in costs. `label` heads a line that is only an amount."""
    sentence = _ZERO.sub(" ", sentence.replace("car park", "parking"))
    if _NO_SUCH_CHARGE.fullmatch(sentence):
        return False
    sentence = _OWES_NOTHING.sub(" ", sentence)
    if not _AMOUNT.search(sentence) or _FOR_SALE.fullmatch(sentence):
        return False
    donation = _owes(sentence) and set(_tokens(sentence)) & _DONATION
    if _MUST_PAY.search(sentence) or donation:
        return True
    if set(_tokens(f"{label} {sentence}")) & (_EXTRAS | _DONATION):
        return not _only_for_extras(f"{label} {sentence}")
    by_audience = False  # "planetarium: adults $8, children $6" are both for the planetarium
    before = ""
    for cell in re.split(r"[|;/\u00b7\u2022]", f"{label} {sentence}"):
        # "Harbor film | $6": the label is the cell before, unless that has its own amount.
        alone = not re.search(r"[a-z]", _AMOUNT.sub(" ", cell)) and not _AMOUNT.search(before)
        row, before = (f"{before} {cell}" if alone else cell), cell
        by_audience = by_audience and ":" not in row and not _GETS_IN_BY_NAME.search(row)
        for item in _ITEM_END.split(row):
            if not _AMOUNT.search(item):
                continue
            sold = _is_sold(item, words)
            if not sold and not (by_audience and _people(_tokens(item))):
                return True
            by_audience = by_audience or bool(_people(_tokens(item)))
    return False


def _only_an_audience(line: str) -> bool:
    """ "Adults $5", "Children (3-12): $3": a row that doesn't say what the price is of."""
    left = _tokens(_AMOUNT.sub(" ", line))
    return bool(_people(left)) and all(t in AUDIENCE or not t.isalpha() for t in left)


def _is_sold(item: str, words: set[str] | frozenset[str]) -> bool:
    """The amount in this piece buys something other than getting in."""
    text = _TICKET_TO.sub(lambda m: m["what"], _COUNTED.sub(" person ", item))
    # A tour of the place itself is the way in: "mansion tours: $18" at the Greer Mansion.
    if re.search(r"(?:\+|&|\b(?:and|with|plus|includ\w+)) ?(?:\w+ )?(?:admission|entry)\b", text):
        return False
    itself = {m[1] for m in re.finditer(r"\b(\w+) tours?\b", text)} | {
        m[1] for m in re.finditer(r"\btours? of the (\w+)", text)
    }
    if itself & (words - {"general"}):
        return False
    # Two prices that far apart in one piece are not both the first thing's.
    amounts = list(_AMOUNT.finditer(text))
    if any(b.start() - a.end() > 80 for a, b in pairwise(amounts)):
        return False
    amount = amounts[0] if amounts else None
    if amount and _FOR_A_TOUR.fullmatch(text, amount.end()):
        whose = _tokens(text[: amount.start()])
        if whose and all(t in AUDIENCE for t in whose):
            return True  # "adults $10 for a guided tour"
    # What is named first is what is for sale: "tour: adults $8", but "visitors $18, tours
    # included". The place's own parts are the place: "garden: $9" at Woolford Abbey Gardens.
    sold = next((m.start() for m in _SOLD.finditer(text) if m[0] not in words), None)
    enters = next((m.start() for m in _GETS_IN.finditer(text)), None)
    if sold is not None and (enters is None or sold < enters):
        return True
    if enters is not None or any(len(w) > 3 and w in text for w in words - _NEUTRAL - _ADMISSION):
        return False
    # "Wristband $12", "a $10 surcharge": nobody says what for, so it may be for getting in.
    return False


def _surroundings(document: str, start: int, end: int) -> str:
    """The quoted lines, the two before and what follows, without a table of opening hours."""
    first = document.rfind("\n", 0, start) + 1
    last = document.find("\n", end)
    last = len(document) if last < 0 else last
    before = [line for line in document[:first].split("\n")[-12:] if line.strip()]
    rows = [line for line in before if _DAY_ROW.fullmatch(line)]
    if len(rows) >= 4:
        before = [line for line in before if line not in rows]
    before = before[-2:]
    after: list[str] = []
    for line in (raw for raw in document[last:].split("\n") if raw.strip()):
        # The next two lines, then every line that goes on with them: "for all visitors".
        ours = re.match(r"Page (?:address|title): |https?://", line)
        if ours or (len(after) >= 2 and not _CONTINUES.match(line)):
            break
        if not _URL.fullmatch(line.strip()):
            after.append(line)
    return "\n".join([*before, document[first:last], *after])


def _heads_a_limit(line: str) -> bool:
    """A short heading that limits what follows it: "On Sundays", "Members"."""
    tokens = _tokens(line.lower())
    limited = _LIMITS.search(line.lower()) or any(t in AUDIENCE for t in tokens)
    return len(tokens) <= 4 and bool(limited) and not _MONEY.search(line)


def _limits_access(
    sentence: str,
    allowed: frozenset[str] | set[str],
    apart: frozenset[str] | set[str] = frozenset(),
) -> bool:
    """It says who may come in, or on what terms: "open to cardholders", "open with a pass".
    `apart` is what is sold apart from the fee: "tours are open by appointment" limits tours."""
    text = _ANYONE_ANYTIME.sub(" ", sentence)
    for match in _ACCESS.finditer(text):
        subject = _tokens(text[: match.start()].split(",")[-1])
        while subject and subject[-1] in _BE | {"only", "also", "now"}:
            subject.pop()
        if subject and subject[-1] in apart and not set(subject) & (_ADMISSION | {"and", "museum"}):
            continue
        if any(not t[0].isdigit() and t not in allowed | _WHEN for t in _tokens(match["who"])):
            return True
    return False


def _only_for_extras(sentence: str) -> bool:
    """Every amount is the price of an extra, not a price that comes with one: "parking is $15",
    not "non-members pay $25 including parking"."""
    sentence = _ITS_AUDIENCE.sub(lambda m: m["extra"] or "", _COUNTED.sub(" ", sentence))
    extras = _EXTRAS if set(_tokens(sentence)) & _NEEDED else _EXTRAS | _DONATION
    start = 0
    amounts = list(_AMOUNT.finditer(sentence))
    for n, amount in enumerate(amounts):
        parts = [part for part in sentence[start : amount.start()].split(",") if part.strip(" :")]
        before = _tokens(parts[-1]) if parts else []
        # Up to the next amount, which has its own words: "parking $5 and entry $10".
        end = amounts[n + 1].start() if n + 1 < len(amounts) else len(sentence)
        after = _tokens(re.split(r"[,.;]", sentence[amount.end() : end])[0])
        if end == len(sentence) and "free" not in after:
            if set(_tokens(_DOOR.sub(" ", " ".join(after)))) & (_ADMISSION | {"enter"}):
                return False  # "$5 parking and admission", however far apart
        start = amount.end()
        near = next((i for i, token in enumerate(after[:3]) if token in extras), None)
        follows = (
            near is not None
            and "and" not in after[:near]
            and _just_an_extra(after[: near + 2], extras)
        )
        if not follows and not _just_an_extra(before, extras):
            return False
    return True


def _just_an_extra(tokens: list[str], extras: frozenset[str]) -> bool:
    named = bool(set(tokens) & extras)
    mixed = set(tokens) & (_NOT_JUST | _ADMISSION) or _people(tokens)
    return named and not mixed and not any(token.startswith("non") for token in tokens)


def _is_hours(sentence: str) -> bool:
    """Opening hours, not a limit: "Closed on Mondays", "Tuesday - Sunday 10-5". One day with a
    time ("Fridays 5-9") may be when it is free."""
    if _people(_tokens(sentence)) or re.search(r"\b(?:only|free)\b", sentence):
        return False
    if _limits_access(sentence, _PLAIN | _BE):
        return False
    if _HOURS.match(sentence):
        return True
    return _DAY_RANGE.search(sentence) is not None and re.search(r"\d", sentence) is not None


def says_free(field: str, excerpt: str, site: str = "", title: str = "") -> bool:
    """Some sentence says it, and nothing beside it ties "free" to the fee conditionally, names
    another price for it or may limit it. `site` is the page's host and title: a museum's own
    page need not repeat its name to be talking about its own admission."""
    words = {_NUMBERS.get(w, w) for w in field.lower().split("_") if w}
    if words & _EXTRAS:
        return False
    fee = _Fee(words, site.lower(), _initials(field))
    text = _ZERO.sub(" Free ", _URL.sub(" weblink ", _MERIDIEM.sub(r"\1m", excerpt)))
    text = "\n".join(" ".join(line.split()) for line in text.split("\n"))
    text = _ONLY_NUMBERS.sub(",", _NO_SPACE.sub(" ", text))
    text = _AGE_IN_WORDS.sub(lambda m: _NUMBERS[m[0].lower()], text)
    # Again once joined: the words may be spread over two lines.
    lines = _as_free(_join_lines(_as_free(text), fee)).split("\n")
    sentences = [(n, s) for n, line in enumerate(lines) for s in _SENTENCE.findall(line)]
    verdicts = [fee.verdict(sentence) for _, sentence in sentences]
    said = [i for i, verdict in enumerate(verdicts) if verdict]
    if not said or False in verdicts:
        return False
    for i in said:
        n = sentences[i][0]
        if _FOOTNOTE.search(lines[n]) or (n and fee.under_a_heading(lines[n - 1])):
            return False
    named = min(fee.names_the_place(sentences[i][1]) for i in said)
    by_name = max(fee.names_the_place(sentences[i][1]) for i in said)
    if by_name == 0 and fee.titled_otherwise(title):
        return False
    return not any(
        fee.limited_by(sentence, named, before=i < said[0])
        for i, (_, sentence) in enumerate(sentences)
        if i not in said
    )


def _initials(field: str) -> str:
    """The Baltimore Museum of Art calls itself the BMA."""
    common = _LINKING | _ADMISSION | AUDIENCE.keys() | _NEUTRAL - {"museum", "park"}
    return "".join(w[0] for w in field.lower().split("_") if w and w not in common)


def _join_lines(text: str, fee: "_Fee") -> str:
    """One statement can span lines: a label and its cell, or a line and its condition."""
    joined: list[str] = []
    for line in (raw.strip() for raw in text.split("\n") if raw.strip()):
        previous = joined[-1] if joined else ""
        hours = _is_hours(line.lower()) or _is_hours(previous.lower())
        if previous and previous[-1] not in ".;!?" and not hours:
            label = bool(fee.items & set(_tokens(previous.lower())))
            cell = label and _FREE_START.match(line) and "free" not in previous.lower()
            if cell or _heads_a_limit(previous) or _CONTINUES.match(line):
                joined[-1] = f"{previous} {line}"
                continue
        joined.append(line)
    return "\n".join(joined).lower()


def _tokens(text: str) -> list[str]:
    found = re.findall(r"[\w$\u20ac\u00a3][\w$\u20ac\u00a3'\u2019-]*", text)
    return [re.sub(r"['\u2019]s?$", "", token) for token in found]


def _people(tokens: list[str]) -> set[str]:
    return {AUDIENCE[t] for t in tokens if t in AUDIENCE}


class _Fee:
    """Which fee a field names: what must be free, for whom, and the words that may say so."""

    def __init__(self, words: set[str], site: str, initials: str = "") -> None:
        host, *title = site.split(" ")
        # "artbma.org" is the BMA's; "submarine.org" is not, and ".org" names nobody.
        labels = host.split(".")
        name = labels[-2] if len(labels) > 1 else ""
        own_name = rf"(?:the|art|visit|my)?{re.escape(initials)}(?:museum|art)?"
        known = len(initials) >= 3 and initials not in _NO_INITIALS
        known = known and re.fullmatch(own_name, name) is not None
        if len(labels) > 1:
            site = " ".join([".".join(labels[:-1]), *title])
        self.initials = {initials} if known else set()
        if known:
            site = f"{site} {' '.join(sorted(words - _ADMISSION))}"
        self.site = site
        self.audience = {AUDIENCE[w] for w in words if w in AUDIENCE}
        self.ages = {w for w in words if w.isdigit()}
        # "under 5" is not "over 5": only the field's own comparison is harmless.
        age_words = words & _AGE_WORDS | _AGE_NEUTRAL if self.ages else frozenset()
        self.named = words - AUDIENCE.keys() - _NEUTRAL - _ADMISSION - self.ages - age_words
        # "The Park" is the place itself for smith_park, not for hyde_park_library.
        self.own = self.named | (words & _PARTS if len(words & _PARTS) == 1 else set())
        # What the statement must still name itself. A tour is not the museum that runs it.
        self.distinct = self.named - _GENERIC_NAME - _NAME_ONLY
        # A fee named only after the site it is on is the fee to get in: barnes_foundation_fee.
        address = site.split(" ")[0]
        whole = len(labels) > 1 and all(w in address for w in self.distinct)
        admission = not self.named or bool(words & _ADMISSION) or (whole and bool(self.distinct))
        people = {w for w, group in AUDIENCE.items() if group in self.audience}
        self.items = set(_ADMISSION | people) if admission else set(self.named)
        self.allowed = (
            _PLAIN | _BE | words & _PARTS | self.items | self.named | people | self.ages | age_words
        ) | self.initials
        if site:
            self.allowed |= _GENERIC_NAME
        # "battlefield" alone is this place; "art_institute" is some institute.
        here = bool(self.named) and self.named <= {"battlefield", "site", "center", "centre"}
        by_site = here or all(w in site for w in self.distinct or self.named)
        by_site = by_site and admission and not self.named & _SEPARATE
        # "Smith Playground is free": the place itself is, not something in it.
        self.itself = frozenset(self.distinct if by_site and not self.audience else ())
        self.required = self.ages | (set() if by_site else self.named)

    def names_the_place(self, sentence: str) -> int:
        """2: by its own name. 1: "the museum". 0: not at all, so it may be about an event."""
        tokens = set(_tokens(sentence))
        if (self.distinct and self.distinct <= tokens) or self.initials & tokens:
            return 2
        return int(bool(tokens & (_PARTS | _GENERIC_NAME - _LINKING)))

    def verdict(self, sentence: str) -> bool | None:
        """True: it is free. False: the fee and "free" are tied, but not plainly. None: neither."""
        if self.audience == {"child"} and not self.ages:
            sentence = _EVERY_CHILD.sub("", sentence)
        if "|" in sentence:  # a table row: a label and one value, or it is unclear whose it is
            cells = sentence.strip().strip("|").split("|")
            clauses = [" ".join(cells)] if len(cells) <= 2 else [f"{sentence} columns"]
        else:
            # A bracket or a dot between items ends a clause; a colon does unless it is a label's.
            marks = r"[\u00b7\u2022]" if self.audience else r"[()\u00b7\u2022]"
            text = re.sub(marks, ",", sentence)
            # "Free, while tickets are not sold" is a condition, and "while" would split it off.
            about = {"free"} | self.items | self.itself
            tied = about & set(_tokens(text)) or text.lstrip().startswith("while")
            for part in re.split(r"[,.;]", text) if tied else ():
                _, meanwhile, condition = part.partition("while")
                if meanwhile and {"not", "no", "never"} & set(_tokens(condition)):
                    return False
            lead, colon, rest = text.partition(":")
            if colon and "free" in rest and not self.items & set(_tokens(lead)):
                text = f"{lead},{rest}"
            clauses = [c for c in _CLAUSE.split(text) if re.search(r"\w", c)]
        found = False
        for i, clause in enumerate(clauses):
            visit = _FREE_TO_VISIT.search(clause) is not None
            tokens = _tokens(_PLAIN_PHRASES.sub(" ", _FREE_TO_VISIT.sub("free", clause)))
            itself = bool(self.itself) and self.itself <= set(tokens)
            if "free" not in tokens or not (visit or itself or self.items & set(tokens)):
                continue
            if not self._plain(tokens, visit or itself):
                if (visit or itself) and not self.items & set(tokens):
                    continue  # "feel free to visit our shop" is about something else
                return False
            asides = clauses[:i] + clauses[i + 1 :]
            if sentence.rstrip().endswith("?") or not all(map(self._harmless, asides)):
                return False
            found = True
        return True if found else None

    def priced(self, sentence: str) -> bool:
        """Another price of getting in, unless it is for people the field does not name."""
        if not _MONEY.search(sentence):
            return False
        people = _people(_tokens(sentence))
        if self.audience and people and not people & self.audience:
            return False  # what adults must pay says nothing about children
        if _owes(_PAYABLE.sub(" ", sentence)):
            return True  # "parking is $5 payable at the machine" is only about parking
        if _only_for_extras(sentence):
            return False
        words = {t for t in _tokens(sentence) if not t[0].isdigit() and t[0] not in "$\u20ac\u00a3"}
        apart = words & _SEPARATE - self.named and words <= self.allowed | _SEPARATE
        if apart and not prices_admission(sentence, self.named):
            return False
        return not self.ages or bool(self.ages & set(_tokens(sentence)))

    def limited_by(self, sentence: str, named: int = 0, before: bool = False) -> bool:
        """A sentence beside the statement that prices the same fee or may restrict it."""
        if _NO_LIMIT.fullmatch(sentence) and _DENIES.search(sentence):
            return False
        if _NO_USUAL_PRICE.fullmatch(sentence):
            return False
        if _TO_THE_SHOP.fullmatch(sentence) or _BOOK_A_TOUR.fullmatch(sentence):
            return False
        if _PAID_EXTRA.fullmatch(sentence) or _TIME_TO_ALLOW.fullmatch(sentence):
            return False
        if _WHERE_TO_ASK.fullmatch(sentence):
            return False
        if self.priced(sentence) or self._closed_to_some(sentence):
            return True
        if _is_hours(sentence) or _MONEY.search(sentence):
            return False
        # "The Gardens" heads what is free there, not at the mansion they belong to.
        parts = set(_tokens(sentence)) - {"the", "our"}
        if parts and parts <= _PARTS - self.own and named < 2:
            return True
        # "Admission is free" beside a concert is about the concert; "the Getty Center" is not.
        if _EVENTS.search(sentence) and (named == 0 or (named == 1 and before)):
            return True
        if (
            _owes(sentence)
            or _RESERVED.match(sentence)
            or _OPENS_ONCE.search(sentence)
            or _YOU_NEED.search(sentence)
        ):
            return True
        plain = _DOOR.sub(" ", _NOT_NEEDED.sub(" ", _PLAIN_PHRASES.sub(" ", sentence)))
        if _PASS_ON_SALE.fullmatch(plain):
            return False
        if _HOUSE_RULE.fullmatch(plain):
            return False
        # "For seniors." may head the statement; "bring the children" in a longer one does not.
        tokens = _tokens(plain)
        short = len(tokens) <= 6
        if short and (_LEADS.match(plain) or (not self.audience and _people(tokens))):
            return True
        return bool(_CUE.search(plain) or _DAYS.search(plain))

    def _closed_to_some(self, sentence: str) -> bool:
        return _limits_access(sentence, self.allowed, (_SEPARATE | _EXTRAS) - self.named)

    def titled_otherwise(self, title: str) -> bool:
        """The page is about something else: "Film Series | Greer Mansion". Said there without
        naming the place, "admission is free" is about that."""
        known = self.allowed | _HEADING | _GENERIC_NAME | _ADMISSION | _ASIDE | _EXTRAS | {"free"}
        known |= _TITLES
        parts = [set(_tokens(part)) for part in re.split(r"[|:\u2013\u2014]| - ", title)]
        named = [part for part in parts if self.distinct and part & self.distinct]
        if not named and len(parts) > 1:
            named = parts[-1:]  # the site's name comes last, and the field may not repeat it
        if any(part - known for part in parts if part not in named):
            return True
        # "Film Series at Greer Mansion | Greer Mansion": only the site's own name, the last one,
        # may hold words we don't know, and no event: "Greer Mansion of Philadelphia".
        left = [{t for t in part - known if not self._in_site(t)} for part in named]
        if any(left[:-1]) or any(part & _SHOWS for part in named):
            return True
        held = re.split(r"[|:\u2013\u2014]", title) if named else []
        said = [before for part in held for before in _HELD_AT.split(part)[:-1]]
        return any(t not in known and not self._in_site(t) for w in said for t in _tokens(w))

    def under_a_heading(self, line: str) -> bool:
        """What stands under a heading belongs to it, and it may name an event or, on a page
        about several places, another one."""
        heading = set(_tokens(line))
        if line[-1] in ".;!?" or "free" in heading:
            return False
        if len(heading) > 8 or _is_hours(line) or _MONEY.search(line) or heading & _EXTRAS:
            return False
        known = self.allowed | _HEADING | _GENERIC_NAME | _ADMISSION | _ASIDE
        elsewhere = heading - known
        if self.distinct and elsewhere and not heading & self.distinct:
            return True
        return any(t not in self.site for t in elsewhere if not t.isdigit())

    def _plain(self, tokens: list[str], visit: bool) -> bool:
        present = set(tokens)
        extra = present - self.allowed
        parts = extra & _PARTS
        name = {t for t in extra - parts if self._in_site(t)}
        # A part counts only inside the full name: "the Morgan Library", not "the library".
        if parts and not (name and parts <= set(_tokens(self.site))):
            return False
        if tokens.count("free") != 1 or extra - parts - name:
            return False
        if not self.required <= present or _people(tokens) - self.audience:
            return False
        at = tokens.index("free")
        before, after = tokens[:at], tokens[at + 1 :]
        while after[:1] in (["general"], ["museum"]):
            after = after[1:]
        # "free admission", or the fee first: "admission is free", "the museum is free to visit".
        if after and after[0] in self.items:
            return True
        # "Free for children 12 and under" answers for them; what is free is the line's own.
        if self.audience and not before and after[:1] == ["for"] and _people(after):
            return True
        return bool(set(before) - _BE if visit else self.items & set(before))

    def _in_site(self, token: str) -> bool:
        """Part of the institution's own name, so harmless; never a day, a group or a tour."""
        if len(token) < 3 or token not in self.site or token in AUDIENCE | _EXTRAS_OR_SEPARATE:
            return False
        return not (_LIMITS.fullmatch(token) or _CUE.fullmatch(token) or _DAYS.fullmatch(token))

    def _of_its_own(self, clause: str) -> bool:
        """It has its own verb and says nothing about who gets in, when or for how much."""
        own = _OWN_BUSINESS.fullmatch(clause)
        if not own or _ASKS.search(clause) or _MONEY.search(clause):
            return False
        # "The Greer Mansion is open", but not "whenever the mansion is open".
        known = self.allowed | _PARTS | _GENERIC_NAME | {"our", "both"}
        if not set(_tokens(own["what"] or "")) <= known:
            return False
        if set(_tokens(clause)) & (_DONATION | _EXTRAS):
            return False
        if _CUE.search(clause) or "free" in _tokens(clause) or _people(_tokens(clause)):
            return False
        if _DAYS.search(clause) and not re.search(r"\b(?:open|closed)\b", clause):
            return False
        return not self._closed_to_some(clause)

    def _harmless(self, clause: str) -> bool:
        if _owes(clause):
            return False
        clause = _NOT_NEEDED.sub(" ", _PLAIN_PHRASES.sub(" ", clause))
        if self._of_its_own(clause):
            return True
        tokens = _tokens(clause)
        words = {t for t in tokens if not t[0].isdigit() and t[0] not in "$\u20ac\u00a3"}
        if not words <= self.allowed | _ASIDE | _EXTRAS | AUDIENCE.keys():
            return False
        # "(5pm-8pm)", "(18+)": when or for whom, unless it is the age the field names.
        if not _MONEY.search(clause) and not set(re.findall(r"\d+", clause)) <= self.ages:
            return False
        if _MONEY.search(clause):
            return not self.priced(clause)
        if _people(tokens) - self.audience:
            return False
        waived = bool(words & {"not", "no"})
        if waived or not words & _NEEDED:
            return waived == bool(words & _NEEDED)
        return bool(words & {"reservation", "reservations"})  # free, but book ahead
