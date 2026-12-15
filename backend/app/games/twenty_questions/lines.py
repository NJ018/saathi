"""Short local lines for a companion hosting from the bank: the opening, an answer it can read from the
mystery's facts, the verdict on a guess, and the reveal. Free, instant and the same whether or not the
model is reachable.

No line names or describes the mystery, except the reveal, which only comes once the game is over. Verb
forms avoid gender, so any companion can say any line.
"""
LANGUAGES = ("english", "hinglish", "hindi")

LINES: dict[str, dict[str, tuple[str, ...]]] = {
    "english": {
        "opening": ("I've got something in mind. Ask away!", "Right, I've picked one. Twenty tries, let's see.",
                    "My mystery is locked in. Your questions, please."),
        "opening_category": ("I've got something in mind, from {category}. Ask away!",
                             "Picked one from {category}. Twenty tries, let's see."),
        "yes": ("Yes!", "Yes, it is.", "Yep."),
        "no": ("No.", "Nope.", "No, it isn't."),
        "sometimes": ("Sometimes.", "It depends, sometimes.", "Sometimes, yes."),
        "unknown": ("Not sure about that one.", "Hard to say, honestly.", "I can't say for sure."),
        "correct": ("Yes! That's it!", "You got it!", "That's exactly it!"),
        "wrong": ("No, that's not it.", "Not that one.", "Nope, not it."),
        "reveal": ("It was {answer}!", "The answer was {answer}."),
    },
    "hinglish": {
        "opening": ("Maine kuch soch liya hai. Poochho!", "Chalo, ek cheez lock ho gayi. Bees chances hain.",
                    "Mystery ready hai. Sawaal shuru karo."),
        "opening_category": ("Maine {category} mein se kuch soch liya hai. Poochho!",
                             "{category} se ek cheez lock ho gayi. Bees chances hain."),
        "yes": ("Haan!", "Haan, bilkul.", "Haan ji."),
        "no": ("Nahi.", "Na, nahi.", "Nahi, aisa nahi hai."),
        "sometimes": ("Kabhi-kabhi.", "Depend karta hai, kabhi-kabhi.", "Kabhi-kabhi haan."),
        "unknown": ("Iska pakka nahi keh sakte.", "Sach mein, kehna mushkil hai.", "Pata nahi, pakka nahi."),
        "correct": ("Haan! Yahi hai!", "Bilkul sahi pakda!", "Ekdum sahi jawab!"),
        "wrong": ("Nahi, ye nahi hai.", "Na, wo nahi.", "Nahi, kuch aur hai."),
        "reveal": ("Jawab tha {answer}!", "Ye tha {answer}."),
    },
    "hindi": {
        "opening": ("मैंने कुछ सोच लिया है। पूछो!", "चलो, एक चीज़ तय हो गई। बीस मौके हैं।",
                    "पहेली तैयार है। सवाल शुरू करो।"),
        "opening_category": ("मैंने {category} में से कुछ सोच लिया है। पूछो!",
                             "{category} से एक चीज़ तय हो गई। बीस मौके हैं।"),
        "yes": ("हाँ!", "हाँ, बिल्कुल।", "हाँ जी।"),
        "no": ("नहीं।", "ना, नहीं।", "नहीं, ऐसा नहीं है।"),
        "sometimes": ("कभी-कभी।", "निर्भर करता है, कभी-कभी।", "कभी-कभी हाँ।"),
        "unknown": ("इसका पक्का नहीं कह सकते।", "सच में, कहना मुश्किल है।", "पक्का नहीं पता।"),
        "correct": ("हाँ! यही है!", "बिल्कुल सही पकड़ा!", "एकदम सही जवाब!"),
        "wrong": ("नहीं, यह नहीं है।", "ना, वो नहीं।", "नहीं, कुछ और है।"),
        "reveal": ("जवाब था {answer}!", "यह था {answer}।"),
    },
}

CATEGORY_NAMES: dict[str, dict[str, str]] = {
    "english": {
        "animals": "animals", "everyday_objects": "everyday objects", "food_drinks": "food and drinks",
        "fruits_vegetables": "fruits and vegetables", "famous_personalities": "famous people",
        "movie_characters": "movie characters", "cartoon_characters": "cartoon characters", "movies": "movies",
        "places": "places", "technology": "technology", "sports": "sports", "vehicles": "vehicles",
        "childhood_nostalgia": "childhood nostalgia", "musical_instruments": "musical instruments",
        "fantasy_characters": "fantasy characters",
    },
    "hinglish": {
        "animals": "janwaron", "everyday_objects": "roz ki cheezon", "food_drinks": "khaane-peene",
        "fruits_vegetables": "phal aur sabziyon", "famous_personalities": "famous logon",
        "movie_characters": "movie characters", "cartoon_characters": "cartoon characters", "movies": "movies",
        "places": "jagahon", "technology": "technology", "sports": "sports", "vehicles": "gaadiyon",
        "childhood_nostalgia": "bachpan ki yaadon", "musical_instruments": "musical instruments",
        "fantasy_characters": "fantasy characters",
    },
    "hindi": {
        "animals": "जानवरों", "everyday_objects": "रोज़ की चीज़ों", "food_drinks": "खाने-पीने",
        "fruits_vegetables": "फल और सब्ज़ियों", "famous_personalities": "मशहूर लोगों",
        "movie_characters": "फ़िल्मी किरदारों", "cartoon_characters": "कार्टून किरदारों", "movies": "फ़िल्मों",
        "places": "जगहों", "technology": "टेक्नोलॉजी", "sports": "खेलों", "vehicles": "गाड़ियों",
        "childhood_nostalgia": "बचपन की यादों", "musical_instruments": "वाद्य यंत्रों",
        "fantasy_characters": "काल्पनिक किरदारों",
    },
}


def line(kind: str, language: str, number: int, **values: str) -> str:
    """A host line of `kind`. `number` picks among the variants, so a refresh never changes a line and
    consecutive answers don't repeat word for word."""
    found = LINES[language if language in LINES else "english"][kind]
    return found[number % len(found)].format(**values)


def category_name(category: str, language: str) -> str:
    return CATEGORY_NAMES[language if language in CATEGORY_NAMES else "english"].get(category, category)
