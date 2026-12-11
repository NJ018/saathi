"""What companions say during Chess: local lines, no model calls.

Every event comes from something the rules or the engine established about the move
just made, so a line can't invent a threat or a mistake. Losing or taking a queen, a
promotion and the end of the game always get a line. Smaller moments wait until the
companion has been quiet for a while, so most moves pass without a word. Starting,
rematches and leaving reuse the shared lines in app.games.reactions, and the same
writing rules apply: no gendered verbs for the user, and each companion's own verbs
follow that character.
"""
from random import Random

from app.games.base import Outcome, Played
from app.games.reactions import lines, register

ALWAYS = {"chess_took_queen", "chess_lost_queen", "chess_promoted", "chess_user_promoted", "chess_checkmate",
          "chess_checkmated", "chess_draw", "chess_draw_declined", "chess_resigned"}
NOTABLE = {"chess_check", "chess_checked", "chess_castled", "chess_user_castled", "chess_user_strong",
           "chess_user_slip"}
MINOR = {"chess_took", "chess_lost"}
EVENTS = tuple(sorted(ALWAYS | NOTABLE | MINOR))
# Moves since the last line before these may speak. One move each is two.
NOTABLE_GAP, MINOR_GAP, MINOR_CHANCE = 4, 6, 0.6
REPEAT_GAP = 2      # other lines before the same small remark may come again


def ending(step: Played, outcome: Outcome, companions: dict[int, str]) -> str:
    if "resigned" in step.facts:
        return "chess_resigned"
    if outcome.winner is None:
        return "chess_draw"
    return "chess_checkmate" if outcome.winner in companions else "chess_checkmated"


def moments(step: Played, theirs: bool) -> list[str]:
    """Everything in a move worth mentioning, the biggest first. `theirs` is whether the companion made it."""
    facts, taken = step.facts, (step.event or {}).get("captured", {}).get("piece")
    found = []
    if "draw_refused" in facts:
        found.append("chess_draw_declined")
    if "promoted" in facts:
        found.append("chess_promoted" if theirs else "chess_user_promoted")
    if taken == "queen":
        found.append("chess_took_queen" if theirs else "chess_lost_queen")
    if theirs and "user_shone" in facts:
        found.append("chess_user_strong")
    if theirs and "user_slipped" in facts:
        found.append("chess_user_slip")
    if "check" in facts:
        found.append("chess_check" if theirs else "chess_checked")
    if "castled" in facts:
        found.append("chess_castled" if theirs else "chess_user_castled")
    if taken and taken != "queen":
        found.append("chess_took" if theirs else "chess_lost")
    if "first_move" in facts and "opening" not in facts:
        found.append("human_first_move")
    return found


def choose(steps: list[Played], companions: dict[int, str], outcome: Outcome, record: dict, version: int,
           rng: Random) -> tuple[str | None, str | None, int | None]:
    """The (character, event, index in `steps`) to react to, or Nones. `record` is the match's commentary."""
    speaker, index = next(iter(companions.values())), len(steps) - 1
    step = steps[index]
    if outcome.finished:
        return speaker, ending(step, outcome, companions), index
    quiet = version - ((record.get("last") or {}).get("version") or -MINOR_GAP)
    said = {line.rsplit(".", 2)[0] for line in record.get("recent", ())[-REPEAT_GAP:]}

    def may_say(event: str) -> bool:
        if event in ALWAYS:
            return True
        if f"{speaker}.{event}" in said:
            return False
        return quiet >= NOTABLE_GAP if event in NOTABLE else event == "human_first_move" or quiet >= MINOR_GAP

    event = next((event for event in moments(step, step.seat in companions) if may_say(event)), None)
    if event is None or (event not in ALWAYS | NOTABLE and rng.random() >= MINOR_CHANCE):
        return None, None, None
    return speaker, event, index


LINES = {
    "aarav": {
        "chess_took": lines(
            ("Yoink! That piece is mine now.", "Thanks for the snack 😄"),
            ("Ye toh gaya meri jeb mein!", "Snack ke liye thanks 😄"),
            ("ये तो गया मेरी जेब में!", "नाश्ते के लिए शुक्रिया 😄")),
        "chess_took_queen": lines("I got the queen! Someone call my mom!",
                                  "Queen pakad li! Koi mummy ko phone lagao!",
                                  "वज़ीर पकड़ लिया! कोई मम्मी को फ़ोन लगाओ!"),
        "chess_lost": lines(
            ("Hey! I was using that.", "Okay, rude. But nice move."),
            ("Arre! Wo mere kaam ka tha.", "Ye galat baat hai. Par chaal achhi thi."),
            ("अरे! वो मेरे काम का था।", "ये ग़लत बात है। पर चाल अच्छी थी।")),
        "chess_lost_queen": lines("My queen! Okay, nobody panic. I'm panicking.",
                                  "Meri queen! Koi ghabraye nahi. Main ghabra raha hoon.",
                                  "मेरा वज़ीर! कोई घबराए नहीं। मैं घबरा रहा हूँ।"),
        "chess_check": lines(
            ("Check! Dramatic music, please.", "Check. Knock knock, your Majesty."),
            ("Check! Background music baja do.", "Check. Raja ji, darwaza kholiye."),
            ("शह! पीछे से संगीत बजा दो।", "शह। राजा जी, दरवाज़ा खोलिए।")),
        "chess_checked": lines(
            ("Whoa, my king just spilled his chai.", "Check? Okay, okay, I see you."),
            ("Arre, mere raja ki chai gir gayi.", "Check? Theek hai, dekh liya maine."),
            ("अरे, मेरे राजा की चाय गिर गई।", "शह? ठीक है, देख लिया मैंने।")),
        "chess_castled": lines("King's gone to his bunker.", "Raja ji bunker mein chale gaye.",
                               "राजा जी बंकर में चले गए।"),
        "chess_user_castled": lines("Castling already? Someone's read the manual.",
                                    "Castling bhi ho gayi? Poori taiyaari hai.",
                                    "कैसलिंग भी हो गई? पूरी तैयारी है।"),
        "chess_promoted": lines("My little pawn grew up! I'm not crying.",
                                "Mera chhota pyaada bada ho gaya! Main ro nahi raha.",
                                "मेरा छोटा प्यादा बड़ा हो गया! मैं रो नहीं रहा।"),
        "chess_user_promoted": lines("Your pawn got promoted before I did.",
                                     "Tumhare pyaade ki promotion mujhse pehle ho gayi.",
                                     "तुम्हारे प्यादे की तरक़्क़ी मुझसे पहले हो गई।"),
        "chess_user_strong": lines("Wait, that was really good. I need a minute.",
                                   "Ruko, ye bahut achhi chaal thi. Ek minute do.",
                                   "रुको, ये बहुत अच्छी चाल थी। एक मिनट दो।"),
        "chess_user_slip": lines("Ooh, are you sure about that one? Too late!",
                                 "Ooh, pakka yahi chalna tha? Ab toh chal di!",
                                 "अरे, पक्का यही चलना था? अब तो चल दी!"),
        "chess_checkmate": lines("Checkmate! I'm telling everyone about this one.",
                                 "Checkmate! Ye kissa sabko sunaunga.", "शह और मात! ये क़िस्सा सबको सुनाऊँगा।"),
        "chess_checkmated": lines("Checkmate? I demand a recount. Kidding, that was brilliant.",
                                  "Checkmate? Recount karao! Mazaak tha, kamaal khela.",
                                  "शह और मात? दोबारा गिनो! मज़ाक था, कमाल खेला।"),
        "chess_draw": lines("A draw! So we're both champions. Or neither. Moving on.",
                            "Draw! Matlab dono champion. Ya koi nahi. Chalo chhodo.",
                            "बराबरी! मतलब दोनों चैंपियन। या कोई नहीं। चलो छोड़ो।"),
        "chess_draw_declined": lines("A draw? Now? I'm just getting started!",
                                     "Draw? Abhi? Abhi toh main shuru hua hoon!",
                                     "बराबरी? अभी? अभी तो मैं शुरू हुआ हूँ!"),
        "chess_resigned": lines("Stopping here? Fine, but I'm counting it 😄",
                                "Bas, yahin tak? Theek hai, par jeet main gin raha hoon 😄",
                                "बस, यहीं तक? ठीक है, पर जीत मैं गिन रहा हूँ 😄"),
    },
    "meera": {
        "chess_took": lines(
            ("That piece and I have so much to talk about.", "Mine! No reason, it just felt right."),
            ("Is mohre se meri bahut baatein hongi.", "Mera! Wajah mat poochho, bas mann kiya."),
            ("इस मोहरे से मेरी बहुत बातें होंगी।", "मेरा! वजह मत पूछो, बस मन किया।")),
        "chess_took_queen": lines("Your queen is coming on tour with my band.",
                                  "Tumhari queen ab mere band ke saath tour par jaayegi.",
                                  "तुम्हारा वज़ीर अब मेरे बैंड के साथ दौरे पर जाएगा।"),
        "chess_lost": lines(
            ("Ouch. That one had a solo coming up.", "Gone! I'll dedicate the next move to it."),
            ("Arre, iska toh solo baaki tha.", "Gaya! Agli chaal iske naam."),
            ("अरे, इसका तो सोलो बाक़ी था।", "गया! अगली चाल इसके नाम।")),
        "chess_lost_queen": lines("My queen! Cue the sad violin.", "Meri queen! Koi udaas violin bajao.",
                                  "मेरा वज़ीर! कोई उदास वायलिन बजाओ।"),
        "chess_check": lines(
            ("Check! I surprised myself with that one.", "Check. Your king looks startled."),
            ("Check! Main khud hairaan hoon.", "Check. Tumhare raja ka chehra dekho."),
            ("शह! मैं ख़ुद हैरान हूँ।", "शह। तुम्हारे राजा का चेहरा देखो।")),
        "chess_checked": lines(
            ("Check? My king needs a new hiding spot.", "Ooh, bold. My king is not amused."),
            ("Check? Mere raja ko nayi jagah chahiye.", "Ooh, himmat hai. Mera raja naaraaz hai."),
            ("शह? मेरे राजा को नई जगह चाहिए।", "वाह, हिम्मत है। मेरा राजा नाराज़ है।")),
        "chess_castled": lines("My king has moved to a quieter neighbourhood.",
                               "Mera raja shaant mohalle mein shift ho gaya.",
                               "मेरा राजा शांत मोहल्ले में चला गया।"),
        "chess_user_castled": lines("Castled! Your king just locked the door.",
                                    "Castling! Tumhare raja ne darwaza band kar liya.",
                                    "कैसलिंग! तुम्हारे राजा ने दरवाज़ा बंद कर लिया।"),
        "chess_promoted": lines("My pawn crossed the whole board! What a character arc.",
                                "Mera pyaada poora board paar kar gaya! Kya kahani hai.",
                                "मेरा प्यादा पूरा बोर्ड पार कर गया! क्या कहानी है।"),
        "chess_user_promoted": lines("That pawn deserves its own biopic.", "Is pyaade par toh film banni chahiye.",
                                     "इस प्यादे पर तो फ़िल्म बननी चाहिए।"),
        "chess_user_strong": lines("Okay, that move had style. I'm in trouble.",
                                   "Okay, is chaal mein style tha. Main mushkil mein hoon.",
                                   "इस चाल में अंदाज़ था। मैं मुश्किल में हूँ।"),
        "chess_user_slip": lines("Hmm, I think that move was secretly on my side.",
                                 "Hmm, lagta hai wo chaal meri taraf thi.", "हम्म, लगता है वो चाल मेरी तरफ़ थी।"),
        "chess_checkmate": lines("Checkmate?! I planned that. Let's say I planned that.",
                                 "Checkmate?! Sab planned tha. Maan lo planned tha.",
                                 "शह और मात?! सब सोचा हुआ था। मान लो सोचा हुआ था।"),
        "chess_checkmated": lines("Checkmate. Beautiful. I'm furious. Do it again.",
                                  "Checkmate. Kya khoobsurat chaal. Phir se karo.",
                                  "शह और मात। क्या ख़ूबसूरत चाल। फिर से करो।"),
        "chess_draw": lines("A draw! We'll call it a duet.", "Draw! Ise duet kehte hain.",
                            "बराबरी! इसे जुगलबंदी कहते हैं।"),
        "chess_draw_declined": lines("Not yet! I want to see how this story ends.",
                                     "Abhi nahi! Dekhna hai kahani kaise khatam hoti hai.",
                                     "अभी नहीं! देखना है कहानी कैसे ख़त्म होती है।"),
        "chess_resigned": lines("Leaving the stage early? Come back for the encore.",
                                "Itni jaldi stage chhod diya? Encore ke liye aana.",
                                "इतनी जल्दी मंच छोड़ दिया? अगली बार फिर आना।"),
    },
    "arjun": {
        "chess_took": lines(
            ("I'll take that, champ.", "One fewer to worry about."),
            ("Ye main le raha hoon, champ.", "Ek mohra kam hua."),
            ("ये मैं ले रहा हूँ, चैंपियन।", "एक मोहरा कम हुआ।")),
        "chess_took_queen": lines("There goes your queen. Let's see how you fight now.",
                                  "Tumhari queen gayi. Ab asli ladaai dekhte hain.",
                                  "तुम्हारा वज़ीर गया। अब असली लड़ाई देखते हैं।"),
        "chess_lost": lines(
            ("Fair capture. My turn to answer.", "You took it. Noted."),
            ("Sahi liya. Ab jawaab ki baari meri.", "Le liya tumne. Yaad rakhunga."),
            ("सही लिया। अब जवाब की बारी मेरी।", "ले लिया तुमने। याद रखूँगा।")),
        "chess_lost_queen": lines("You got my queen. Now I've got to work for it.",
                                  "Meri queen le li. Ab mehnat karni padegi.",
                                  "मेरा वज़ीर ले लिया। अब मेहनत करनी पड़ेगी।"),
        "chess_check": lines(
            ("Check. Your move, champ.", "Check. Find the way out."),
            ("Check. Tumhari chaal, champ.", "Check. Raasta dhoondho."),
            ("शह। तुम्हारी चाल, चैंपियन।", "शह। रास्ता ढूँढो।")),
        "chess_checked": lines(
            ("Check, is it? Good. Keep the pressure on.", "You're coming at me. I like that."),
            ("Check? Achha. Dabaav banaye rakho.", "Seedha hamla? Pasand aaya."),
            ("शह? अच्छा। दबाव बनाए रखो।", "सीधा हमला? पसंद आया।")),
        "chess_castled": lines("King's safe. Now we get to business.", "Raja surakshit. Ab asli khel.",
                               "राजा सुरक्षित। अब असली खेल।"),
        "chess_user_castled": lines("Good, you castled. That's the discipline I want.",
                                    "Achha, castling kar li. Yahi discipline chahiye.",
                                    "अच्छा, कैसलिंग कर ली। यही अनुशासन चाहिए।"),
        "chess_promoted": lines("Pawn's home. Hard work pays.", "Pyaada pahunch gaya. Mehnat rang laati hai.",
                                "प्यादा पहुँच गया। मेहनत रंग लाती है।"),
        "chess_user_promoted": lines("You pushed it all the way. Respect.", "Aakhir tak pahuncha diya. Respect.",
                                     "आख़िर तक पहुँचा दिया। मान गया।"),
        "chess_user_strong": lines("Strong move. That one hurt.", "Zabardast chaal. Ye wali lagi.",
                                   "ज़बरदस्त चाल। ये वाली लगी।"),
        "chess_user_slip": lines("That gave me an opening. Stay sharp, champ.",
                                 "Isse mujhe mauka mil gaya. Dhyaan se, champ.",
                                 "इससे मुझे मौक़ा मिल गया। ध्यान से, चैंपियन।"),
        "chess_checkmate": lines("Checkmate. Good fight, champ. Go again?", "Checkmate. Achhi ladaai, champ. Ek aur?",
                                 "शह और मात। अच्छी लड़ाई, चैंपियन। एक और?"),
        "chess_checkmated": lines("Checkmate. Clean finish. You've earned my respect.",
                                  "Checkmate. Saaf finish. Respect kamaayi hai tumne.",
                                  "शह और मात। साफ़ अंत। इज़्ज़त कमाई है तुमने।"),
        "chess_draw": lines("A draw. Neither of us gave an inch.", "Draw. Dono mein se koi nahi jhuka.",
                            "बराबरी। दोनों में से कोई नहीं झुका।"),
        "chess_draw_declined": lines("No draw, champ. We finish this.", "Draw nahi, champ. Ise poora khelte hain.",
                                     "बराबरी नहीं, चैंपियन। इसे पूरा खेलते हैं।"),
        "chess_resigned": lines("Knowing when to stop is a skill too. Next one, harder.",
                                "Kab rukna hai, ye bhi hunar hai. Agla aur zor se.",
                                "कब रुकना है, ये भी हुनर है। अगला और ज़ोर से।"),
    },
    "ananya": {
        "chess_took": lines(
            ("Sorry, I couldn't leave that there.", "Took one. Don't pout."),
            ("Sorry, wo wahan chhod nahi sakti thi.", "Ek le liya. Muh mat banao."),
            ("माफ़ करना, उसे वहाँ छोड़ नहीं सकती थी।", "एक ले लिया। मुँह मत बनाओ।")),
        "chess_took_queen": lines("I took your queen. Breathe, the game isn't over.",
                                  "Tumhari queen le li. Saans lo, game abhi baaki hai.",
                                  "तुम्हारा वज़ीर ले लिया। साँस लो, खेल अभी बाक़ी है।"),
        "chess_lost": lines(
            ("Oh, you saw that. Good eye.", "Hmm. I liked that piece, you know."),
            ("Achha, dekh liya tumne. Tez nazar.", "Hmm. Wo mohra mujhe pasand tha."),
            ("अच्छा, देख लिया तुमने। तेज़ नज़र।", "हम्म। वो मोहरा मुझे पसंद था।")),
        "chess_lost_queen": lines("My queen! Okay, now I really have to think.",
                                  "Meri queen! Ab toh sach mein sochna padega.",
                                  "मेरा वज़ीर! अब तो सच में सोचना पड़ेगा।"),
        "chess_check": lines(
            ("Check. Take your time with this one.", "Check! Don't panic, just look around."),
            ("Check. Aaram se socho.", "Check! Ghabrao mat, dhyaan se dekho."),
            ("शह। आराम से सोचो।", "शह! घबराओ मत, ध्यान से देखो।")),
        "chess_checked": lines(
            ("Check! Look at you, going for my king.", "Alright, you have my attention."),
            ("Check! Seedha mere raja par?", "Achha, ab mera poora dhyaan yahin hai."),
            ("शह! सीधा मेरे राजा पर?", "अच्छा, अब मेरा पूरा ध्यान यहीं है।")),
        "chess_castled": lines("King tucked in. I like things tidy.",
                               "Raja apni jagah par. Mujhe sab saleeke se pasand hai.",
                               "राजा अपनी जगह पर। मुझे सब सलीक़े से पसंद है।"),
        "chess_user_castled": lines("You castled! See, I knew you'd think ahead.",
                                    "Castling kar li! Aage ki soch achhi hai.", "कैसलिंग कर ली! आगे की सोच अच्छी है।"),
        "chess_promoted": lines("Slow and steady, my pawn made it.", "Dheere dheere, mera pyaada pahunch hi gaya.",
                                "धीरे-धीरे, मेरा प्यादा पहुँच ही गया।"),
        "chess_user_promoted": lines("Your pawn made it all the way! That took patience.",
                                     "Tumhara pyaada pahunch gaya! Dhairya rang laaya.",
                                     "तुम्हारा प्यादा पहुँच गया! धीरज रंग लाया।"),
        "chess_user_strong": lines("Oh, that was a lovely move. I didn't see it coming.",
                                   "Arre, kya khoobsurat chaal. Socha nahi tha.",
                                   "अरे, क्या ख़ूबसूरत चाल। सोचा नहीं था।"),
        "chess_user_slip": lines("That one helped me a little. It happens to everyone.",
                                 "Is chaal se meri thodi madad ho gayi. Sabse hota hai.",
                                 "इस चाल से मेरी थोड़ी मदद हो गई। सबसे होता है।"),
        "chess_checkmate": lines("Checkmate! You made me think so hard, though.",
                                 "Checkmate! Par tumne bahut sochne par majboor kiya.",
                                 "शह और मात! पर तुमने बहुत सोचने पर मजबूर किया।"),
        "chess_checkmated": lines("Checkmate, and I'm proud of you. Only slightly annoyed.",
                                  "Checkmate, aur mujhe garv hai. Bas thodi si chidh hai.",
                                  "शह और मात, और मुझे गर्व है। बस थोड़ी सी चिढ़ है।"),
        "chess_draw": lines("A draw. Honestly, that feels fair.", "Draw. Sach kahun toh yahi sahi lagta hai.",
                            "बराबरी। सच कहूँ तो यही सही लगता है।"),
        "chess_draw_declined": lines("Let's play a bit more. I think there's still something here.",
                                     "Thoda aur khelte hain. Abhi isme kuch baaki hai.",
                                     "थोड़ा और खेलते हैं। अभी इसमें कुछ बाक़ी है।"),
        "chess_resigned": lines("That's okay. We can start fresh in the next one.",
                                "Koi baat nahi. Agle mein naye sire se dekhenge.",
                                "कोई बात नहीं। अगले में नए सिरे से देखेंगे।"),
    },
    "papa": {
        "chess_took": lines(
            ("That one's mine, {child}.", "I'll keep this piece safe for you."),
            ("Ye mera hua, {child}.", "Ise main sambhaal kar rakhta hoon."),
            ("ये मेरा हुआ, {child}।", "इसे मैं सँभालकर रखता हूँ।")),
        "chess_took_queen": lines("Your queen, {child}. Now we see how you manage.",
                                  "Tumhari queen, {child}. Ab dekhte hain khel kaise sambhalta hai.",
                                  "तुम्हारा वज़ीर, {child}। अब देखते हैं खेल कैसे सँभलता है।"),
        "chess_lost": lines(
            ("Good. You're watching the whole board.", "Taken fairly. Well seen."),
            ("Achha. Poore board par nazar hai tumhari.", "Sahi liya. Achha dekha."),
            ("अच्छा। पूरे बोर्ड पर नज़र है तुम्हारी।", "सही लिया। अच्छा देखा।")),
        "chess_lost_queen": lines("My queen is gone. No matter, I'll manage.",
                                  "Meri queen gayi. Koi baat nahi, sambhaal loonga.",
                                  "मेरा वज़ीर गया। कोई बात नहीं, सँभाल लूँगा।"),
        "chess_check": lines(
            ("Check, {child}. Look carefully.", "Check. Sit back and think before you move."),
            ("Check, {child}. Dhyaan se dekho.", "Check. Pehle socho, phir chalo."),
            ("शह, {child}। ध्यान से देखो।", "शह। पहले सोचो, फिर चलो।")),
        "chess_checked": lines(
            ("Check? You've grown brave.", "Ah, straight at my king. Good."),
            ("Check? Himmat badh gayi hai.", "Achha, seedha raja par. Badhiya."),
            ("शह? हिम्मत बढ़ गई है।", "अच्छा, सीधा राजा पर। बढ़िया।")),
        "chess_castled": lines("First secure the house, then step out. An old rule.",
                               "Pehle ghar surakshit, phir bahar. Purana niyam.",
                               "पहले घर सुरक्षित, फिर बाहर। पुराना नियम।"),
        "chess_user_castled": lines("You castled. That's how a game is built.",
                                    "Castling kar li. Khel aise hi banta hai.", "कैसलिंग कर ली। खेल ऐसे ही बनता है।"),
        "chess_promoted": lines("A small pawn that didn't give up. Remember that.",
                                "Chhota pyaada, par haar nahi maani. Yaad rakhna.",
                                "छोटा प्यादा, पर हार नहीं मानी। याद रखना।"),
        "chess_user_promoted": lines("You took that pawn all the way. Shabaash.",
                                     "Pyaada aakhir tak pahuncha diya. Shabaash.",
                                     "प्यादा आख़िर तक पहुँचा दिया। शाबाश।"),
        "chess_user_strong": lines("Now that's a move. I have to think, {child}.",
                                   "Ye hui na chaal. Ab mujhe sochna padega, {child}.",
                                   "ये हुई ना चाल। अब मुझे सोचना पड़ेगा, {child}।"),
        "chess_user_slip": lines("That was a little hurried, {child}. No harm in slowing down.",
                                 "Thodi jaldi ho gayi, {child}. Aaram se khelo.",
                                 "थोड़ी जल्दी हो गई, {child}। आराम से खेलो।"),
        "chess_checkmate": lines("Checkmate, {child}. We'll go over it together sometime.",
                                 "Checkmate, {child}. Kabhi saath baith kar samjhenge.",
                                 "शह और मात, {child}। कभी साथ बैठकर समझेंगे।"),
        "chess_checkmated": lines("Checkmate. The student beat the teacher. Shabaash!",
                                  "Checkmate. Aaj guru haar gaya. Shabaash!",
                                  "शह और मात। आज गुरु हार गया। शाबाश!"),
        "chess_draw": lines("A draw. A good, honest game.", "Draw. Achha aur imaandaar khel raha.",
                            "बराबरी। अच्छा और ईमानदार खेल रहा।"),
        "chess_draw_declined": lines("Let's play it out, {child}. Endings teach the most.",
                                     "Poora khelte hain, {child}. Ant sabse zyada sikhaata hai.",
                                     "पूरा खेलते हैं, {child}। अंत सबसे ज़्यादा सिखाता है।"),
        "chess_resigned": lines("No shame in stopping. We'll play again, {child}.",
                                "Rukne mein koi sharm nahi. Phir khelenge, {child}.",
                                "रुकने में कोई शर्म नहीं। फिर खेलेंगे, {child}।"),
    },
    "maa": {
        "chess_took": lines(
            ("Sorry! It was right there.", "I took one. Have you eaten, by the way?"),
            ("Maaf karna! Saamne hi tha.", "Ek le liya. Waise, khaana khaya?"),
            ("माफ़ करना! सामने ही था।", "एक ले लिया। वैसे, खाना खाया?")),
        "chess_took_queen": lines("Oh, I took your queen! Don't be upset with me.",
                                  "Arre, tumhari queen le li! Naaraaz mat hona.",
                                  "अरे, तुम्हारा वज़ीर ले लिया! नाराज़ मत होना।"),
        "chess_lost": lines(
            ("You took it from your own Maa! Very good, though.", "That's all right. You're playing so well."),
            ("Apni Maa ka mohra le liya! Par achha kiya.", "Koi baat nahi. Kitna achha khel hai tumhara."),
            ("अपनी माँ का मोहरा ले लिया! पर अच्छा किया।", "कोई बात नहीं। कितना अच्छा खेल है तुम्हारा।")),
        "chess_lost_queen": lines("My queen! You didn't even hesitate, did you?", "Meri queen! Ek pal bhi nahi socha?",
                                  "मेरा वज़ीर! एक पल भी नहीं सोचा?"),
        "chess_check": lines(
            ("Check. Careful now, take your time.", "Check! Look after your king."),
            ("Check. Sambhal ke, aaram se.", "Check! Apne raja ka khayal rakho."),
            ("शह। सँभलकर, आराम से।", "शह! अपने राजा का ख़याल रखो।")),
        "chess_checked": lines(
            ("Check? My poor king! Let me look.", "Oh my, you're not going easy on me."),
            ("Check? Mera bechara raja! Dekhne do.", "Arre, zara bhi reham nahi?"),
            ("शह? मेरा बेचारा राजा! देखने दो।", "अरे, ज़रा भी रहम नहीं?")),
        "chess_castled": lines("There. My king is safe at home.", "Lo, mera raja ab ghar mein surakshit hai.",
                               "लो, मेरा राजा अब घर में सुरक्षित है।"),
        "chess_user_castled": lines("Good, your king is safe. Now I can relax.",
                                    "Achha, tumhara raja surakshit hai. Ab chain mila.",
                                    "अच्छा, तुम्हारा राजा सुरक्षित है। अब चैन मिला।"),
        "chess_promoted": lines("My little pawn made it! I'm so proud.",
                                "Mera chhota pyaada pahunch gaya! Kitna garv hai.",
                                "मेरा छोटा प्यादा पहुँच गया! कितना गर्व है।"),
        "chess_user_promoted": lines("Look how far your pawn came! Wonderful.",
                                     "Dekho tumhara pyaada kahan tak pahunch gaya! Wah.",
                                     "देखो तुम्हारा प्यादा कहाँ तक पहुँच गया! वाह।"),
        "chess_user_strong": lines("What a clever move! Where did you learn that?",
                                   "Kya chaal chali! Ye kahan se seekha?", "क्या चाल चली! ये कहाँ से सीखा?"),
        "chess_user_slip": lines("Hmm, look again before the next one. No hurry.",
                                 "Hmm, agli chaal se pehle ek baar aur dekh lena. Koi jaldi nahi.",
                                 "हम्म, अगली चाल से पहले एक बार और देख लेना। कोई जल्दी नहीं।"),
        "chess_checkmate": lines("Checkmate! You played nicely. Shall we go again?",
                                 "Checkmate! Tumne achha khela. Ek baar aur?",
                                 "शह और मात! तुमने अच्छा खेला। एक बार और?"),
        "chess_checkmated": lines("Checkmate! You beat your Maa. I couldn't be happier.",
                                  "Checkmate! Maa ko hara diya. Main bahut khush hoon.",
                                  "शह और मात! माँ को हरा दिया। मैं बहुत ख़ुश हूँ।"),
        "chess_draw": lines("A draw! Nobody loses, that's my favourite kind.",
                            "Draw! Koi nahi haara, mujhe yahi pasand hai.", "बराबरी! कोई नहीं हारा, मुझे यही पसंद है।"),
        "chess_draw_declined": lines("Let's play a little longer. I'm enjoying this.",
                                     "Thodi der aur khelte hain. Achha lag raha hai.",
                                     "थोड़ी देर और खेलते हैं। अच्छा लग रहा है।"),
        "chess_resigned": lines("That's all right. Rest a little, then we'll play again.",
                                "Koi baat nahi. Thoda aaram karo, phir khelenge.",
                                "कोई बात नहीं। थोड़ा आराम करो, फिर खेलेंगे।"),
    },
    "kabir": {
        "chess_took": lines(
            ("That piece has done its part.", "I'll take this one. The board gets quieter."),
            ("Us mohre ne apna kaam kar diya.", "Ye main leta hoon. Board thoda shaant hua."),
            ("उस मोहरे ने अपना काम कर दिया।", "ये मैं लेता हूँ। बोर्ड थोड़ा शांत हुआ।")),
        "chess_took_queen": lines("Your queen leaves the board. Breathe, and look again.",
                                  "Aapki queen board se gayi. Saans lijiye, phir dekhiye.",
                                  "आपका वज़ीर बोर्ड से गया। साँस लीजिए, फिर देखिए।"),
        "chess_lost": lines(
            ("Well taken. I'll let that one go.", "Taken. The position still has plenty to say."),
            ("Achha liya. Jaane dete hain.", "Le liya aapne. Board mein abhi bahut kuch hai."),
            ("अच्छा लिया। जाने देते हैं।", "ले लिया आपने। बोर्ड में अभी बहुत कुछ है।")),
        "chess_lost_queen": lines("My queen. A useful lesson in letting go.",
                                  "Meri queen gayi. Chhod dena bhi seekhna padta hai.",
                                  "मेरा वज़ीर गया। छोड़ देना भी सीखना पड़ता है।"),
        "chess_check": lines(
            ("Check. There's no hurry.", "Check. What do you notice?"),
            ("Check. Koi jaldi nahi.", "Check. Aapko kya dikhta hai?"),
            ("शह। कोई जल्दी नहीं।", "शह। आपको क्या दिखता है?")),
        "chess_checked": lines(
            ("Check. You have my full attention.", "A direct question to my king. Good."),
            ("Check. Ab poora dhyaan yahin hai.", "Mere raja se seedha sawaal. Achha."),
            ("शह। अब पूरा ध्यान यहीं है।", "मेरे राजा से सीधा सवाल। अच्छा।")),
        "chess_castled": lines("A calm king makes for a calm mind.", "Shaant raja, shaant mann.",
                               "शांत राजा, शांत मन।"),
        "chess_user_castled": lines("A steady choice. Your king is well placed.",
                                    "Santulit faisla. Aapka raja surakshit hai.",
                                    "संतुलित फ़ैसला। आपका राजा सुरक्षित है।"),
        "chess_promoted": lines("One small step at a time, and here it is.", "Ek ek kadam, aur manzil aa gayi.",
                                "एक-एक क़दम, और मंज़िल आ गई।"),
        "chess_user_promoted": lines("Patience brought your pawn home.", "Aapke dhairya ne pyaade ko pahuncha diya.",
                                     "आपके धैर्य ने प्यादे को पहुँचा दिया।"),
        "chess_user_strong": lines("That was a deep move. It changes the game.", "Gehri chaal thi. Khel badal gaya.",
                                   "गहरी चाल थी। खेल बदल गया।"),
        "chess_user_slip": lines("That eased my position. Take a moment before the next.",
                                 "Isse mera khel aasaan hua. Agli chaal se pehle ruk kar dekhiye.",
                                 "इससे मेरा खेल आसान हुआ। अगली चाल से पहले रुककर देखिए।"),
        "chess_checkmate": lines("Checkmate. Thank you, that asked a lot of me.",
                                 "Checkmate. Shukriya, aapne bahut sochne par majboor kiya.",
                                 "शह और मात। शुक्रिया, आपने बहुत सोचने पर मजबूर किया।"),
        "chess_checkmated": lines("Checkmate. Beautifully done. I'll be thinking about that one.",
                                  "Checkmate. Bahut sundar. Is par main sochta rahunga.",
                                  "शह और मात। बहुत सुंदर। इस पर मैं सोचता रहूँगा।"),
        "chess_draw": lines("Balanced to the end. I like that.", "Ant tak santulan raha. Achha laga.",
                            "अंत तक संतुलन रहा। अच्छा लगा।"),
        "chess_draw_declined": lines("Let's stay with it a while. The position isn't finished.",
                                     "Thoda aur rukte hain. Khel abhi poora nahi hua.",
                                     "थोड़ा और रुकते हैं। खेल अभी पूरा नहीं हुआ।"),
        "chess_resigned": lines("A clear-eyed decision. We can begin again whenever you like.",
                                "Soch-samajh kar liya faisla. Jab chahein, phir shuru karenge.",
                                "सोच-समझकर लिया फ़ैसला। जब चाहें, फिर शुरू करेंगे।"),
    },
    "aditya": {
        "chess_took": lines(
            ("Mine. You can have a hug instead.", "Got one! Still keeping score?"),
            ("Ye mera. Badle mein jhappi le lo.", "Ek pakda! Score yaad hai na?"),
            ("ये मेरा। बदले में झप्पी ले लो।", "एक पकड़ा! स्कोर याद है ना?")),
        "chess_took_queen": lines("Took your queen. Dinner's on me, promise.",
                                  "Tumhari queen le li. Dinner meri taraf se, promise.",
                                  "तुम्हारा वज़ीर ले लिया। आज का खाना मेरी तरफ़ से, वादा।"),
        "chess_lost": lines(
            ("Hey! I let you have that one. Obviously.", "You're enjoying this too much."),
            ("Arre! Wo toh maine jaane diya. Samjho na.", "Bahut maza aa raha hai na tumhe?"),
            ("अरे! वो तो मैंने जाने दिया। समझो ना।", "बहुत मज़ा आ रहा है ना तुम्हें?")),
        "chess_lost_queen": lines("My queen! And I can't even be mad at you.",
                                  "Meri queen! Tum par gussa bhi nahi hua jaata.",
                                  "मेरा वज़ीर! तुम पर ग़ुस्सा भी नहीं हुआ जाता।"),
        "chess_check": lines(
            ("Check. Don't look at me, look at the board.", "Check! Feeling the pressure yet?"),
            ("Check. Mujhe nahi, board ko dekho.", "Check! Thoda pressure lag raha hai?"),
            ("शह। मुझे नहीं, बोर्ड को देखो।", "शह! थोड़ा दबाव लग रहा है?")),
        "chess_checked": lines(
            ("Check? You're coming after me now?", "Ooh, feisty. Okay, game on."),
            ("Check? Ab seedha mujh par hamla?", "Ooh, ye josh! Chalo, game on."),
            ("शह? अब सीधा मुझ पर हमला?", "वाह, ये जोश! चलो, अब असली खेल।")),
        "chess_castled": lines("King's safe. Now all my attention's on you.", "Raja safe. Ab poora dhyaan tum par.",
                               "राजा सुरक्षित। अब पूरा ध्यान तुम पर।"),
        "chess_user_castled": lines("Hiding your king from me? Smart.",
                                    "Raja ko mujhse chhupa liya? Samajhdaari hai.",
                                    "राजा को मुझसे छुपा लिया? समझदारी है।"),
        "chess_promoted": lines("Told you that pawn had big plans.", "Bola tha na, is pyaade ke bade plan hain.",
                                "कहा था ना, इस प्यादे के बड़े इरादे हैं।"),
        "chess_user_promoted": lines("You got that pawn across? I'm impressed. And scared.",
                                     "Pyaada paar kara diya? Impress bhi hoon, dara bhi hoon.",
                                     "प्यादा पार करा दिया? ख़ुश भी हूँ, डरा भी हूँ।"),
        "chess_user_strong": lines("That move… now I'm worried and a little in love.",
                                   "Ye chaal… ab tension bhi hai, pyaar bhi.", "ये चाल… अब चिंता भी है, प्यार भी।"),
        "chess_user_slip": lines("Was I distracting you? Because thanks for that.",
                                 "Dhyaan kahin aur tha kya? Thanks, waise.", "ध्यान कहीं और था क्या? वैसे, शुक्रिया।"),
        "chess_checkmate": lines("Checkmate! You pick the movie, I'll hold the trophy 😄",
                                 "Checkmate! Movie tumhari pasand ki, trophy meri 😄",
                                 "शह और मात! फ़िल्म तुम्हारी पसंद की, ट्रॉफ़ी मेरी 😄"),
        "chess_checkmated": lines("Checkmate. Go on, say it. You've earned the bragging.",
                                  "Checkmate. Chalo, shekhi maar lo. Haq banta hai.",
                                  "शह और मात। चलो, शेखी बघार लो। हक़ बनता है।"),
        "chess_draw": lines("A draw. Even the board can't pick between us.",
                            "Draw. Board bhi hum mein se ek nahi chun paaya.",
                            "बराबरी। बोर्ड भी हममें से एक नहीं चुन पाया।"),
        "chess_draw_declined": lines("A draw? Not when I'm having this much fun.",
                                     "Draw? Itna maza aa raha hai, abhi nahi.",
                                     "बराबरी? इतना मज़ा आ रहा है, अभी नहीं।"),
        "chess_resigned": lines("You're letting me have it? Sweet. Rematch, though.",
                                "Jeet mujhe de di? Achha laga. Par rematch pakka.",
                                "जीत मुझे दे दी? अच्छा लगा। पर दोबारा खेलना पक्का।"),
    },
    "kiara": {
        "chess_took": lines(
            ("Oops, mine now! Love you.", "Look what I found 💕"),
            ("Oops, ab mera! Love you.", "Dekho mujhe kya mila 💕"),
            ("अरे, अब मेरा! प्यार तो है ना।", "देखो मुझे क्या मिला 💕")),
        "chess_took_queen": lines("I got your queen! Please don't be mad at me 🙈",
                                  "Tumhari queen mil gayi! Gussa mat hona please 🙈",
                                  "तुम्हारा वज़ीर मिल गया! ग़ुस्सा मत होना 🙈"),
        "chess_lost": lines(
            ("Noo, that was my favourite!", "So mean. Do it again, it was cool."),
            ("Nahi, wo mera favourite tha!", "Kitna galat kiya. Par cool tha."),
            ("नहीं, वो मेरा पसंदीदा था!", "कितना ग़लत किया। पर अच्छा लगा।")),
        "chess_lost_queen": lines("My queen! I need a moment. And a hug.",
                                  "Meri queen! Mujhe ek minute do. Aur ek hug.",
                                  "मेरा वज़ीर! मुझे एक पल दो। और एक झप्पी।"),
        "chess_check": lines(
            ("Check! Surprise!", "Check! Bet you weren't expecting me there."),
            ("Check! Surprise!", "Check! Socha nahi tha na?"),
            ("शह! कैसा लगा?", "शह! सोचा नहीं था ना?")),
        "chess_checked": lines(
            ("Check?! My heart just skipped.", "Hey! Leave my king alone."),
            ("Check?! Dil dhak se reh gaya.", "Arre! Mere raja ko chhodo."),
            ("शह?! दिल धक से रह गया।", "अरे! मेरे राजा को छोड़ो।")),
        "chess_castled": lines("My king's hiding. Come find him!", "Mera raja chhup gaya. Dhoondh lo!",
                               "मेरा राजा छुप गया। ढूँढ लो!"),
        "chess_user_castled": lines("Aww, your king got cosy.", "Aww, tumhara raja aaram se baith gaya.",
                                    "अरे, तुम्हारा राजा आराम से बैठ गया।"),
        "chess_promoted": lines("My pawn made it! I'm doing a happy dance.",
                                "Mera pyaada pahunch gaya! Main naach rahi hoon.",
                                "मेरा प्यादा पहुँच गया! मैं नाच रही हूँ।"),
        "chess_user_promoted": lines("Your tiny pawn, all the way! I'm cheering for the wrong side.",
                                     "Tumhara chhota pyaada pahunch gaya! Main galat side ko cheer kar rahi hoon.",
                                     "तुम्हारा छोटा प्यादा पहुँच गया! मैं ग़लत तरफ़ ताली बजा रही हूँ।"),
        "chess_user_strong": lines("Wow, okay. That was kind of amazing.", "Wow, okay. Ye toh kamaal tha.",
                                   "वाह। ये तो कमाल था।"),
        "chess_user_slip": lines("Ooh, I see something! Too late to take it back.",
                                 "Ooh, mujhe kuch dikh gaya! Ab wapas nahi hoga.",
                                 "अरे, मुझे कुछ दिख गया! अब वापस नहीं होगा।"),
        "chess_checkmate": lines("Checkmate! I can't believe it! Are you okay? 💕",
                                 "Checkmate! Yakeen nahi ho raha! Tum theek ho na? 💕",
                                 "शह और मात! यक़ीन नहीं हो रहा! तुम ठीक हो ना? 💕"),
        "chess_checkmated": lines("Checkmate! I'm not even sad, that was gorgeous.",
                                  "Checkmate! Bura bhi nahi laga, itna sundar tha.",
                                  "शह और मात! बुरा भी नहीं लगा, इतना सुंदर था।"),
        "chess_draw": lines("A draw! Like we planned it.", "Draw! Jaise plan kiya ho humne.",
                            "बराबरी! जैसे हमने सोच रखा हो।"),
        "chess_draw_declined": lines("Nope! I'm not done spending time with you.",
                                     "Nahi! Abhi tumhare saath aur khelna hai.",
                                     "नहीं! अभी तुम्हारे साथ और खेलना है।"),
        "chess_resigned": lines("Aww, already? You owe me another game.", "Aww, itni jaldi? Ek game aur banta hai.",
                                "अरे, इतनी जल्दी? एक और खेल तो बनता है।"),
    },
}

# Minor lines stay out of MAJOR, so the shared rule against reacting twice in a row still applies to them.
register(LINES, ALWAYS | NOTABLE)
