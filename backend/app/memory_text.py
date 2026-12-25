"""Word rules for saved details: which details a message is about, and whether the user asked not to be remembered.

Pure text, no database and no model, so the chat graph and the memory engine share one version
(docs/MEMORY_LANE.md#retrieval-and-relevance). Deterministic and deliberately simple: a prefix rule and a short
cross-language table, never a guess at meaning. Known misses and false matches are listed in that doc.
"""
import re
import unicodedata
from functools import lru_cache

ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))
# Runs of letters and digits, plus Devanagari vowel signs and other marks, which `\w` leaves out (so परीक्षा
# stays one word). The danda (U+0964, U+0965) and punctuation split words.
WORD = re.compile(r"(?:[^\W_]|[\u0900-\u0963\u0971-\u097f])+")
DEVANAGARI = re.compile(r"[\u0900-\u097f]")


def normalise(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(ZERO_WIDTH).casefold()


def tokens(text: str) -> list[str]:
    return WORD.findall(normalise(text))


STOPWORDS = frozenset(tokens(
    # English
    "the and for are but not you your yours all any can had has have her him his how its our out she they them "
    "their this that these those was were will with what when where which who whom why would could should about "
    "after again also been before being both did does doing down each few from further here into just more most "
    "much now off once only other over own same some such than then there through too under until very while yes "
    "yet get got going gonna want wanna like really thing things something anything everything think know make "
    "need please help tell said say okay yeah sure well still even maybe always never ever every lot lots bit "
    "next today tomorrow tonight yesterday week example examples one two let lets don didn doesn isn wasn aren "
    "weren won wouldn couldn shouldn haven hasn hadn take care "
    # Roman Hinglish
    "hai hain hoon tha thi mai main mein mujhe mujhko mera meri mere tum tumhe tumko tumhara tumhari aap aapka "
    "aapki aapko apna apni apne hum humara hamara hamari woh voh yeh isko usko iska uska uski unka unki kya kyu "
    "kyun kyon kaise kab kahan kaun aur par bhi toh nahi nahin mat abhi phir kuch sab bahut bohot bohat thoda "
    "wala wali wale raha rahi rahe karna karo karta karti kiya hona hoga hogi gaya gayi jana jaana lekin magar "
    "agar matlab yaar bas sirf accha acha achha theek thik haan aaj kal agle agla agli hafte "
    # Hindi
    "है हैं हो हूँ हूं था थी थे मैं मुझे मेरा मेरी मेरे तुम तुम्हें तुम्हारा तुम्हारी आप आपका आपकी आपको अपना अपनी अपने "
    "हम हमारा हमारी वह वो यह ये इस उस इसे उसे क्या क्यों कैसे कब कहाँ कहां कौन और पर को का की के से में भी तो ना "
    "नहीं मत अब अभी फिर कुछ सब बहुत थोड़ा वाला वाली वाले रहा रही रहे करना करो कर किया होना होगा होगी गया गई "
    "जाना लेकिन मगर अगर यार बस सिर्फ अच्छा ठीक हाँ जी आज कल अगले अगला अगली हफ्ते हफ़्ते"))

# A few everyday groups linked across English, Roman Hinglish and Hindi, so "help me prepare" or "taiyari" can
# bring up a saved interview. Keep it short: each entry also matches by the prefix rule below.
CONCEPTS = tuple(frozenset(tokens(group)) for group in (
    "interview exam test presentation viva prepare preparation taiyari tayari taiyaari pariksha imtihan imtihaan "
    "तैयारी इंटरव्यू परीक्षा इम्तिहान इम्तेहान",
    "job jobs naukri office daftar career नौकरी दफ्तर दफ़्तर",
    "study studies padhai padhaai padhna college school homework पढ़ाई पढ़ना",
    "food cook cooking recipe khana dinner lunch breakfast nashta खाना नाश्ता",
    "music song songs singing gaana sangeet guitar piano tabla sitar flute गाना संगीत तबला",
    "birthday bday janmdin janamdin जन्मदिन",
    "travel trip journey vacation holiday safar yatra chutti सफ़र सफर यात्रा छुट्टी",
    "exercise workout gym yoga running kasrat vyayam कसरत व्यायाम योग",
    "reading books novel novels kitab kitaab किताब",
))


def meaningful(words: list[str]) -> list[str]:
    """Words that carry meaning: not a common word, and at least three letters (two in Devanagari)."""
    return [word for word in words
            if word not in STOPWORDS and len(word) >= (2 if DEVANAGARI.match(word) else 3)]


def same_word(a: str, b: str) -> bool:
    """Equal, sharing a prefix of five letters, or the shorter one being a prefix of four or more
    (interview/interviews, prepare/preparation, परीक्षा/परीक्षाओं)."""
    if a == b:
        return True
    shorter, longer = sorted((a, b), key=len)
    return (len(shorter) >= 4 and longer.startswith(shorter)) or (len(shorter) >= 5 and a[:5] == b[:5])


@lru_cache(maxsize=4096)
def concepts(word: str) -> frozenset[int]:
    return frozenset(index for index, group in enumerate(CONCEPTS) if any(same_word(word, entry) for entry in group))


def related(a: str, b: str) -> bool:
    return same_word(a, b) or bool(concepts(a) & concepts(b))


class Message:
    """One message, read once, to score many saved details against."""

    def __init__(self, text: str):
        self.words = tokens(text)
        self.meaningful = meaningful(self.words)
        self.pairs = list(zip(self.meaningful, self.meaningful[1:]))

    def score(self, detail: str) -> int:
        """One point for each meaningful word of the detail the message matches, plus three when the whole detail
        or two of its meaningful words in a row appear in the message. 0 means the message isn't about it."""
        words = tokens(detail)
        kept = meaningful(words)
        points = sum(1 for word in dict.fromkeys(kept) if any(related(word, other) for other in self.meaningful))
        if not points:
            return 0
        whole = len(words) <= len(self.words) and any(
            self.words[start:start + len(words)] == words for start in range(len(self.words) - len(words) + 1))
        phrase = any(same_word(a, c) and same_word(b, d) for a, b in zip(kept, kept[1:]) for c, d in self.pairs)
        return points + (3 if whole or phrase else 0)


# Asking not to be remembered, in either word order, in English, Roman Hinglish and Hindi. The first line is
# the original rule, kept whole so nothing it caught is let through.
OPT_OUT = re.compile(
    r"(?:don't|do not|never|mat|नहीं).{0,15}(?:remember|save|yaad|याद)"
    r"|\b(?:don't|dont|do not|never|no need to|not to)\b.{0,15}\b(?:remember|save|keep|store|note)"
    r"|\bforget\s+(?:about\s+)?(?:this|that|it|what i (?:said|told you)|everything|all (?:of )?this)\b"
    r"|\b(?:yaad|save|note|store)\s+(?:mat|na)\b|\b(?:mat|na)\s+(?:yaad|save|note)\b"
    r"|\bbh(?:oo|o|u)l\s+ja(?:o|na|ana|aiye|iye)\b"
    r"|याद\s*(?:मत|न|ना)\s*रख|(?:^|[\s,.!?।])(?:मत|न)\s+(?:याद|सेव)|सेव\s*(?:मत|न)\s*कर|भूल\s*जा(?:ना|ओ|इए|इये|एं)",
    re.I,
)


def opted_out(text: str) -> bool:
    """Whether the message asks not to be remembered or to forget something. Nothing from it is saved, and chat
    never deletes anything because of it."""
    return bool(OPT_OUT.search(text.replace("\u2019", "'")))
