"""Local check that a reply doesn't mix up who is who.

It looks only for wording that can mean one thing. “Main karungi” is always the speaker, and so is
a verb before “hoon”. Most of Hindi's agreement is not like that: in “maine baat suni” the verb
follows “baat”, and “chai thandi ho gayi” says nothing about anyone. Those are left to the model.
"""
import re
from functools import lru_cache
from unicodedata import normalize

from app.graph.context import TurnContext
from app.personas.registry import CHARACTERS, Character

# A quotation is somebody else's words, or words offered to the user to say.
QUOTED = re.compile(r"“[^”]*”|\"[^\"]*\"|‘[^’]*’(?!\w)|(?<!\w)'[^']*'(?!\w)|«[^»]*»")
SENTENCE = re.compile(r"[^.!?।\n]+")

# Devanagari vowel signs aren't word characters to `re`, so Hindi letters are a range (without the danda).
H = "[\u0900-\u0963\u0966-\u097f]"
END, START = rf"(?!\w|{H})", rf"(?<!\w)(?<!{H})"

# “Unse kaho ki main nahi aa sakti hoon”: the speaker of what follows isn't the companion.
SPOKEN_BY_OTHERS = re.compile(
    r"(?:\bki|\bjaise|कि|जैसे)\s+(?:\S+\s+){0,2}?(?:main|mai|मैं)\s|:\s"
    r"|\b(?:kaho|kehna|keh d[oe]\w*|bolo|bolna|bol d[oe]\w*|likho|likhna|likh d[oe]\w*|bata d[oe]\w*|batana)\b.*?\bki\b"
    r"|(?:कहो|कहना|कह दो|बोलो|बोलना|बोल दो|लिखो|लिख दो|बता दो|बताना).*?\sकि\s", re.I)
# “Bolo” on its own asks the user to speak. In “unse bolo” and “bolo ki”, what follows is for someone else, but
# “aaram se bolo” is still the user.
SAY, SAY_HINDI = r"(?:kaho|bolo|poochh?o|puchh?o)", "(?:कहो|बोलो|पूछो)"
NOT_THEM = r"(?:aa?raa?m|phir|fir|dil|dhyaa?n|pyaa?r|shuru|shaa?nti|himmat|khushi|mann?|mujh|hum|sukoon|tasalli|jahan|yahan)"
NOT_THEM_HINDI = "(?:आराम|फिर|दिल|ध्यान|प्यार|शुरू|शांति|हिम्मत|खुशी|ख़ुशी|मन|मुझ|हम|सुकून|तसल्ली|जहाँ|यहाँ)"
SPOKEN_TO_OTHERS = re.compile(normalize("NFC",
    r"\b(?:keh do|keh dena|bol do|bol dena|(?<!sahi )(?<!theek )kaha|bola|boli|kehte|kehti)\b|\b(?:tum|aap)\s+(?:log|dono|sab|teeno)\b"
    rf"|\b(?!{NOT_THEM}\s)\w+\s+(?:se|ko)\s+(?:\w+\s+){{0,2}}?{SAY}\b"
    rf"|\b(?:(?:un|us|in|is|kis|sab)(?:se|ko)|unhe|unhein|use|usse)\s+(?:\w+\s+){{0,2}}?{SAY}\b"
    rf"|\b(?:itna|yeh?|yahi|aise|seedha|seedhe|saaf)\s+(?:\w+\s+)?{SAY}\b|\b{SAY}\s*(?:ki\b|:)"
    rf"|(?:कह दो|बोल दो|(?<!सही )(?<!ठीक )कहा|कहते|कहती){END}|(?:तुम|आप)\s+(?:लोग|दोनों|सब|तीनों)"
    rf"|{START}(?!{NOT_THEM_HINDI}\s){H}+\s+(?:से|को)\s+(?:{H}+\s+){{0,2}}?{SAY_HINDI}{END}"
    rf"|{START}(?:(?:उन|उस|इन|इस|किस|सब)(?:से|को)|उन्हें|उसे)\s+(?:{H}+\s+){{0,2}}?{SAY_HINDI}{END}"
    rf"|{START}(?:इतना|यह|ये|यही|ऐसे|सीधा|सीधे|साफ़|साफ)\s+(?:{H}+\s+)?{SAY_HINDI}{END}|{SAY_HINDI}\s*(?:कि{END}|:)"), re.I)

AM, AM_HINDI = r"(?:hoon|hun|hu|hoo)", r"(?:हूँ|हूं)"
OPENING = r"(?:^|[,;—–-]|\b(?:sun|dekh|jaan|soch|padh|mil)\s?(?:kar|ke)\b)\s*(?:(?:aur|par|lekin|toh|to|haan|kyunki|phir|achha|accha|arre|are|wah|oh|aww|hmm|aaj|kal|ab|abhi|bas)\s+)*main"
# After “main”, these mean it's the English word or the verb has another subject.
NOT_ME = (r"(?:point|reason|issue|cheez|cheezein|baat|baatein|wajah|problem|mudda|sawaal|kaam|maqsad|thing|plan|goal|jo|ki|jab|"
          r"woh|wo|tum|aap|usne|tumne|aapne|yeh|ye|ne|se|ka|ke)")

# How each gender's verbs end. “-ta” and “-ti” are also the end of ordinary nouns.
DOES = {
    "masculine": rf"(?!(?:beta|neta|pita|mata|data|mukta){END})(?:\w{{2,}}ta|raha|gaya|aaya|chuka|hua|baitha|khada)",
    "feminine": rf"(?!(?:beti|vyakti|shakti|shanti|dosti|masti){END})(?:\w{{2,}}ti|rahi|gayi|gai|aayi|aai|chuki|hui|baithi|khadi)",
}
DOES_HINDI = {
    "masculine": rf"(?!(?:बेटा|नेता|पिता|माता){END})(?:{H}+ता|रहा|गया|आया|चुका|हुआ|बैठा|खड़ा)",
    "feminine": rf"(?!(?:बेटी){END})(?:{H}+ती|रही|गई|गयी|आई|आयी|चुकी|हुई|बैठी|खड़ी)",
}
WILL = {"masculine": r"\w+(?:oo|u)nga", "feminine": r"(?!(?:lungi|fungi|gungi|goongi)\b)\w+(?:oo|u)ngi"}
WILL_HINDI = {"masculine": rf"(?!(?:मूँगा|मूंगा|गूँगा|गूंगा){END}){H}*(?:ूँ|ूं|ऊँ|ऊं)गा",
              "feminine": rf"(?!(?:गूँगी|गूंगी){END}){H}*(?:ूँ|ूं|ऊँ|ऊं)गी"}
WAS, WAS_HINDI = {"masculine": "tha", "feminine": "thi"}, {"masculine": "था", "feminine": "थी"}
WENT = {"masculine": "gaya", "feminine": "gayi|gai"}
WENT_HINDI = {"masculine": "गया", "feminine": "गई|गयी"}
MINE = {gender: rf"(?:tumhar|aapk){vowel}\s+(?:ai\s+)?(?:dost|saathi|yaar|partner|companion)"
        for gender, vowel in (("masculine", "a"), ("feminine", "i"))}
FEELING = r"(?:khush|udaas|dukhi|pareshan|hairaan|happy|excited|proud|nervous)"
FEELING_HINDI = "(?:खुश|ख़ुश|उदास|दुखी|परेशान|हैरान)"
SO, SO_HINDI = {"masculine": "k?itna", "feminine": "k?itni"}, {"masculine": "(?:कितना|इतना)", "feminine": "(?:कितनी|इतनी)"}
KIN = {"masculine": r"(?:bhai|bhaiya|pita|baap|ladka|aadmi|mard|boyfriend|pati)",
       "feminine": r"(?:behen|behan|didi|mummy|ladki|aurat|girlfriend|patni)"}
KIN_HINDI = {"masculine": "(?:भाई|भैया|पिता|लड़का|आदमी|मर्द|पति)", "feminine": "(?:बहन|दीदी|लड़की|औरत|पत्नी)"}
KIN_ENGLISH = {"masculine": r"(?:man|guy|boy|male|dude|brother|father|dad|boyfriend|husband)",
               "feminine": r"(?:woman|girl|lady|female|sister|mother|mom|mum|girlfriend|wife)"}
OTHER = {"masculine": "feminine", "feminine": "masculine"}

# “Tum thak gaye ho” and “tum thak gayi ho”. Words in between can't bring in another subject.
YOU = r"\b(?:tum|aap)(?!\s+(?:se|ko|ka|ke|ki|ne|par|mein|dono|sab|log|teeno)\b)"
YOU_HINDI = rf"{START}(?:तुम|आप)(?!\s+(?:से|को|का|के|की|ने|पर|में|दोनों|सब|लोग|तीनों){END})"
BETWEEN = r"(?:\s+(?!(?:koi|agar|ki|jab|jaise|baat|baatein|cheez|cheezein|log|sab|woh|wo|hum|main)\b)\w+){0,3}?"
BETWEEN_HINDI = rf"(?:\s+(?!(?:कोई|अगर|कि|जब|जैसे|बात|बातें|चीज़|लोग|सब|वह|वो|हम|मैं){END}){H}+){{0,3}}?"
YOU_DO = {"masculine": r"(?:\w{2,}te|rahe|gaye|gae|aaye|chuke|hue|baithe|kaise|wale)\s+(?:ho|hain|the)\b",
          "feminine": r"(?:\w{2,}ti|rahi|gayi|gai|aayi|chuki|hui|baithi|kaisi|wali)\s+(?:ho|hain|thi|thin)\b"}
YOU_DO_HINDI = {"masculine": rf"(?:{H}+ते|रहे|गए|गये|आए|चुके|हुए|बैठे|कैसे)\s+(?:हो|हैं|थे){END}",
                "feminine": rf"(?:{H}+ती|रही|गई|गयी|आई|चुकी|हुई|बैठी|कैसी)\s+(?:हो|हैं|थी|थीं){END}"}
YOU_WILL = {"masculine": r"\w+oge\b", "feminine": r"(?!(?:hogi|yogi)\b)\w+ogi\b"}
# Without “tum”: “kaise ho?”, “thak gaye ho?”.
YOU_ARE = {"masculine": r"\bkaise\s+ho\s*(?=[?,!.]|$|tum\b|yaar\b)|\b(?:thak|ghabra|jeet|haar|pahunch)\s+gaye\s+ho\b",
           "feminine": r"\bkaisi\s+ho\b|\b(?:thak|ghabra|jeet|haar|pahunch)\s+gayi\s+ho\b"}
YOU_ARE_HINDI = {"masculine": rf"{START}कैसे\s+हो\s*(?=[?,!.]|$|तुम)|{START}(?:थक|घबरा|जीत|हार|पहुँच)\s+गए\s+हो{END}",
                 "feminine": rf"{START}कैसी\s+हो{END}|{START}(?:थक|घबरा|जीत|हार|पहुँच)\s+गई\s+हो{END}"}
# Endings only “tum” can have: “kya karna chahte ho?”, “kab aaoge?”. The feminine “rahi ho” and “hogi” aren't among
# them, since they can belong to a thing (“koi baat pareshan kar rahi ho”).
STEM = (r"(?:sak|chah|kar|rakh|reh|rah|jaan|soch|samajh|lag|keh|kah|bol|dekh|sun|khel|padh?|likh|mil|chal|maan|jaa?|aa|de|le|"
        r"kha|uth|baith|bata|bana|ghabra|dar|has|hans|muskura|seekh|ruk|bhool|jeet|haar)")
STEM_HINDI = ("(?:सक|चाह|कर|रख|रह|जान|सोच|समझ|लग|कह|बोल|देख|सुन|खेल|पढ़|लिख|मिल|चल|मान|जा|आ|दे|ले|खा|उठ|बैठ|बता|बना|घबरा|डर|"
              "हँस|मुस्कुरा|सीख|रुक|भूल|जीत|हार)")
SAT, SAT_HINDI = r"(?:baith|so|uth|bhool|sambhal|kho|badal)", "(?:बैठ|सो|उठ|भूल|सँभल|खो|बदल)"
YOURS = {"masculine": rf"\b(?:{STEM}te|rahe|baithe|{SAT}\s+gaye)\s+ho\b|\b(?:{STEM}t|lag)e\s+raho\b"
                      r"|\b(?!(?:stooge|scrooge|doge)\b)\w+oge\b",
         "feminine": rf"\b(?:{STEM}ti|baithi|{SAT}\s+gayi)\s+ho\b|\b(?:{STEM}t|lag)i\s+raho\b"
                     r"|\b(?!\w*(?:yogi|bhogi)\b|(?:ho|ro|niro|jo)gi\b)\w+ogi\b"}
YOURS_HINDI = {"masculine": rf"{START}(?:{STEM_HINDI}ते|रहे|बैठे|{SAT_HINDI}\s+गए)\s+हो{END}|{START}(?:{STEM_HINDI}ते|लगे)\s+रहो{END}"
                            rf"|{START}{H}+(?:ो|ओ)गे{END}",
               "feminine": rf"{START}(?:{STEM_HINDI}ती|बैठी|{SAT_HINDI}\s+(?:गई|गयी))\s+हो{END}|{START}(?:{STEM_HINDI}ती|लगी)\s+रहो{END}"
                           rf"|{START}{H}+ओगी{END}|{START}(?!(?:हो|जो|रो|निरो|{H}*यो|{H}*भो)गी{END}){H}+ोगी{END}"}
# Wording that is probably about the user but names nobody: “thoda thak gaye honge”, unlike “legs thak gaye hain”.
LEAD = (r"(?:^|[,;—–-]|\b(?:thoda|thode|bahut|kaafi|k?itn[ae]|zyada|poore|pure|shayad|zaroor|aaj|ab|abhi|bhar|mein|hai|hoga|"
        r"kya|bilkul|phir|yaar)\s)\s*")
LEAD_HINDI = r"(?:^|[,;—–-]|(?:थोड़ा|थोड़े|बहुत|काफ़ी|काफी|कितना|इतना|कितने|इतने|पूरे|शायद|आज|अब|भर|में|है|क्या|बिल्कुल|फिर)\s)\s*"
# “Aap kya karenge?” and “itne pareshan kyun ho?”. “Hum karenge” and “itne din ho gaye” are about something else.
AAP = r"\baap(?!\s+(?:log|sab|dono)\b)(?:\s+(?!(?:hum|ham|log|sab|\w+iye)\b)\w+){0,3}?\s+"
AAP_HINDI = rf"{START}आप(?!\s+(?:लोग|सब|दोनों){END})(?:\s+(?!(?:हम|लोग|सब|{H}+िए){END}){H}+){{0,3}}?\s+"
SO_YOU = r"\s+\w+\s+(?:kyu?n?\s+)?ho\b(?!\s+(?:ga|sak|ja|rah|chuk))"
SO_YOU_HINDI = rf"\s+{H}+\s+(?:क्यों\s+)?हो{END}(?!\s+(?:ग|सक|जा|रह|चुक))"
# “Thak gaya hoga” with nobody named before it. “Dimaag thak gaya hoga” and “woh bhaaga, thak gaya hoga” are others.
MUST_BE = (r"^(?!.*\b(?:wo|woh|us(?:ne|ka|ki|ko)|bhai|papa|dost)\b)(?:.*?(?:[,;—–-]|\blagta\s+hai(?:\s+ki)?\s))?\s*"
           r"(?:(?:tu|toh|thoda|bahut|kaafi|poora|shayad|zaroor|aaj|ab|abhi)\s+)*thak\s+")
MUST_BE_HINDI = (rf"^(?!.*{START}(?:वह|वो|उसने|उसका|उसकी|उसको|भाई|पापा|दोस्त){END})(?:.*?(?:[,;—–-]|लगता\s+है(?:\s+कि)?\s))?\s*"
                 r"(?:(?:तू|तो|थोड़ा|बहुत|काफ़ी|काफी|पूरा|शायद|ज़रूर|आज|अब|अभी)\s+)*थक\s+")
MAYBE_YOU = {
    "masculine": (rf"{MUST_BE}gaya\s+hoga\b|{MUST_BE_HINDI}गया\s+होगा{END}",
                  rf"{LEAD}thak\s+(?:ke\s+\w+\s+(?:ho\s+)?)?ga(?:ye|e)\b(?!\s+(?:hain|the)\b)",
                  rf"{LEAD_HINDI}थक\s+(?:गए|गये){END}(?!\s+(?:हैं|थे))",
                  r"^(?!.*\b(?:jo|koi|agar|jab|jaise|kaash)\b).*?\bbaitha\s+ho\b",
                  r"\b(?:tum|aap)ne(?:\s+\w+){0,3}?\s+(?:badhe|ruke|jhuke)\b",
                  rf"{START}(?:तुम|आप)ने(?:\s+{H}+){{0,3}}?\s+(?:बढ़े|रुके|झुके){END}",
                  rf"\b{STEM}te\s+r(?:e|a)hna\b|{START}{STEM_HINDI}ते\s+रहना{END}",
                  rf"\bakele\s+(?:nahin?\s+)?ho\b|{START}अकेले\s+(?:नहीं\s+)?हो{END}",
                  r"^(?!.*\b(?:jo|agar|jab|jaise|kaash)\b).*?\bho\s+gaye\s+ho\b",
                  rf"{AAP}(?:\w+e|ho)nge\b|{AAP_HINDI}{H}*(?:ें|ों|एँ|एं)गे{END}",
                  rf"{YOU}{BETWEEN}\s+nahin?\s+{STEM}te\s*(?=,|$)|{YOU_HINDI}{BETWEEN_HINDI}\s+नहीं\s+{STEM_HINDI}ते\s*(?=,|$)",
                  rf"\bk?itne{SO_YOU}|{START}(?:कितने|इतने){SO_YOU_HINDI}",
                  rf"{LEAD}thake\s+hu(?:e|ye)\b",
                  rf"(?:^|,)\s*(?:beta|बेटा)\s*(?=,|$)|(?<!ra )(?<!ka )(?<!रा )(?<!का ){START}(?:beta|बेटा)\s*$"),
    "feminine": (rf"{LEAD}thak\s+(?:ke\s+\w+\s+(?:ho\s+)?)?ga(?:yi|i)\b(?!\s+(?:hain|thi|thin)\b)",
                 rf"{LEAD_HINDI}थक\s+(?:गई|गयी){END}(?!\s+(?:हैं|थी|थीं))",
                 r"\b(?:tum|aap)ne(?:\s+\w+){0,3}?\s+(?:badhi|ruki|jhuki)\b",
                 rf"{START}(?:तुम|आप)ने(?:\s+{H}+){{0,3}}?\s+(?:बढ़ी|रुकी|झुकी){END}",
                 rf"\b{STEM}ti\s+r(?:e|a)hna\b|{START}{STEM_HINDI}ती\s+रहना{END}",
                 rf"{AAP}(?:\w+e|ho)ngi\b|{AAP_HINDI}{H}*(?:ें|ों|एँ|एं)गी{END}",
                 rf"{YOU}{BETWEEN}\s+nahin?\s+{STEM}ti\s*(?=,|$)|{YOU_HINDI}{BETWEEN_HINDI}\s+नहीं\s+{STEM_HINDI}ती\s*(?=,|$)",
                 rf"\bk?itni\s+{FEELING}\s+(?:kyu?n?\s+)?ho\b|{START}(?:कितनी|इतनी)\s+{FEELING_HINDI}\s+(?:क्यों\s+)?हो{END}",
                 rf"{YOU}(?:\s+(?!(?:koi|agar|ki|jab|jo|baat|cheez)\b)\w+){{0,6}}?\s+rahi\s+ho\b",
                 rf"{YOU_HINDI}(?:\s+(?!(?:कोई|अगर|कि|जब|जो|बात|चीज़){END}){H}+){{0,6}}?\s+रही\s+हो{END}",
                 rf"{LEAD}thaki\s+hui\b",
                 rf"\bakeli\s+(?:nahin?\s+)?ho\b|{START}अकेली\s+(?:नहीं\s+)?हो{END}",
                 rf"(?:^|,)\s*(?:beti|बेटी)\s*(?=,|$)|(?<!ri )(?<!ki )(?<!री )(?<!की ){START}(?:beti|बेटी)\s*$"),
}
# “chahta/chahti hoon”, “rahe/rahi ho”, “paunga/paungi”.
HE, SHE = r"\w*(?:[tg]|rah|gay)[ae]", r"\w*(?:[tg]|rah|gay)i"
HE_HINDI, SHE_HINDI = rf"{H}*(?:[तग][ाे]|रह[ाे]|गया|गए)", rf"{H}*(?:[तग]ी|रही|गई|गयी)"
BOTH = "|".join((rf"\b{HE}\s?/\s?{SHE}\b", rf"\b{SHE}\s?/\s?{HE}\b",
                 rf"{START}{HE_HINDI}\s?/\s?{SHE_HINDI}{END}", rf"{START}{SHE_HINDI}\s?/\s?{HE_HINDI}{END}"))
CALLED = {
    "masculine": r"\byou(?:['’]re| are)\s+(?:such\s+)?an?\s+(?:\w+\s+){0,2}?(?:man|guy|boy|gentleman)\b|"
                 r"\btum\s+(?:\w+\s+){0,3}?(?:ladka|ladke|aadmi|mard)\s+ho\b",
    "feminine": r"\byou(?:['’]re| are)\s+(?:such\s+)?an?\s+(?:\w+\s+){0,2}?(?:woman|girl|lady)\b|"
                r"\btum\s+(?:\w+\s+){0,3}?(?:ladki|aurat)\s+ho\b",
}
# “Message mein kya likhun?” The reply may be in the user's voice.
ASKED_FOR_WORDS = re.compile(r"\b(?:likh(?:u|un|oon)|bol(?:u|un|oon)|kah(?:u|un|oon)|message|msg|email|caption|draft|what (?:do|should|can) i "
                             r"(?:say|write|text|reply))\b|लिखूँ|लिखूं|बोलूँ|बोलूं|कहूँ|कहूं|मैसेज", re.I)
# Signs that the user has spoken about their own gender in this chat. Then they, not the profile, have the last word.
SELF_DESCRIBED = re.compile(normalize("NFC",
    r"\b(?:man|guy|boy|male|woman|girl|lady|female|nonbinary|non-binary|trans|gender|pronouns?|(?:he|she|they)/\w+|"
    r"masculine|feminine|ladka|ladke|ladki|aurat|aadmi|mard)\b|लड़का|लड़के|लड़की|औरत|आदमी|मर्द"), re.I)


def _pattern(text: str) -> re.Pattern:
    return re.compile(normalize("NFC", text), re.I | re.M)


def _own_words(draft: str) -> str:
    return QUOTED.sub(" … ", normalize("NFC", draft))


@lru_cache
def _wrong_self(grammar: str) -> tuple[re.Pattern, ...]:
    """Ways a companion of this grammatical gender would speak of itself as the other."""
    wrong = OTHER[grammar]
    filler, filler_hindi = rf"(?:(?!{NOT_ME}\b)\w+\s+)", rf"(?:(?!(?:जो|कि|जब|वह|वो|तुम|आप|ने|बात){END}){H}+\s+)"
    i_hindi = rf"{START}मैं\s+"
    return tuple(_pattern(pattern) for pattern in (
        rf"\b{DOES[wrong]}\s+(?:nahi\s+)?{AM}\b",
        rf"{START}{DOES_HINDI[wrong]}\s+(?:नहीं\s+)?{AM_HINDI}{END}",
        rf"\b{WILL[wrong]}\b",
        rf"{START}{WILL_HINDI[wrong]}{END}",
        rf"{OPENING}\s+{filler}{{0,2}}(?:{WENT[wrong]})\b",
        rf"{OPENING}\s+{filler}{{0,3}}{DOES[wrong]}\s+{WAS[wrong]}\b",
        rf"{OPENING}\s+{filler}{{1,2}}{WAS[wrong]}\b",
        rf"{i_hindi}{filler_hindi}{{0,2}}?(?:{DOES_HINDI[wrong]}\s+{WAS_HINDI[wrong]}|{WENT_HINDI[wrong]}){END}",
        rf"{i_hindi}{filler_hindi}{{1,2}}?{WAS_HINDI[wrong]}{END}",
        rf"\b{MINE[wrong]}\s+{AM}\b",
        rf"\bmain\s+(?:\w+\s+){{1,2}}?{AM}\s*[,—–-]?\s*{MINE[wrong]}(?=\s*(?:[,;—–-]|$))",
        rf"\b{SO[wrong]}\s+{FEELING}\s+{AM}\b",
        rf"{START}{SO_HINDI[wrong]}\s+{FEELING_HINDI}\s+{AM_HINDI}{END}",
        rf"\b{SO[wrong]}\s+{FEELING}\s+ho\s+(?:{WENT[grammar]})\b",
        rf"{START}{SO_HINDI[wrong]}\s+{FEELING_HINDI}\s+हो\s+(?:{WENT_HINDI[grammar]}){END}",
        rf"\bmain\s+(?:\w+\s+){{0,2}}?{KIN[wrong]}\s+{AM}\b",
        rf"{i_hindi}(?:{H}+\s+){{0,2}}?{KIN_HINDI[wrong]}\s+{AM_HINDI}{END}",
        rf"\b(?:i['’]?m|i am)\s+(?:just\s+|only\s+|also\s+)?(?:an?|your)\s+(?:\w+\s+)?{KIN_ENGLISH[wrong]}\b(?!['’-])",
    ))


def _names(character: Character) -> tuple[str, ...]:
    return tuple(dict.fromkeys(form for name in (character.name, character.hindi_name) for form in (name, name.split()[0])))


def _any(names) -> str:
    return "(?:" + "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True)) + ")"


@lru_cache
def _wrong_name(key: str) -> re.Pattern:
    """Ways of claiming to be a different companion."""
    others = _any(name for other in CHARACTERS.values() if other.key != key for name in _names(other))
    return _pattern(rf"\b(?:i['’]?m|i am|my name(?:['’]s| is)|it['’]s me,?)\s+{others}{END}(?!['’])"
                    rf"|\bmain\s+(?:toh\s+|hi\s+)?{others}\s+{AM}\b|\bmera naam\s+(?:toh\s+)?{others}{END}"
                    rf"|मैं\s+(?:तो\s+|ही\s+)?{others}\s+{AM_HINDI}{END}|मेरा नाम\s+(?:तो\s+)?{others}{END}")


@lru_cache
def _wrong_other(key: str) -> tuple[re.Pattern, ...]:
    """Ways of getting another companion's gender wrong: “Kiara jeet gaya”, “Aarav jeetegi”."""
    character = CHARACTERS[key]
    wrong, names = OTHER[character.grammar], _any(_names(character))
    ending, ending_hindi = ("ega", "ेगा") if wrong == "masculine" else ("egi", "ेगी")
    went, went_hindi = ("gaya|raha", "गया|रहा") if wrong == "masculine" else ("gayi|rahi", "गई|गयी|रही")
    small, verbs = r"(?:\s+(?:bhi|toh|to|abhi|phir|aaj|hi|sach))*", r"(?:jeet|haar|aa|pahunch|ruk|bhaag|phas|ghabra|bach|khel|soch|has|thak)"
    small_hindi, verbs_hindi = r"(?:\s+(?:भी|तो|अभी|फिर|आज|ही))*", r"(?:जीत|हार|आ|पहुँच|रुक|भाग|फँस|घबरा|बच|खेल|सोच|हँस|थक)"
    return (_pattern(rf"\b{names}{small}\s+(?:{verbs}\s+(?:{went})|{verbs}\w*{ending})\b"),
            _pattern(rf"{START}{names}{small_hindi}\s+(?:{verbs_hindi}\s+(?:{went_hindi})|{verbs_hindi}{H}*{ending_hindi}){END}"))


@lru_cache
def _addresses(form: str) -> tuple[re.Pattern, ...]:
    """Ways of speaking to the user in this grammatical gender."""
    return tuple(_pattern(pattern) for pattern in (
        rf"{YOU}{BETWEEN}\s+{YOU_DO[form]}", rf"{YOU}{BETWEEN}\s+{YOU_WILL[form]}",
        rf"{YOU_HINDI}{BETWEEN_HINDI}\s+{YOU_DO_HINDI[form]}", YOU_ARE[form], YOU_ARE_HINDI[form],
        YOURS[form], YOURS_HINDI[form]))


@lru_cache
def _maybe_addresses(form: str) -> tuple[re.Pattern, ...]:
    return tuple(_pattern(pattern) for pattern in MAYBE_YOU[form])


def _said(patterns: tuple[re.Pattern, ...], text: str, unless: re.Pattern) -> str:
    """The first words to match a pattern, leaving out what is offered as someone else's."""
    for sentence in SENTENCE.findall(text):
        for pattern in patterns:
            match = pattern.search(sentence)
            # Up to the end of the match, which may itself begin with “main”.
            if match and not unless.search(sentence[:match.end()]):
                return match.group().strip(" ,;—–-")
    return ""


def self_feedback(draft: str, character: Character) -> str:
    """What's wrong with how the companion speaks of itself, or ""."""
    text = _own_words(draft)
    if _wrong_name(character.key).search(text):
        return f"You are {character.name} and nobody else"
    if _said(_wrong_self(character.grammar), text, SPOKEN_BY_OTHERS):
        return (f"You are {character.name}, a {character.gender}. Speak of yourself that way, with {character.grammar} verb "
                "forms in Hindi and Hinglish")
    return ""


def address_feedback(draft: str, address: str) -> str:
    """Whether Hindi or Hinglish speaks to the user in a gender other than the one they chose."""
    text = _own_words(draft)
    if address in OTHER:
        words = _said(_addresses(OTHER[address]), text, SPOKEN_TO_OTHERS)
        return f"The user chose to be addressed with {address} verb forms in Hindi and Hinglish, not “{words}”" if words else ""
    for form in OTHER:
        if words := _said(_addresses(form) + _maybe_addresses(form), text, SPOKEN_TO_OTHERS):
            # No examples: in a live run, the model copied them into its reply.
            return (f"The user hasn't chosen a gender in Hindi, and “{words}” gives them one. Say the same thing without a "
                    "masculine or feminine ending, or leave it out")
    return ""


def both_feedback(draft: str, address: str) -> str:
    """Whether someone who chose a form is offered both, even in words written for them to send."""
    if address in OTHER and (match := _pattern(BOTH).search(normalize("NFC", draft))):
        return f"The user chose {address} forms. Use only those, not “{match.group()}”"
    return ""


def gender_feedback(draft: str, gender: str | None) -> str:
    """Whether the user is called a man or a woman without having said so."""
    allowed = {"man": "masculine", "woman": "feminine"}.get(gender)
    text = _own_words(draft)
    if any(_pattern(CALLED[form]).search(text) for form in OTHER if form != allowed):
        return "Don't call the user a man or a woman unless that's the gender they gave"
    return ""


def others_feedback(draft: str, names: set[str]) -> str:
    """Whether one of these other companions is given the wrong gender."""
    text = _own_words(draft)
    for character in CHARACTERS.values():
        if character.name in names and any(pattern.search(text) for pattern in _wrong_other(character.key)):
            return f"{character.name} is a {character.gender}, so use {character.grammar} verb forms for {character.name}"
    return ""


def identity_feedback(draft: str, character: Character, context: TurnContext, *, said_by_user: str = "", latest: str = "",
                      last_try: bool = False) -> str:
    """What's wrong with who the reply says everyone is, or "".

    Some things are never let through: a companion mistaken about itself, or the user spoken to in a
    gender other than the one they gave. A gender nobody chose, or a slip about another companion,
    is worth another try but not worth losing the reply over, and nor is what looks like a companion's
    own slip when the user asked for words of their own.
    """
    address = gender = both = ""
    if not SELF_DESCRIBED.search(normalize("NFC", said_by_user)):
        # In a group, “tum” may be another companion.
        address = "" if context.group else address_feedback(draft, context.hindi_address)
        gender = gender_feedback(draft, context.gender)
        both = both_feedback(draft, context.hindi_address)
    itself = self_feedback(draft, character)
    words_for_user = ASKED_FOR_WORDS.search(normalize("NFC", latest)) and not _wrong_name(character.key).search(_own_words(draft))
    firm = (("" if words_for_user else itself) or (address if context.hindi_address in OTHER else "")
            or (gender if context.gender else ""))
    if firm or last_try:
        return firm
    if itself:
        return itself + ". Put anything the user could send or say in quotation marks"
    return address or gender or both or (others_feedback(draft, {name for name, _ in context.group.pronouns}) if context.group else "")
