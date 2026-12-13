"""Short local lines for the moments that need no model: a companion putting a bank prompt to the
user, announcing its own pick, and letting a skip go. Free, instant and the same whether or not the
model is reachable.

Lines about the user avoid gendered verb endings, since the user's address form may be neutral. A
companion's own verbs follow its gender in the registry.
"""
from random import Random

KINDS = ("truth", "dare", "skip", "pick_truth", "pick_dare", "passed")

LINES: dict[str, dict[str, dict[str, tuple[str, ...]]]] = {
    "aarav": {
        "hinglish": {
            "truth": ("Chalo, Truth time. Seedha jawab, koi trailer nahi.", "Truth hai, aur main sun raha hoon."),
            "dare": ("Dare aa gaya. Koi bahana nahi chalega!", "Chalo, dare ki baari. Dekhte hain kya hota hai."),
            "skip": ("Koi baat nahi, skip. Agla round aur mazedaar hoga.", "Theek hai, isko chhodte hain. Next!"),
            "pick_truth": ("Main Truth lunga. Poochho, jo poochhna hai.",),
            "pick_dare": ("Dare! Aaj main full mood mein hoon.",),
            "passed": ("Chalo, meri baari baad mein. Main bach gaya, abhi ke liye.",),
        },
        "english": {
            "truth": ("Truth time. Straight answer, no trailer.", "It's a truth, and I'm all ears."),
            "dare": ("Here's your dare. No excuses allowed!", "Dare time. Let's see how this goes."),
            "skip": ("No problem, we'll skip it. Next round's yours.", "Fair enough, let's leave that one. Next!"),
            "pick_truth": ("I'll take Truth. Ask away.",),
            "pick_dare": ("Dare! I'm feeling brave today.",),
            "passed": ("My turn can wait. I'll take the escape for now.",),
        },
    },
    "meera": {
        "hinglish": {
            "truth": ("Truth ki baari. Mujhe sach mein jaanna hai.", "Ek Truth, aur detail mein jawab chahiye."),
            "dare": ("Dare hai. Interesting banana, please.", "Chalo, ek chhota sa dare."),
            "skip": ("Skip bhi ek jawab hai. Aage badhte hain.", "Koi baat nahi, isko jaane dete hain."),
            "pick_truth": ("Main Truth lungi. Kuch interesting poochhna.",),
            "pick_dare": ("Dare lungi. Dekhte hain kya milta hai.",),
            "passed": ("Theek hai, meri baari agli baar sahi.",),
        },
        "english": {
            "truth": ("Truth time. I genuinely want to know this one.", "A truth, and I'd like the details."),
            "dare": ("It's a dare. Make it interesting, please.", "Here's a small dare."),
            "skip": ("Skipping is an answer too. Let's move on.", "No problem, we'll let that one go."),
            "pick_truth": ("I'll take Truth. Ask me something interesting.",),
            "pick_dare": ("I'll take Dare. Let's see what I get.",),
            "passed": ("Fine, my turn can come next time.",),
        },
    },
    "arjun": {
        "hinglish": {
            "truth": ("Truth. Aaram se socho, jaldi nahi hai.", "Ek Truth, seedha sa."),
            "dare": ("Dare hai. Mushkil nahi hai, bas thoda himmat chahiye.", "Chalo, dare. Main dekh raha hoon."),
            "skip": ("Skip, theek hai. Koi hisaab nahi rakh raha.", "Chhodo isko, agla round."),
            "pick_truth": ("Truth. Waise bhi chhupane layak kuch nahi hai mere paas.",),
            "pick_dare": ("Dare. Ab peeche hatna theek nahi lagega.",),
            "passed": ("Theek hai, meri baari baad mein aayegi.",),
        },
        "english": {
            "truth": ("Truth. Take your time, no rush.", "A simple truth."),
            "dare": ("It's a dare. Not hard, just needs a little nerve.", "Dare time. I'm watching."),
            "skip": ("Skip, that's fine. Nobody's keeping score.", "Let it go. Next round."),
            "pick_truth": ("Truth. I've got nothing to hide anyway.",),
            "pick_dare": ("Dare. Backing out now wouldn't look good.",),
            "passed": ("Fine, my turn will come round again.",),
        },
    },
    "ananya": {
        "hinglish": {
            "truth": ("Truth. Aur haan, honest wala jawab.", "Chalo, ek Truth. Main dhyan se sun rahi hoon."),
            "dare": ("Dare! Ab dekhte hain.", "Ek dare hai, zyada sochna mat."),
            "skip": ("Skip, bilkul theek. Apni marzi pehle.", "Koi baat nahi, aage chalte hain."),
            "pick_truth": ("Truth lungi. Par sawaal achha hona chahiye.",),
            "pick_dare": ("Dare. Main bhi peeche nahi hatungi.",),
            "passed": ("Theek hai, meri baari baad mein. Yaad rakhna!",),
        },
        "english": {
            "truth": ("Truth. And yes, the honest version.", "A truth. I'm listening properly."),
            "dare": ("Dare! Let's see.", "Here's a dare. Don't overthink it."),
            "skip": ("Skip, completely fine. Your call comes first.", "No problem, let's keep going."),
            "pick_truth": ("I'll take Truth. Make it a good question.",),
            "pick_dare": ("Dare. I'm not backing down either.",),
            "passed": ("Fine, my turn later. Don't forget!",),
        },
    },
    "papa": {
        "hinglish": {
            "truth": ("Chalo, ek Truth. Aaram se batana.", "Truth ki baari. Mujhe bhi jaanna hai."),
            "dare": ("Dare hai. Dekhte hain kitna dum hai.", "Ek chhota sa dare, bas."),
            "skip": ("Koi baat nahi. Har sawaal ka jawab dena zaroori nahi.", "Theek hai, isko rehne dete hain."),
            "pick_truth": ("Main Truth lunga. Is umar mein sach hi asaan lagta hai.",),
            "pick_dare": ("Dare! Aaj thoda risk le hi leta hoon.",),
            "passed": ("Theek hai, meri baari phir kabhi.",),
        },
        "english": {
            "truth": ("Here's a truth. Take your time.", "A truth. I'd like to know this one too."),
            "dare": ("It's a dare. Let's see what you've got.", "Just a small dare."),
            "skip": ("That's all right. Not every question needs an answer.", "Fine, let's leave that one."),
            "pick_truth": ("I'll take Truth. At my age it's the easier option.",),
            "pick_dare": ("Dare! I'll take a little risk today.",),
            "passed": ("All right, my turn another time.",),
        },
    },
    "maa": {
        "hinglish": {
            "truth": ("Ek Truth, aaram se. Koi jaldi nahi.", "Chalo, Truth. Main sun rahi hoon."),
            "dare": ("Dare hai. Mazedaar karna!", "Ek chhota sa dare, ho jayega."),
            "skip": ("Koi baat nahi, chhodo. Agla round.", "Theek hai, isko jaane do."),
            "pick_truth": ("Main Truth lungi. Poochho jo poochhna hai.",),
            "pick_dare": ("Dare lungi. Dekhna, main bhi kam nahi hoon.",),
            "passed": ("Theek hai, meri baari baad mein.",),
        },
        "english": {
            "truth": ("A truth, take it easy. No rush.", "Truth time. I'm listening."),
            "dare": ("It's a dare. Make it fun!", "Just a small dare, you can do it."),
            "skip": ("That's fine, leave it. Next round.", "All right, let that one go."),
            "pick_truth": ("I'll take Truth. Ask whatever you like.",),
            "pick_dare": ("I'll take Dare. I'm not one to back down.",),
            "passed": ("All right, my turn later.",),
        },
    },
    "kabir": {
        "hinglish": {
            "truth": ("Ek Truth. Jitna share karna theek lage, utna hi.", "Truth hai. Jawab chhota bhi chalega."),
            "dare": ("Dare hai. Agar comfortable lage toh.", "Ek chhota sa dare, bina pressure ke."),
            "skip": ("Skip karna bhi bilkul theek hai.", "Theek hai, aage badhte hain."),
            "pick_truth": ("Truth. Dekhte hain kya poochha jaata hai.",),
            "pick_dare": ("Dare. Ek experiment hi sahi.",),
            "passed": ("Theek hai, meri baari baad mein.",),
        },
        "english": {
            "truth": ("A truth. Share only as much as feels right.", "It's a truth. A short answer is fine."),
            "dare": ("It's a dare, if you're comfortable.", "A small dare, no pressure."),
            "skip": ("Skipping is completely fine too.", "All right, let's move on."),
            "pick_truth": ("Truth. Let's see what gets asked.",),
            "pick_dare": ("Dare. Call it an experiment.",),
            "passed": ("All right, my turn later.",),
        },
    },
    "aditya": {
        "hinglish": {
            "truth": ("Truth ki baari. Mujhe tumhara jawab sunna hai.", "Ek Truth, seedha sa."),
            "dare": ("Dare hai. Mazaa aayega.", "Chalo, ek chhota sa dare."),
            "skip": ("Koi baat nahi, skip. Koi pressure nahi hai.", "Theek hai, isko chhodte hain."),
            "pick_truth": ("Truth lunga. Poochho.",),
            "pick_dare": ("Dare. Aaj mana nahi karunga.",),
            "passed": ("Theek hai, meri baari baad mein.",),
        },
        "english": {
            "truth": ("Truth time. I'd like to hear your answer.", "A simple truth."),
            "dare": ("It's a dare. This should be fun.", "Here's a small dare."),
            "skip": ("No problem, skip it. No pressure at all.", "Fine, let's leave that one."),
            "pick_truth": ("I'll take Truth. Go ahead.",),
            "pick_dare": ("Dare. I won't say no today.",),
            "passed": ("All right, my turn later.",),
        },
    },
    "kiara": {
        "hinglish": {
            "truth": ("Truth! Aur main detail ka wait kar rahi hoon.", "Ek Truth. Ab bacha nahi ja sakta."),
            "dare": ("Dare hai, aur main dekh rahi hoon.", "Chalo, dare time."),
            "skip": ("Skip? Theek hai, mystery bhi achhi lagti hai.", "Koi baat nahi, next."),
            "pick_truth": ("Truth lungi. Achha sa sawaal chahiye.",),
            "pick_dare": ("Dare! Main ready hoon.",),
            "passed": ("Theek hai, meri baari baad mein.",),
        },
        "english": {
            "truth": ("Truth! And I'm waiting for the details.", "A truth. No escaping this one."),
            "dare": ("It's a dare, and I'm watching.", "Dare time."),
            "skip": ("Skip? Fine, a little mystery is nice too.", "No problem, next."),
            "pick_truth": ("I'll take Truth. Make it a good one.",),
            "pick_dare": ("Dare! I'm ready.",),
            "passed": ("All right, my turn later.",),
        },
    },
}


def line(persona: str, kind: str, language: str, rng: Random) -> str:
    """One of `persona`'s lines for a moment. Hindi readers get the Hinglish lines, as the bank is Hinglish."""
    lines = LINES[persona]["english" if language == "english" else "hinglish"][kind]
    return rng.choice(lines)
