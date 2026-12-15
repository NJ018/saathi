"""How 20 Questions reads words, with plain rules and no model.

- `judge` compares a guess with the secret's name and its verified aliases.
- `same_question` tells when a question repeats an earlier one, by its words or by the fact it asks about.
- `names_a_thing` tells when a question is really a guess ("Kya ye fridge hai?").
- `read` maps a question to one fact a mystery records ("Does it need electricity?" -> `electric`), so a
  companion hosting from the bank can answer it without a model.

All of it is pattern matching: it catches the usual wordings in English, Hinglish and Hindi, not every
possible one. Anything it can't read with confidence is left to the caller (a model, or the user).
"""
import re
import unicodedata
from difflib import SequenceMatcher

ANSWERS = ("yes", "no", "sometimes", "unknown")
SOMETIMES = "sometimes"

# --- Plain text ------------------------------------------------------------------------------------


def plain(text: str) -> str:
    """Case-folded words, with punctuation and extra spaces gone. Devanagari is kept as it is."""
    text = unicodedata.normalize("NFKC", text or "").casefold().replace("&", " and ")
    kept = "".join(char if unicodedata.category(char)[0] in "LMN" else " " for char in text)
    return " ".join(kept.split())


LEAD = re.compile(r"^(?:(?:my|mera|meri|our|hamara)\s+)?(?:final\s+)?(?:guess|answer|jawab|jawaab)\s+(?:is\s+|hai\s+)?"
                  r"|^(?:is it|is this|it is|it s|its|could it be|can it be|maybe|shayad|kya (?:ye|yeh|yah|woh|wo|vo)|"
                  r"(?:ye|yeh|yah|woh|wo|vo))\s+")
ARTICLE = re.compile(r"^(?:a|an|the|ek)\s+")
TRAIL = re.compile(r"\s+(?:hai|he|h|hain|hoga|hogi|hona|ho sakta|ho sakti|kya|na|hi|toh|right)$")


def name(text: str) -> str:
    """A guess or a name, without the words around it: "Is it a fridge?" -> "fridge"."""
    value = plain(text)
    for _ in range(3):
        stripped = TRAIL.sub("", ARTICLE.sub("", LEAD.sub("", value)))
        if stripped == value:
            break
        value = stripped
    return value


def singular(word: str) -> str:
    if len(word) > 4 and word.endswith("es") and word[-3] in "sxz":
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def same_name(a: str, b: str) -> bool:
    return bool(a) and (a == b or " ".join(map(singular, a.split())) == " ".join(map(singular, b.split())))


def names_of(answer: str, aliases: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(found for found in (name(answer), *(name(alias) for alias in aliases)) if found))


# --- Guesses ----------------------------------------------------------------------------------------

# Words a guess may add to the secret's own name and still mean the same thing: "laptop computer".
QUALIFIERS = frozenset({"computer", "machine", "device", "gadget", "wala", "wali", "game", "sport", "khel", "animal",
                        "janwar", "bird", "fruit", "vegetable", "sabzi", "film", "movie", "instrument", "character",
                        "cartoon", "biscuit", "drink", "dish", "city", "place", "river", "mountain", "the", "toy",
                        "appliance", "vehicle", "gaadi", "dessert", "sweet", "mithai", "snack", "food"})
TYPO_RATIO = .88


def judge(guess: str, names: tuple[str, ...]) -> str:
    """"correct", "typo" (one or two letters off), "partial" (shares the main word, like "tower" for "Eiffel
    Tower") or "wrong". Related things are never the same thing: "freezer" is wrong for "refrigerator"."""
    found = name(guess)
    if not found:
        return "wrong"
    if any(same_name(found, known) for known in names):
        return "correct"
    words = set(found.split())
    for known in names:
        theirs = set(known.split())
        if theirs and theirs < words and words - theirs <= QUALIFIERS:
            return "correct"
    if any(min(len(found), len(known)) >= 5 and SequenceMatcher(None, found, known).ratio() >= TYPO_RATIO
           for known in names):
        return "typo"
    if any(words & set(known.split()) - QUALIFIERS for known in names
           if any(len(word) >= 3 for word in words & set(known.split()))):
        return "partial"
    return "wrong"


def mentions(text: str, names: tuple[str, ...]) -> bool:
    """Whether `text` says one of `names` as words of its own (for a host about to give the secret away)."""
    words = f" {plain(text)} "
    singular_words = f" {' '.join(map(singular, plain(text).split()))} "
    return any(f" {known} " in words or f" {' '.join(map(singular, known.split()))} " in singular_words
               for known in names if len(known) >= 3)


# --- Questions --------------------------------------------------------------------------------------

STOP = frozenset("""a an the is it its this that does do did can could would will be are was of to in on at for with by
from as or and kya ye yeh yah woh wo vo hai hain he h ho hota hoti hote hoga hogi sakta sakti sakte se mein me main
ko ka ki ke par pe bhi toh to kuch koi aap tum hum iska iski iske isko isse use usse uska uski uske ise jo jaisa
kaisa jab""".split())
# Different words for the same idea, so a rephrased question still counts as asked.
SAME = {
    "bijli": "electricity", "electric": "electricity", "electrical": "electricity", "current": "electricity",
    "zinda": "living", "alive": "living", "jeevit": "living", "life": "living",
    "janwar": "animal", "jaanwar": "animal", "janvar": "animal", "animals": "animal", "pashu": "animal",
    "ghar": "home", "house": "home", "household": "home", "rasoi": "kitchen",
    "bada": "big", "badi": "big", "bade": "big", "large": "big", "huge": "big", "chhota": "small", "chhoti": "small",
    "little": "small", "khana": "food", "khaana": "food", "khane": "food", "edible": "food", "eat": "food",
    "paani": "water", "pani": "water", "udta": "fly", "udti": "fly", "flies": "fly", "flying": "fly",
    "pahiya": "wheel", "pahiye": "wheel", "wheels": "wheel", "insaan": "person", "insan": "person", "human": "person",
    "people": "person", "aadmi": "person", "ped": "tree", "trees": "tree", "khel": "sport", "sports": "sport",
    "meetha": "sweet", "meethi": "sweet", "mitha": "sweet", "laal": "red", "lal": "red", "hara": "green",
    "hari": "green", "peela": "yellow", "peeli": "yellow", "bharat": "india", "indian": "india", "hindustan": "india",
    "carry": "portable", "uthana": "portable", "use": "used", "uses": "used", "istemal": "used",
}
# Verbs that only carry the question: "need", "run on", "found".
CARRIERS = frozenset("""need needs needed require requires required chahiye chahie run runs chalta chalti chalte
operate operates work works found find milta milti milte rehta rehti rehte live lives living_in hai""".split())


def keywords(question: str) -> frozenset[str]:
    words = (SAME.get(word, word) for word in plain(question).split())
    return frozenset(word for word in words if word not in STOP and word not in CARRIERS)


def same_question(a: str, b: str) -> bool:
    """Whether two questions ask the same thing: the same words once fillers are gone, or the same fact."""
    left, right = keywords(a), keywords(b)
    if left and left == right:
        return True
    if left and right and len(left & right) / len(left | right) >= .75:
        return True
    found_a, found_b = read(a), read(b)
    return found_a is not None and found_a == found_b


SCAFFOLD = re.compile(r"^(?:is it|is this|is that|is the answer|could it be|can it be|would it be|is your secret|"
                      r"kya (?:ye|yeh|yah|woh|wo|vo|answer|jawab|jawaab|aapka secret|tumhara secret))\s+")
GUESS_WORDS = re.compile(r"\b(?:answer|jawab|jawaab|guess|secret)\b")


# Kinds of thing, which a question may name without guessing: "Is it a kitchen appliance?".
GENERAL = frozenset("""thing things object item appliance utensil tool machine device gadget electronic electronics food
dish snack drink animal bird insect fish reptile creature person man woman boy girl character place building city
country state vehicle sport game instrument movie film cartoon superhero hero plant fruit vegetable toy brand show
series book song famous real living kind type sort""".split())


def names_a_thing(question: str, names: frozenset[str], *, strict: bool = False) -> bool:
    """Whether a question is really a guess at one particular thing: "Is it a refrigerator?", "Kya ye fridge
    hai?", "Is the answer Mumbai?". `names` are every name the game knows, so this never depends on the secret.

    With `strict`, "Is it a/an/the X?" counts too when X is a few words that ask about no known fact and
    no kind of thing: "Is it a pressure cooker?" names a thing the bank doesn't know."""
    text = plain(question)
    found = SCAFFOLD.match(text)
    if found:
        tail = text[found.end():]
        article = bool(ARTICLE.match(tail))
        rest = TRAIL.sub("", ARTICLE.sub("", tail))
        if any(same_name(rest, known) for known in names):
            return True
        words = rest.split()
        if (strict and article and 1 <= len(words) <= 3 and not set(words) & GENERAL
                and not set(map(singular, words)) & GENERAL and read(question) is None):
            return True
    return bool(GUESS_WORDS.search(text)) and mentions(text, tuple(names))


def compound(question: str) -> bool:
    """Two things asked at once: "Is it red or green?", "Kya ye bada hai aur kitchen mein hai?"."""
    text = plain(question)
    return (question.count("?") > 1 or bool(re.search(r"\b(?:or|ya|athva|athwa)\b", text))
            or bool(re.search(r"\b(?:and|aur|or bhi)\b.*\b(?:is it|does it|can it|kya)\b", text))
            or bool(re.search(r"\b(?:hai|hain|hota|hoti)\b.*\b(?:aur|and)\b.*\b(?:hai|hain|hota|hoti)\b", text)))


# --- Reading a question as a fact --------------------------------------------------------------------

def _pattern(text: str) -> re.Pattern:
    return re.compile(text, re.I)


# fact: (pattern meaning "yes, it is", pattern meaning the opposite). Patterns must be specific: a
# question that matches two facts is left to the model.
FACTS: dict[str, tuple[str, str | None]] = {
    "living": (r"\b(?:living|alive|zinda|jeevit|jaandaar|jaandar|sajeev)\b|जीवित|ज़िंदा|जिंदा|सजीव", r"\b(?:non[- ]?living|nirjeev)\b|निर्जीव"),
    "animal": (r"\b(?:animals?|janwar|jaanwar|janvar|jaanvar|pashu)\b|जानवर|पशु", None),
    "bird": (r"\b(?:birds?|pakshi|panchhi|chidiya)\b|पक्षी|चिड़िया", None),
    "insect": (r"\b(?:insects?|keeda|kida|keede|keet)\b|कीड़ा", None),
    "person": (r"\b(?:person|human|humans|insaan|insan|vyakti|manushya)\b|इंसान|व्यक्ति|मनुष्य", None),
    "plant": (r"\b(?:plants?|paudha|paudhe)\b|पौधा", None),
    "human_made": (r"\b(?:man[- ]?made|human[- ]?made|made by (?:humans|people|man)|artificial|banaya gaya|banayi gayi|"
                   r"insaan(?:on)? ne banay[ai])\b", None),
    "natural": (r"\b(?:natural|prakritik|kudrati)\b|प्राकृतिक", None),
    "real": (r"\b(?:real|exists?|asli|sach ?much)\b|असली", r"\b(?:fictional|imaginary|kaalpanik|kalpanik|made[- ]up|pretend)\b|काल्पनिक"),
    "indian": (r"\b(?:india|indian|bharat|bhaarat|bharatiya|hindustan|hindustani|desi)\b|भारत|भारतीय", None),
    "electric": (r"\b(?:electricity|electric|electrical|bijli|plug(?:ged)? in)\b|बिजली", None),
    "screen": (r"\b(?:screen|display)\b|स्क्रीन", None),
    "edible": (r"\b(?:eat|eaten|edible|eatable|kha sakt\w*|khaa sakt\w*|khate|khaate|khaya jata|khaya ja)\b", None),
    "drink": (r"\b(?:drink|drinks|drinkable|pee sakt\w*|pi sakt\w*|peete|pite|piya ja\w*)\b", None),
    "sweet": (r"\b(?:sweet|meetha|meethi|mitha|mithi|sugary)\b|मीठा|मीठी", None),
    "sour": (r"\b(?:sour|khatta|khatti|tangy)\b|खट्टा|खट्टी", None),
    "fried": (r"\b(?:fried|deep[- ]fried|tala hua|tali hui|talte)\b", None),
    # Not "garam karna": heating something isn't being served hot.
    "served_hot": (r"\b(?:served hot|eaten hot|garma[- ]garam|garam(?! kar))\b|गरम(?! कर)|गर्म(?! कर)", None),
    "cold": (r"\b(?:cold|thanda|thandi|thande|chilled)\b|ठंडा|ठंडी", None),
    "fruit": (r"\b(?:fruits?|phal)\b|फल", None),
    "vegetable": (r"\b(?:vegetables?|veggies?|sabzi|sabji|subzi|tarkari)\b|सब्ज़ी|सब्जी", None),
    "kitchen": (r"\b(?:kitchen|rasoi|rasoighar)\b|रसोई", None),
    "home": (r"\b(?:at home|in (?:a |the )?(?:home|house)|ghar (?:mein|me|par|pe)|households?|gharon mein|gharo me)\b|घर में", None),
    "portable": (r"\b(?:carry|carried|portable|pocket|jeb|utha sakt\w*|uthaa sakt\w*|le ja sakt\w*|haath mein)\b", None),
    "large": (r"\b(?:bigger than (?:a |an )?(?:person|human|man|adult)|larger than (?:a |an )?(?:person|human|man|adult)|"
              r"insaan se bad\w*|aadmi se bad\w*|insan se bad\w*)\b", r"\b(?:smaller than (?:a |an )?(?:person|human|man|adult)|"
              r"insaan se chhot\w*|aadmi se chhot\w*)\b"),
    "worn": (r"\b(?:wear|worn|wearable|pehen\w*|pahen\w*|pehna\w*|pahna\w*)\b|पहन", None),
    "wheels": (r"\b(?:wheels?|pahiy\w*|pahie|tyres?|tires?)\b|पहिय", None),
    "flies": (r"\b(?:fly|flies|flying|udta|udti|udte|ud sakt\w*|udd? sakt\w*|udaan)\b|उड़", None),
    "water": (r"\b(?:in (?:the )?water|underwater|on water|paani mein|pani mein|paani me|pani me|swim|swims|tair\w*)\b|पानी में|तैर", None),
    "vehicle": (r"\b(?:vehicles?|gaadi|gadi|vaahan|vahan|transport)\b|वाहन|गाड़ी", None),
    "passengers": (r"\b(?:passengers?|sawari|savari|carr(?:y|ies) people)\b|सवारी", None),
    "rails": (r"\b(?:rails?|tracks?|patri\w*|railway)\b|पटरी", None),
    "musical": (r"\b(?:music|musical|instrument|sangeet)\b|संगीत", None),
    "strings": (r"\b(?:strings?|taar|taaron|taron)\b|तार", None),
    "blown": (r"\b(?:blow|blown|phoonk\w*|phunk\w*|foonk\w*)\b|फूँक|फूंक", None),
    "percussion": (r"\b(?:percussion|drum|drums|beat it|hit it|struck|bajaate? (?:hain )?(?:haath|maar))\b", None),
    "keys": (r"\b(?:keys|keyboard)\b", None),
    "male": (r"\b(?:male|man(?![- ]?made)|boy|ladka|purush|mard)\b|पुरुष|लड़का", None),
    "female": (r"\b(?:female|woman|girl|lady|ladki|aurat|mahila|stree)\b|लड़की|औरत|महिला", None),
    "athlete": (r"\b(?:athlete|sportsperson|sportsman|sportswoman|khiladi|cricketer|footballer)\b|खिलाड़ी", None),
    "actor": (r"\b(?:actor|actress|film star|movie star|abhineta|abhinetri)\b|अभिनेता|अभिनेत्री", None),
    "singer": (r"\b(?:singer|gayak|gaayak|gaayika|gayika)\b|गायक|गायिका", None),
    "scientist": (r"\b(?:scientist|vaigyanik)\b|वैज्ञानिक", None),
    "leader": (r"\b(?:leader|politician|president|prime minister|neta|freedom fighter)\b|नेता", None),
    "writer": (r"\b(?:writer|author|poet|lekhak|kavi)\b|लेखक|कवि", None),
    "villain": (r"\b(?:villain|bad guy|baddie|evil|khalnayak)\b|खलनायक|विलेन", None),
    "superhero": (r"\b(?:superhero|super hero|superpowers?|super powers?)\b|सुपरहीरो", None),
    "magic": (r"\b(?:magic|magical|jaadu|jadu|jaadui|jadui)\b|जादू", None),
    "animated": (r"\b(?:animated|animation|cartoon)\b|कार्टून", None),
    "robot": (r"\b(?:robot|robotic)\b|रोबोट", None),
    "child": (r"\b(?:child|kid|bachcha|bachha|baccha|bachchi)\b|बच्चा", None),
    "before_2000": (r"\b(?:before (?:the year )?2000|pre[- ]2000|2000 se pehle|nineties|eighties|seventies)\b", None),
    "romance": (r"\b(?:romance|romantic|love story)\b", None),
    "true_story": (r"\b(?:true story|real story|real events|based on (?:a )?(?:true|real)|sachchi kahani|sacchi kahani)\b", None),
    "sport": (r"\b(?:sports?|khel)\b|खेल", None),
    "team": (r"\b(?:teams?|team sport)\b|टीम", None),
    "ball": (r"\b(?:balls?|gend)\b|गेंद", None),
    "bat": (r"\b(?:bat|balla)\b|बल्ला", None),
    "racket": (r"\b(?:racket|racquet)\b|रैकेट", None),
    "board_game": (r"\b(?:board ?game|board)\b", None),
    "stick": (r"\b(?:stick|danda)\b|डंडा", None),
    "indoor": (r"\b(?:indoors?|inside (?:a )?(?:room|building|house))\b", r"\b(?:outdoors?|outside)\b"),
    "toy": (r"\b(?:toys?|khilona|khilone)\b|खिलौना", None),
    "farm": (r"\b(?:farms?|farming|kheti|khet)\b|खेत|खेती", None),
    "monument": (r"\b(?:monument|memorial|smarak)\b|स्मारक", None),
    "mountain": (r"\b(?:mountains?|parvat|pahad|pahaad)\b|पहाड़|पर्वत", None),
    "beach": (r"\b(?:beach|beaches|coast)\b", None),
    "city": (r"\b(?:city|cities|shahar|shehar)\b|शहर", None),
    "river": (r"\b(?:river|nadi)\b|नदी", None),
    "desert": (r"\b(?:desert|registan)\b|रेगिस्तान", None),
    "statue": (r"\b(?:statue|murti|moorti)\b|मूर्ति", None),
    "place": (r"\b(?:a place|jagah|location)\b|जगह", None),
    "movie": (r"^(?:is it|kya (?:ye|yeh|woh|wo)) (?:a |ek )?(?:movie|film)\b", None),
    "from_movie": (r"\b(?:from a (?:movie|film)|in a (?:movie|film)|(?:movie|film) (?:ka|ki|ke|se|mein|me)|(?:movie|film) character)\b", None),
    "grows_on_tree": (r"\b(?:grows? on (?:a )?trees?|ped par|ped pe|tree par|tree pe)\b", None),
    "underground": (r"\b(?:underground|under the ground|zameen ke (?:andar|neeche)|mitti (?:mein|ke andar))\b", None),
    "red": (r"\b(?:red|laal|lal)\b|लाल", None),
    "green": (r"\b(?:green|hara|hari)\b|हरा|हरी", None),
    "yellow": (r"\b(?:yellow|peela|peeli|pila|pili)\b|पीला|पीली", None),
    "metal": (r"\b(?:metal|metallic|steel|lohe|loha|dhatu)\b|धातु", None),
    "glass": (r"\b(?:glass|kaanch|kanch)\b|काँच|कांच", None),
    "sharp": (r"\b(?:sharp|dhaardaar|dhardar)\b|धारदार", None),
    "soft": (r"\b(?:soft|naram|mulayam)\b|नरम|मुलायम", None),
    "stores_food": (r"\b(?:stores? food|keeps? food|preserves? food|food (?:fresh|preserve\w*)|khana (?:rakh|store|preserve)|"
                    r"(?:food|khana|khaana|khane|drinks?|liquids?|doodh|milk)(?: \w+){0,2} (?:store|stored|storing|rakh\w*|preserve\w*)|"
                    r"(?:store|storing|rakh\w*|preserve\w*)(?: \w+){0,2} (?:food|khana|khaana|khane|drinks?|liquids?|doodh|milk))\b", None),
    "used_daily": (r"\b(?:every ?day|daily|regularly|roz|rozana|har din)\b|रोज़|रोज", None),
    "sound": (r"\b(?:sounds?|noise|awaaz|aawaz|awaz)\b|आवाज़", None),
    "pet": (r"\b(?:pets?|paaltu|paltu)\b|पालतू", None),
    "wild": (r"\b(?:wild|jungle|jangal|jangli|forest)\b|जंगल|जंगली", None),
    "four_legs": (r"\b(?:four legs|4 legs|chaar pair|char pair|chaar taang|four[- ]legged)\b|चार पैर", None),
    "wings": (r"\b(?:wings?|pankh)\b|पंख", None),
    "fire": (r"\b(?:fire|aag|flames?)\b|आग", None),
    "horn": (r"\b(?:horns?|seeng)\b|सींग", None),
    "lamp": (r"\b(?:lamp|chirag)\b|चिराग", None),
    "snow": (r"\b(?:snow|snowy|baraf|barf)\b|बर्फ", None),
    "dice": (r"\b(?:dice|paasa|pasa)\b|पासा", None),
    "paper": (r"\b(?:paper|kaagaz|kagaz)\b|कागज़", None),
    "comic": (r"\b(?:comic|comics)\b|कॉमिक", None),
    "rice": (r"\b(?:rice|chawal|chaawal)\b|चावल", None),
    "vegetarian": (r"\b(?:vegetarian|veg|shakahari)\b|शाकाहारी", r"\b(?:non[- ]?veg\w*|maansahari)\b"),
    "dessert": (r"\b(?:dessert|mithai)\b|मिठाई", None),
    "street_food": (r"\b(?:street food|chaat)\b", None),
    "outdoor": (r"\b(?:played outside|played outdoors|bahar khel\w*|maidan|maidaan)\b|मैदान", None),
    "about_animals": (r"\b(?:about animals|animals in it)\b", None),
}
# A specific fact wins over a broad one it contains: "Is it from a movie?" is about `from_movie`, not `movie`.
NARROWER = {"from_movie": {"movie"}, "about_animals": {"animal"}, "grows_on_tree": {"plant"}, "board_game": {"sport"},
            "stores_food": {"edible"}, "four_legs": {"animal"}, "street_food": {"edible"}, "outdoor": {"sport"},
            "indoor": {"sport"}, "dessert": {"sweet"}, "human_made": {"person"}, "large": {"person"},
            "athlete": {"sport"}}
COMPILED = {fact: (_pattern(yes), _pattern(no) if no else None) for fact, (yes, no) in FACTS.items()}
# "Is it mainly...", "sirf...": a fact says whether something is so, not whether it's the main thing about it.
QUALIFIED = re.compile(r"\b(?:main (?:use|purpose|kaam)|primar\w*|mainly|mostly|zyada ?tar|only|sirf|keval|exclusively)\b")
NEGATION = re.compile(r"\b(?:not|never|no|nahi|nahin|nhi|na|isn t|isnt|doesn t|doesnt|don t|dont|can t|cant|cannot|without|"
                      r"bina)\b|नहीं|नही")


def read(question: str) -> tuple[str, bool] | None:
    """(fact, polarity) when the question plainly asks about one fact; polarity False means it asks the
    opposite ("Is it fictional?" asks about `real`). None for anything less clear, including negated or
    compound questions."""
    text = plain(question)
    if not text or NEGATION.search(text) or QUALIFIED.search(text) or compound(question):
        return None
    found: dict[str, bool] = {}
    for fact, (yes, no) in COMPILED.items():
        if yes.search(text):
            found[fact] = True
        elif no and no.search(text):
            found[fact] = False
    for fact in list(found):
        for broad in NARROWER.get(fact, ()):
            found.pop(broad, None)
    if len(found) != 1:
        return None
    return next(iter(found.items()))


def answer_from(facts: dict, reading: tuple[str, bool] | None) -> str | None:
    """yes, no or sometimes from a mystery's recorded facts, or None when the fact isn't recorded."""
    if reading is None:
        return None
    fact, polarity = reading
    value = facts.get(fact)
    if value == SOMETIMES:
        return SOMETIMES
    if not isinstance(value, bool):
        return None
    return "yes" if value == polarity else "no"


# --- Checking a question or a guess -----------------------------------------------------------------

QUESTION_CHARS, GUESS_CHARS = 200, 60


def question_problem(question: object, asked: list[tuple[str, str]], names: frozenset[str], guessing: bool) -> str:
    """Why a companion's question can't be accepted, or "". `asked` holds earlier (question, answer) pairs."""
    if not isinstance(question, str) or not question.strip():
        return "Put your one question in question"
    text = question.strip()
    if len(text) > QUESTION_CHARS:
        return "Keep the question short: one clear question"
    if compound(text):
        # Said plainly, because "one thing" alone didn't stop the model keeping its "ya" on the retry.
        return ('Ask about one thing only: take out "or" ("ya", "aur") and the second option, even if the two '
                "mean nearly the same, and ask about just one of them")
    for earlier, answer in asked:
        if same_question(text, earlier) and answer in ("yes", "no"):
            return f"That was already asked and answered ({answer}): ask something new"
    if names_a_thing(text, names, strict=True):
        if guessing:
            return "That question names one particular answer: if you think you know, make it your final guess instead"
        return ("Guessing isn't open yet, so don't name a particular answer in a question: ask about a characteristic "
                "that tells the remaining possibilities apart")
    return ""


EARLY_GUESS = re.compile(r"\b(?:final guess|my guess|mera guess|meri guess|i guess it s|i guess its|it must be|"
                         r"it has to be|pakka (?:ye|yeh)|answer is|jawab hai|jawaab hai)\b")


def reveals_guess(text: str, names: frozenset[str]) -> bool:
    """Whether a line announces a final answer: "My guess is a fridge", "It must be Mumbai"."""
    plain_text = plain(text)
    return bool(EARLY_GUESS.search(plain_text)) or (bool(GUESS_WORDS.search(plain_text)) and mentions(text, tuple(names)))


def guess_problem(guess: object, guessed: list[str]) -> str:
    """Why a companion's guess can't be accepted, or ""."""
    if not isinstance(guess, str) or not guess.strip():
        return "Put your one final guess in guess"
    if len(guess.strip()) > GUESS_CHARS or len(plain(guess).split()) > 6:
        return "A guess is just the name of the thing, in a few words"
    if any(same_name(name(guess), name(earlier)) for earlier in guessed):
        return "That was already guessed and it was wrong: guess something else, or ask a question"
    return ""
