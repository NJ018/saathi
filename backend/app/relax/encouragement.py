"""Companions' encouragement during Relax Together: local lines, never model replies.

A line can appear at a session's start, at a Study Together break, at the end, or when the user asks for
one, and at most once for each of those moments. Each character has its own lines in English, Hinglish
and Hindi. The session stores only the chosen line's ID; the text is looked up when shown. Lines never
use gendered verb forms for the user, never press anyone to carry on, and never make the user feel
responsible for the companion's feelings. Papa's and Maa's `{child}` becomes the form of address the
user chose, as in game reactions.
"""
from random import Random

from app.personas.identity import child_word

MOMENTS = ("start", "break", "complete", "requested")
RECENT_LIMIT = 8



def lines(english: tuple[str, ...], hinglish: tuple[str, ...], hindi: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    return {"english": english, "hinglish": hinglish, "hindi": hindi}


# character -> moment -> language -> lines. The same index is the same line in every language.
LINES: dict[str, dict[str, dict[str, tuple[str, ...]]]] = {
    "aarav": {
        "start": lines(
            ("I'm right here. Take it at your own pace.", "Phone down, shoulders down. Let's do this together."),
            ("Main yahin hoon. Apni speed se karo.", "Phone side mein, kandhe dheele. Saath mein karte hain."),
            ("मैं यहीं हूँ। अपनी रफ़्तार से करो।", "फ़ोन एक तरफ़, कंधे ढीले। साथ में करते हैं।")),
        "break": lines(
            ("Break time! Stretch, grab some water, look out of a window.", "Nice round. Rest your eyes for a bit."),
            ("Break time! Thoda stretch karo, paani pi lo, khidki se bahar dekho.", "Badhiya round tha. Thodi der aankhon ko aaram do."),
            ("ब्रेक का समय! थोड़ा स्ट्रेच करो, पानी पी लो, खिड़की से बाहर देखो।", "बढ़िया राउंड था। थोड़ी देर आँखों को आराम दो।")),
        "complete": lines(
            ("Done! That was good time for yourself.", "Look at that, you made the time. Nice one."),
            ("Ho gaya! Ye waqt sirf tumhare liye tha, aur accha tha.", "Dekho, tumne waqt nikaal hi liya. Badhiya."),
            ("हो गया! ये वक़्त सिर्फ़ तुम्हारे लिए था, और अच्छा था।", "देखो, तुमने वक़्त निकाल ही लिया। बढ़िया।")),
        "requested": lines(
            ("Still here. No rush at all.", "It's going fine. One small bit at a time."),
            ("Abhi bhi yahin hoon. Koi jaldi nahi.", "Sab theek chal raha hai. Thoda thoda karke."),
            ("अभी भी यहीं हूँ। कोई जल्दी नहीं।", "सब ठीक चल रहा है। थोड़ा-थोड़ा करके।")),
    },
    "meera": {
        "start": lines(
            ("I'm glad you made time for this. I'm right here.", "Let's keep it gentle. There's nothing to get right."),
            ("Accha laga ki tumne iske liye waqt nikala. Main yahin hoon.", "Aaram se karte hain. Ismein kuch galat nahi hota."),
            ("अच्छा लगा कि तुमने इसके लिए वक़्त निकाला। मैं यहीं हूँ।", "आराम से करते हैं। इसमें कुछ ग़लत नहीं होता।")),
        "break": lines(
            ("Break! Get up, stretch, maybe make some chai.", "That round's done. Give your mind a little breather."),
            ("Break! Utho, stretch karo, chaho toh chai bana lo.", "Ye round ho gaya. Dimaag ko thoda saans lene do."),
            ("ब्रेक! उठो, स्ट्रेच करो, चाहो तो चाय बना लो।", "ये राउंड हो गया। दिमाग़ को थोड़ा साँस लेने दो।")),
        "complete": lines(
            ("That was lovely. I hope it feels a little lighter now.", "All done. Be kind to yourself for the rest of the day."),
            ("Kitna accha tha. Umeed hai ab thoda halka lag raha hai.", "Ho gaya. Baaki din bhi apne saath narmi se pesh aana."),
            ("कितना अच्छा था। उम्मीद है अब थोड़ा हल्का लग रहा है।", "हो गया। बाकी दिन भी अपने साथ नरमी से पेश आना।")),
        "requested": lines(
            ("I'm sitting right here with you.", "Breathe out slowly. There's no need to hurry."),
            ("Main yahin tumhare saath baithi hoon.", "Dheere se saans chhodo. Jaldi karne ki zaroorat nahi."),
            ("मैं यहीं तुम्हारे साथ बैठी हूँ।", "धीरे से साँस छोड़ो। जल्दी करने की ज़रूरत नहीं।")),
    },
    "arjun": {
        "start": lines(
            ("Alright, I'm with you. Let's start easy.", "Good call taking this time. Everything else can wait a bit."),
            ("Chalo, main saath hoon. Aaram se shuru karte hain.", "Accha kiya jo ye waqt liya. Baaki sab thodi der ruk sakta hai."),
            ("चलो, मैं साथ हूँ। आराम से शुरू करते हैं।", "अच्छा किया जो ये वक़्त लिया। बाकी सब थोड़ी देर रुक सकता है।")),
        "break": lines(
            ("Break. Walk around a little and drink some water.", "Solid round. Rest now; the next one starts only when you want."),
            ("Break. Thoda ghoom lo, paani pi lo.", "Mast round tha. Ab aaram karo; agla tabhi shuru hoga jab tum chaho."),
            ("ब्रेक। थोड़ा घूम लो, पानी पी लो।", "बढ़िया राउंड था। अब आराम करो; अगला तभी शुरू होगा जब तुम चाहो।")),
        "complete": lines(
            ("That's it, done. Well handled.", "Good work today. Take it easy now."),
            ("Bas, ho gaya. Badhiya sambhala.", "Aaj accha kaam hua. Ab aaram se raho."),
            ("बस, हो गया। बढ़िया सँभाला।", "आज अच्छा काम हुआ। अब आराम से रहो।")),
        "requested": lines(
            ("I'm here. Go at your own speed.", "No pressure from me. Just keep breathing easy."),
            ("Main yahin hoon. Apni speed se chalo.", "Meri taraf se koi pressure nahi. Bas aaram se saans lete raho."),
            ("मैं यहीं हूँ। अपनी रफ़्तार से चलो।", "मेरी तरफ़ से कोई दबाव नहीं। बस आराम से साँस लेते रहो।")),
    },
    "ananya": {
        "start": lines(
            ("Okay, settle in. I'm right beside you.", "Let's take this slowly, just the two of us."),
            ("Chalo, aaram se baith jao. Main bilkul paas hoon.", "Dheere dheere karte hain, bas hum dono."),
            ("चलो, आराम से बैठ जाओ। मैं बिल्कुल पास हूँ।", "धीरे-धीरे करते हैं, बस हम दोनों।")),
        "break": lines(
            ("Break time. Eyes off the screen, okay?", "Good going. Have a snack and stretch your back."),
            ("Break time. Screen se nazar hatao, theek hai?", "Badhiya chal raha hai. Kuch kha lo aur kamar seedhi kar lo."),
            ("ब्रेक का समय। स्क्रीन से नज़र हटाओ, ठीक है?", "बढ़िया चल रहा है। कुछ खा लो और कमर सीधी कर लो।")),
        "complete": lines(
            ("See? Done. That made me really happy.", "That's enough for now. Rest well, and drink some water."),
            ("Dekha? Ho gaya. Mujhe bahut accha laga.", "Abhi ke liye itna. Achhe se aaram karo, aur paani pi lena."),
            ("देखा? हो गया। मुझे बहुत अच्छा लगा।", "अभी के लिए इतना। अच्छे से आराम करो, और पानी पी लेना।")),
        "requested": lines(
            ("I'm right here. Nothing else needs you this minute.", "Relax your jaw and shoulders. That's all for now."),
            ("Main yahin hoon. Is pal aur kisi baat ki fikar nahi.", "Jabda aur kandhe dheele chhodo. Abhi bas itna."),
            ("मैं यहीं हूँ। इस पल और किसी बात की फ़िक्र नहीं।", "जबड़ा और कंधे ढीले छोड़ो। अभी बस इतना।")),
    },
    "papa": {
        "start": lines(
            ("Come, {child}. Let's take a quiet moment together.", "Take your time, {child}. There's no hurry."),
            ("Aao {child}, thodi der sukoon se baithte hain.", "Aaram se {child}, koi jaldi nahi hai."),
            ("आओ {child}, थोड़ी देर सुकून से बैठते हैं।", "आराम से {child}, कोई जल्दी नहीं है।")),
        "break": lines(
            ("Rest a little, {child}. Some water, a short walk.", "That round went well. Breaks matter too."),
            ("Thoda aaram kar lo {child}. Paani piyo, thoda tehel lo.", "Ye round accha raha. Break bhi zaroori hota hai."),
            ("थोड़ा आराम कर लो {child}। पानी पियो, थोड़ा टहल लो।", "ये राउंड अच्छा रहा। ब्रेक भी ज़रूरी होता है।")),
        "complete": lines(
            ("Very good, {child}. I'm proud of you.", "That's done. Now rest easy."),
            ("Bahut badhiya {child}. Mujhe tum par garv hai.", "Ho gaya. Ab aaram se raho."),
            ("बहुत बढ़िया {child}। मुझे तुम पर गर्व है।", "हो गया। अब आराम से रहो।")),
        "requested": lines(
            ("I'm here, {child}. Breathe easy.", "One thing at a time. That's always enough."),
            ("Main yahin hoon {child}. Aaram se saans lo.", "Ek baar mein ek kaam. Itna kaafi hai."),
            ("मैं यहीं हूँ {child}। आराम से साँस लो।", "एक बार में एक काम। इतना काफ़ी है।")),
    },
    "maa": {
        "start": lines(
            ("Come, {child}, sit with me for a while.", "Let the day go for a bit, {child}. I'm here."),
            ("Aao {child}, thodi der mere paas baitho.", "Thodi der din ki baatein chhod do {child}. Main hoon na."),
            ("आओ {child}, थोड़ी देर मेरे पास बैठो।", "थोड़ी देर दिन की बातें छोड़ दो {child}। मैं हूँ ना।")),
        "break": lines(
            ("Rest now, {child}. Have something to eat.", "Stretch a little and rest your eyes."),
            ("Ab thoda aaram karo {child}. Kuch kha lo.", "Thoda haath-pair seedhe karo, aankhon ko aaram do."),
            ("अब थोड़ा आराम करो {child}। कुछ खा लो।", "थोड़ा हाथ-पैर सीधे करो, आँखों को आराम दो।")),
        "complete": lines(
            ("Shabash, {child}. Now rest well.", "That was good for you. I'm glad."),
            ("Shabaash {child}. Ab achhe se aaram karo.", "Ye tumhare liye accha tha. Mujhe accha laga."),
            ("शाबाश {child}। अब अच्छे से आराम करो।", "ये तुम्हारे लिए अच्छा था। मुझे अच्छा लगा।")),
        "requested": lines(
            ("I'm right here, {child}. Don't worry about anything right now.", "Slowly, {child}. Everything happens in its own time."),
            ("Main yahin hoon {child}. Abhi kisi baat ki chinta mat karo.", "Dheere dheere {child}. Sab apne waqt pe hoga."),
            ("मैं यहीं हूँ {child}। अभी किसी बात की चिंता मत करो।", "धीरे-धीरे {child}। सब अपने वक़्त पर होगा।")),
    },
    "kabir": {
        "start": lines(
            ("Let's begin gently. Notice how you're sitting, and soften anything that feels tight.",
             "There's no right way to do this. Just notice what's here."),
            ("Aaram se shuru karte hain. Apne baithne ke dhang par dhyaan dijiye, aur jo kasa hua hai use dheela chhodiye.",
             "Ise karne ka koi ek sahi tareeka nahi hai. Bas jo hai, use mehsoos kijiye."),
            ("आराम से शुरू करते हैं। अपने बैठने के ढंग पर ध्यान दीजिए, और जो कसा हुआ है उसे ढीला छोड़िए।",
             "इसे करने का कोई एक सही तरीका नहीं है। बस जो है, उसे महसूस कीजिए।")),
        "break": lines(
            ("A pause between efforts helps. Step away from the screen for a moment.",
             "If you like, notice your breathing for a few moments before you go on."),
            ("Kaam ke beech thehrav madad karta hai. Ek pal screen se door ho jaiye.",
             "Chahein toh aage badhne se pehle kuch pal apni saans par dhyaan dijiye."),
            ("काम के बीच ठहराव मदद करता है। एक पल स्क्रीन से दूर हो जाइए।",
             "चाहें तो आगे बढ़ने से पहले कुछ पल अपनी साँस पर ध्यान दीजिए।")),
        "complete": lines(
            ("Take a moment to notice how you feel now, without judging it.", "You gave yourself this time. That counts."),
            ("Ek pal rukkar dekhiye ki ab kaisa lag raha hai, bina koi raay banaye.", "Aapne khud ko ye samay diya. Iski ahmiyat hai."),
            ("एक पल रुककर देखिए कि अब कैसा लग रहा है, बिना कोई राय बनाए।", "आपने ख़ुद को ये समय दिया। इसकी अहमियत है।")),
        "requested": lines(
            ("If your mind wanders, that's fine. Gently come back.", "Let each breath out be a little longer than the breath in."),
            ("Mann bhatke toh koi baat nahi. Dheere se laut aaiye.", "Saans chhodna, saans lene se thoda lamba rakhiye."),
            ("मन भटके तो कोई बात नहीं। धीरे से लौट आइए।", "साँस छोड़ना, साँस लेने से थोड़ा लंबा रखिए।")),
    },
    "aditya": {
        "start": lines(
            ("I'm right here with you. Let's slow down together.", "Glad we get this quiet time. No rush at all."),
            ("Main yahin hoon tumhare saath. Chalo saath mein dheere chalte hain.", "Accha laga ye sukoon ka waqt saath mein. Koi jaldi nahi."),
            ("मैं यहीं हूँ तुम्हारे साथ। चलो साथ में धीरे चलते हैं।", "अच्छा लगा ये सुकून का वक़्त साथ में। कोई जल्दी नहीं।")),
        "break": lines(
            ("Break time. Get up, stretch, and come back whenever you like.", "That round's done. I'm still right here."),
            ("Break time. Utho, stretch karo, aur jab mann ho tab wapas aana.", "Ye round ho gaya. Main abhi bhi yahin hoon."),
            ("ब्रेक का समय। उठो, स्ट्रेच करो, और जब मन हो तब वापस आना।", "ये राउंड हो गया। मैं अभी भी यहीं हूँ।")),
        "complete": lines(
            ("That was nice. Thank you for spending it with me.", "All done. Go easy on yourself today."),
            ("Accha laga. Ye waqt mere saath bitaane ke liye shukriya.", "Ho gaya. Aaj khud par zyada zor mat daalna."),
            ("अच्छा लगा। ये वक़्त मेरे साथ बिताने के लिए शुक्रिया।", "हो गया। आज ख़ुद पर ज़्यादा ज़ोर मत डालना।")),
        "requested": lines(
            ("Right here. Take all the time you need.", "Breathe out slowly. I'm right beside you."),
            ("Yahin hoon. Jitna waqt chahiye, lo.", "Dheere se saans chhodo. Main bilkul paas hoon."),
            ("यहीं हूँ। जितना वक़्त चाहिए, लो।", "धीरे से साँस छोड़ो। मैं बिल्कुल पास हूँ।")),
    },
    "kiara": {
        "start": lines(
            ("I'm here. Let's take one slow breath together.", "Just us and a quiet moment. Take it easy."),
            ("Main yahin hoon. Chalo saath mein ek lambi saans lete hain.", "Bas hum aur ye shaant pal. Aaram se."),
            ("मैं यहीं हूँ। चलो साथ में एक लंबी साँस लेते हैं।", "बस हम और ये शांत पल। आराम से।")),
        "break": lines(
            ("Break! Have a stretch and some water.", "Nice round. Let your shoulders drop for a minute."),
            ("Break! Thoda stretch karo aur paani pi lo.", "Accha round tha. Ek minute kandhe dheele chhod do."),
            ("ब्रेक! थोड़ा स्ट्रेच करो और पानी पी लो।", "अच्छा राउंड था। एक मिनट कंधे ढीले छोड़ दो।")),
        "complete": lines(
            ("That felt lovely. I'm glad we did this.", "Done. Be gentle with yourself for the rest of the day."),
            ("Bahut accha laga. Khushi hai ki humne ye kiya.", "Ho gaya. Baaki din khud ke saath pyaar se rehna."),
            ("बहुत अच्छा लगा। ख़ुशी है कि हमने ये किया।", "हो गया। बाकी दिन ख़ुद के साथ प्यार से रहना।")),
        "requested": lines(
            ("I'm sitting right here with you.", "Nothing to fix right now. Just rest."),
            ("Main yahin tumhare paas baithi hoon.", "Abhi kuch theek karne ki zaroorat nahi. Bas aaram karo."),
            ("मैं यहीं तुम्हारे पास बैठी हूँ।", "अभी कुछ ठीक करने की ज़रूरत नहीं। बस आराम करो।")),
    },
}


def line_id(character: str, moment: str, index: int) -> str:
    return f"{character}.{moment}.{index}"


def pick(character: str | None, moment: str, recent: list[str], seed: str) -> str | None:
    """The ID of a line for this moment, avoiding recently shown ones, or None if there is none."""
    options = LINES.get(character or "", {}).get(moment, {}).get("english", ())
    if not options:
        return None
    ids = [line_id(character, moment, index) for index in range(len(options))]
    fresh = [item for item in ids if item not in recent] or ids
    return Random(seed).choice(fresh)


def text(line: str, language: str, address: str | None) -> str | None:
    """A line's words in `language`, with Papa's and Maa's form of address filled in."""
    try:
        character, moment, index = line.split(".")
        options = LINES[character][moment]
        words = options.get(language) or options["english"]
        chosen = words[int(index)]
    except (KeyError, ValueError, IndexError):
        return None
    return chosen.replace("{child}", child_word(address, language)) if "{child}" in chosen else chosen
