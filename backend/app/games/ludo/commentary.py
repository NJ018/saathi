"""What companions say during Ludo: local lines, no model calls.

`choose` picks at most one moment per request from facts the rules proved.
Captures of or by the user and finishing places always get a line; smaller
moments wait until the table has been quiet for a while, and nobody makes the
same small remark twice running. It also says which step the line is about, so
the screen can show it at that point. Start, rematch, winning, losing and
leaving reuse the shared lines in app.games.reactions. The same writing rules
apply here: no gendered verbs for the user, and each companion's own verbs
follow that character.
"""
from random import Random

from app.games.base import Outcome, Played
from app.games.ludo.board import is_safe, square
from app.games.ludo.strategies import hit_chance
from app.games.reactions import lines, register

ALWAYS = {"ludo_capture_user", "ludo_captured", "ludo_user_finished", "ludo_finished", "ludo_rival_finished"}
NOTABLE = {"ludo_token_home", "ludo_user_home", "ludo_capture_rival", "ludo_rival_captured"}
MINOR = {"ludo_six", "ludo_release", "ludo_safe", "ludo_extra_turn", "ludo_missed_home", "ludo_user_stuck",
         "ludo_user_risky"}
EVENTS = tuple(sorted(ALWAYS | NOTABLE | MINOR))
# Requests since the last line before these may speak. A user turn is about three requests.
NOTABLE_GAP, MINOR_GAP, MINOR_CHANCE = 2, 5, 0.5
# Other lines a companion must wait for before making the same smaller remark again.
REPEAT_GAP = 2


def hunters(step: Played, companions: dict[int, str]) -> list[str]:
    """Companions still playing whose next roll could capture the token the user just moved."""
    state, landing = step.state, step.event["to"]
    colour = state["colours"][step.seat]
    if is_safe(colour, landing):
        return []
    return [key for seat, key in companions.items() if seat not in state["ranking"]
            and hit_chance(state, seat, square(colour, landing), bonus=False)]


def moments(step: Played, companions: dict[int, str], ranking: tuple[int, ...],
            rng: Random) -> list[tuple[int, str, str]]:
    """(importance, character, event) for everything in one step a companion could mention."""
    found = []
    speaker = companions.get(step.seat)          # None when the user played this step
    still_in = [key for seat, key in companions.items() if seat not in ranking]
    captured = {item["seat"] for item in (step.event or {}).get("captured", ())}
    if "finished" in step.facts:
        if speaker:
            found.append((90, speaker, "ludo_finished"))
            found += [(90, key, "ludo_rival_finished") for key in still_in]
        elif still_in:
            found.append((95, rng.choice(still_in), "ludo_user_finished"))
    if captured:
        if speaker:
            hit_user = any(seat not in companions for seat in captured)
            found.append((80, speaker, "ludo_capture_user") if hit_user else (50, speaker, "ludo_capture_rival"))
            found += [(50, companions[seat], "ludo_rival_captured") for seat in sorted(captured) if seat in companions]
        else:
            found += [(80, companions[seat], "ludo_captured") for seat in sorted(captured)]
    if "home" in step.facts and "finished" not in step.facts:
        if speaker:
            found.append((60, speaker, "ludo_token_home"))
        elif still_in:
            found.append((60, rng.choice(still_in), "ludo_user_home"))
    if speaker:
        found += [(importance, speaker, event) for fact, importance, event in (
            ("missed_home", 30, "ludo_missed_home"), ("six", 20, "ludo_six"), ("released", 20, "ludo_release"),
            ("safe", 10, "ludo_safe")) if fact in step.facts]
        if "again" in step.facts:
            found.append((20, speaker, "ludo_extra_turn"))
    elif still_in and "again" not in step.facts:
        if step.facts & {"no_move", "third_six"}:
            found.append((20, rng.choice(still_in), "ludo_user_stuck"))
        elif (step.event or {}).get("type") == "move" and (near := hunters(step, companions)):
            found.append((10, rng.choice(near), "ludo_user_risky"))
    return found


def choose(steps: list[Played], companions: dict[int, str], outcome: Outcome, record: dict, version: int,
           rng: Random) -> tuple[str | None, str | None, int | None]:
    """The (character, event, index in `steps`) to react to, or Nones. `record` is the match's commentary."""
    if outcome.finished:
        winner, last = companions.get(outcome.winner), len(steps) - 1
        return (winner, "companion_won", last) if winner else (next(iter(companions.values())), "human_won", last)
    found = [(*moment, index) for index, step in enumerate(steps)
             for moment in moments(step, companions, outcome.ranking, rng)]
    quiet = version - ((record.get("last") or {}).get("version") or -MINOR_GAP)
    allowed = ALWAYS | (NOTABLE if quiet >= NOTABLE_GAP else set())
    if quiet >= MINOR_GAP and rng.random() < MINOR_CHANCE:
        allowed |= MINOR
    # Better to say nothing than the same thing again. Line ids are character.event.language.index.
    said = {line.rsplit(".", 2)[0] for line in record.get("recent", ())[-REPEAT_GAP:]}
    found = [moment for moment in found if moment[2] in ALWAYS
             or moment[2] in allowed and f"{moment[1]}.{moment[2]}" not in said]
    if not found:
        return None, None, None
    top = max(importance for importance, *_ in found)
    _, speaker, event, index = rng.choice([moment for moment in found if moment[0] == top])
    return speaker, event, index


LINES = {
    "aarav": {
        "ludo_six": lines(
            ("A six! The dice finally respect me.", "Six! Go on, be a little jealous."),
            ("Chhakka! Dice ne aakhir meri sun li.", "Six aaya! Thoda jal lo, chalega 😄"),
            ("छक्का! पासे ने आख़िर मेरी सुन ली।", "छक्का आया! थोड़ा जल लो, चलेगा 😄")),
        "ludo_release": lines("Token's out. The hero has entered the movie.", "Goti bahar! Hero ki entry ho gayi.",
                              "गोटी बाहर! हीरो की एंट्री हो गई।"),
        "ludo_safe": lines("Safe spot. Even I know when to chill.", "Safe jagah mil gayi. Ab thoda aaram.",
                           "सुरक्षित जगह मिल गई। अब थोड़ा आराम।"),
        "ludo_extra_turn": lines("Another roll for me? Don't mind if I do.", "Ek aur chance? Mana kaun karega!",
                                 "एक और मौक़ा? मना कौन करेगा!"),
        "ludo_missed_home": lines("So close to home! This dice is trolling me.",
                                  "Ghar ke itne paas aur number galat. Dice mazaak kar raha hai!",
                                  "घर के इतने पास और नंबर ग़लत। पासा मज़ाक़ कर रहा है!"),
        "ludo_token_home": lines("One home! Somebody cue the music.", "Ek goti ghar! Koi gaana bajao yaar.",
                                 "एक गोटी घर! कोई गाना बजाओ यार।"),
        "ludo_capture_user": lines(
            ("Sorry not sorry. Back to your yard 😄", "Got your token! We're still friends, right?"),
            ("Sorry yaar, goti wapas ghar 😄", "Pakdi gayi goti! Dosti toh pakki hai na?"),
            ("सॉरी यार, गोटी वापस घर 😄", "पकड़ी गई गोटी! दोस्ती तो पक्की है ना?")),
        "ludo_capture_rival": lines("Cleared the road. Nothing personal, folks.", "Raasta saaf! Kisi se dushmani nahi hai.",
                                    "रास्ता साफ़! किसी से दुश्मनी नहीं है।"),
        "ludo_captured": lines(
            ("Ouch! That token had dreams, you know.", "You sent me home? Okay, this means revenge."),
            ("Arre! Itni mehnat pe paani pher diya.", "Mujhe ghar bhej diya? Ab badla pakka!"),
            ("अरे! इतनी मेहनत पर पानी फेर दिया।", "मुझे घर भेज दिया? अब बदला पक्का!")),
        "ludo_user_home": lines("Nice, one home for you. I'm watching.", "Waah, tumhari ek goti ghar. Nazar hai meri.",
                                "वाह, तुम्हारी एक गोटी घर। नज़र है मेरी।"),
        "ludo_user_finished": lines("All four home! Okay, champ. Now watch me hustle.",
                                    "Chaaron goti ghar! Kya baat hai. Ab meri race dekho.",
                                    "चारों गोटी घर! क्या बात है। अब मेरी रेस देखो।"),
        "ludo_finished": lines("All home! I'll be here accepting applause.", "Saari goti ghar! Taaliyan yahan bhej do.",
                               "सारी गोटी घर! तालियाँ यहाँ भेज दो।"),
        "ludo_rival_finished": lines("They're done already? Fine, the race for next is on.",
                                     "Inka toh ho gaya! Ab baaki race hamari.", "इनका तो हो गया! अब बाक़ी रेस हमारी।"),
        "ludo_user_stuck": lines("Dice said no. Happens to legends too.", "Dice ne mana kar diya. Hota hai yaar.",
                                 "पासे ने मना कर दिया। होता है यार।"),
        "ludo_user_risky": lines("Leaving that one right there? Brave.", "Wo goti wahin chhod di? Himmat hai!",
                                 "वो गोटी वहीं छोड़ दी? हिम्मत है!"),
        "ludo_rival_captured": lines("Oh come on, not me! I'm remembering this.", "Arre mujhe kyun? Yaad rakhunga ye.",
                                     "अरे मुझे क्यों? याद रखूँगा ये।"),
    },
    "meera": {
        "ludo_six": lines(
            ("A six! I'd like to thank absolutely no strategy.", "Six! I manifested that."),
            ("Six! Iska credit meri zero strategy ko.", "Chhakka! Maine manifest kiya tha."),
            ("छक्का! इसका श्रेय मेरी ज़ीरो रणनीति को।", "छक्का! मैंने दिल से माँगा था।")),
        "ludo_release": lines("She's out! My tiny token has places to be.", "Nikal gayi bahar! Meri chhoti goti ab ghoomne chali.",
                              "निकल गई बाहर! मेरी छोटी गोटी अब घूमने चली।"),
        "ludo_safe": lines("On a star. Very fitting, honestly.", "Star pe baith gayi. Suit karta hai mujh par.",
                           "सितारे पर बैठ गई। मुझ पर जँचता है।"),
        "ludo_extra_turn": lines("I get to go again? Today is kind.", "Phir se meri baari? Aaj din achha hai.",
                                 "फिर से मेरी बारी? आज दिन अच्छा है।"),
        "ludo_missed_home": lines("One wrong number from home. Story of my life.", "Ghar ke darwaze pe aake number galat. Meri life ki kahani.",
                                  "घर के दरवाज़े पर आकर नंबर ग़लत। मेरी ज़िंदगी की कहानी।"),
        "ludo_token_home": lines("Home! Putting the kettle on for the others.", "Pahunch gayi ghar! Baakiyon ke liye chai chadha doon.",
                                 "पहुँच गई घर! बाक़ियों के लिए चाय चढ़ा दूँ।"),
        "ludo_capture_user": lines(
            ("Oops. Did I do that? I absolutely did that.", "Your token looked tired. I sent it home to rest."),
            ("Oops, ye maine kiya? Haan, maine hi kiya.", "Tumhari goti thak gayi thi. Aaram karne bhej diya."),
            ("अरे, ये मैंने किया? हाँ, मैंने ही किया।", "तुम्हारी गोटी थक गई थी। आराम करने भेज दिया।")),
        "ludo_capture_rival": lines("Coming through! Mind the tiny token.", "Hato hato, meri goti aa rahi hai!",
                                    "हटो हटो, मेरी गोटी आ रही है!"),
        "ludo_captured": lines(
            ("Hey! I was just getting comfortable there.", "Sent home. I'll be writing a sad song about this."),
            ("Arre! Abhi toh wahan settle hui thi.", "Ghar bhej diya. Iss pe ek sad song banega."),
            ("अरे! अभी तो वहाँ टिकी थी।", "घर भेज दिया। इस पर एक उदास गाना बनेगा।")),
        "ludo_user_home": lines("Look at that one, home safe. Okay, I'm impressed.", "Wah, ek goti ghar. Theek hai, impress ho gayi.",
                                "वाह, एक गोटी घर। ठीक है, मान गई।"),
        "ludo_user_finished": lines("All four? Already? Save me a seat up there.", "Chaaron? Itni jaldi? Mere liye jagah rakhna.",
                                    "चारों? इतनी जल्दी? मेरे लिए जगह रखना।"),
        "ludo_finished": lines("I'm done! Nobody is more surprised than me.", "Mera ho gaya! Sabse zyada hairaan main hoon.",
                               "मेरा हो गया! सबसे ज़्यादा हैरान मैं हूँ।"),
        "ludo_rival_finished": lines("They finished? I was only getting started.", "Inka khatam? Main toh abhi shuru hui thi.",
                                     "इनका ख़त्म? मैं तो अभी शुरू हुई थी।"),
        "ludo_user_stuck": lines("The dice are being moody. Ignore them.", "Aaj dice ka mood kharab hai. Chhodo unhe.",
                                 "आज पासे का मूड ख़राब है। छोड़ो उसे।"),
        "ludo_user_risky": lines("Ooh, that token is living dangerously.", "Ooh, ye goti toh khatron ki khiladi hai.",
                                 "अरे वाह, ये गोटी तो ख़तरों की खिलाड़ी है।"),
        "ludo_rival_captured": lines("Excuse me? I had plans on that square.", "Excuse me? Us jagah ke liye mere plans the.",
                                     "माफ़ करना? उस जगह के लिए मेरे प्लान थे।"),
    },
    "arjun": {
        "ludo_six": lines(
            ("Six. Pressure's on now.", "There it is. Right on time."),
            ("Six. Ab pressure tum par hai.", "Aa gaya. Bilkul sahi waqt par."),
            ("छक्का। अब दबाव तुम पर है।", "आ गया। बिल्कुल सही वक़्त पर।")),
        "ludo_release": lines("Out of the yard. Now we're playing.", "Goti maidan mein. Ab khel shuru.",
                              "गोटी मैदान में। अब खेल शुरू।"),
        "ludo_safe": lines("Holding here. Patience wins races.", "Yahan rukte hain. Sabr se race jeeti jaati hai.",
                           "यहाँ रुकते हैं। सब्र से रेस जीती जाती है।"),
        "ludo_extra_turn": lines("Another roll. I'll make it count.", "Ek aur roll. Isse bekaar nahi jaane doonga.",
                                 "एक और मौक़ा। इसे बेकार नहीं जाने दूँगा।"),
        "ludo_missed_home": lines("Wrong number. I can wait.", "Galat number. Koi baat nahi, ruk sakta hoon.",
                                  "ग़लत नंबर। कोई बात नहीं, रुक सकता हूँ।"),
        "ludo_token_home": lines("One home. That's the plan working.", "Ek ghar pahunchi. Plan kaam kar raha hai.",
                                 "एक घर पहुँची। प्लान काम कर रहा है।"),
        "ludo_capture_user": lines(
            ("You left that one open, champ.", "Had to do it. You'd have done the same."),
            ("Wo goti khuli chhod di thi, champ.", "Karna pada. Khel hai, dil par mat lena."),
            ("वो गोटी खुली छोड़ दी थी, चैंपियन।", "करना पड़ा। खेल है, दिल पर मत लेना।")),
        "ludo_capture_rival": lines("That square was always mine.", "Wo jagah meri hi thi.", "वो जगह मेरी ही थी।"),
        "ludo_captured": lines(
            ("Good hit. I'd have been disappointed if you'd missed it.", "Fair. Now I've got something to prove."),
            ("Achha vaar. Ye mauka chhodna galat hota.", "Theek hai. Ab mujhe kuch saabit karna hai."),
            ("अच्छा वार। ये मौक़ा छोड़ना ग़लत होता।", "ठीक है। अब मुझे कुछ साबित करना है।")),
        "ludo_user_home": lines("Clean finish on that one. Keep going.", "Saaf-suthra finish. Aise hi jaari rakho.",
                                "साफ़-सुथरी चाल। ऐसे ही जारी रखो।"),
        "ludo_user_finished": lines("All four home. Well raced. My turn to catch up.", "Chaaron ghar. Badhiya race. Ab meri baari.",
                                    "चारों घर। बढ़िया रेस। अब मेरी बारी।"),
        "ludo_finished": lines("That's me done. Take notes.", "Mera kaam poora. Seekh lo kuch.", "मेरा काम पूरा। कुछ सीख लो।"),
        "ludo_rival_finished": lines("Good run from them. I'm not slowing down.", "Achha khela unhone. Main ruk nahi raha.",
                                     "अच्छा खेला उन्होंने। मैं रुक नहीं रहा।"),
        "ludo_user_stuck": lines("Dry roll. Stay sharp, yours is coming.", "Khaali gaya. Focus rakho, mauka aayega.",
                                 "ख़ाली गया। ध्यान रखो, मौक़ा आएगा।"),
        "ludo_user_risky": lines("You sure about that square? I'm close.", "Wahan pakka rukna hai? Main paas hi hoon.",
                                 "वहाँ पक्का रुकना है? मैं पास ही हूँ।"),
        "ludo_rival_captured": lines("Noted. That one's getting repaid.", "Yaad rahega. Hisaab barabar hoga.",
                                     "याद रहेगा। हिसाब बराबर होगा।"),
    },
    "ananya": {
        "ludo_six": lines(
            ("A six! Now to use it wisely.", "Six. See, good things come to the careful ones."),
            ("Chhakka! Ab soch ke use karna hai.", "Six! Dekha, sambhal ke chalne walon ko milta hai."),
            ("छक्का! अब सोचकर चलना है।", "छक्का! देखा, सँभलकर चलने वालों को मिलता है।")),
        "ludo_release": lines("Out she goes. I'll keep an eye on her.", "Chalo, bahar nikli. Nazar rakhungi is par.",
                              "चलो, बाहर निकली। इस पर नज़र रखूँगी।"),
        "ludo_safe": lines("Safe and sound. I sleep better this way.", "Ab safe hai. Mujhe chain mila.",
                           "अब सुरक्षित है। मुझे चैन मिला।"),
        "ludo_extra_turn": lines("One more roll, and no rushing it.", "Ek aur roll. Jaldbaazi bilkul nahi.",
                                 "एक और मौक़ा। जल्दबाज़ी बिल्कुल नहीं।"),
        "ludo_missed_home": lines("Not the number I needed. It'll come.", "Ye wala number nahi chahiye tha. Aa jayega.",
                                  "ये वाला नंबर नहीं चाहिए था। आ जाएगा।"),
        "ludo_token_home": lines("One home safely. That's how it's done.", "Ek sahi salamat ghar. Aise karte hain.",
                                 "एक सही-सलामत घर। ऐसे करते हैं।"),
        "ludo_capture_user": lines(
            ("I warned you about leaving tokens alone!", "Caught one. Don't give me that look."),
            ("Bola tha na, goti akeli mat chhodo!", "Pakad li ek. Aise mat dekho mujhe."),
            ("कहा था ना, गोटी अकेली मत छोड़ो!", "पकड़ ली एक। ऐसे मत देखो मुझे।")),
        "ludo_capture_rival": lines("That one was a threat. Handled.", "Usse khatra tha. Sambhal liya.",
                                    "उससे ख़तरा था। सँभाल लिया।"),
        "ludo_captured": lines(
            ("And I was being so careful! Well spotted.", "Alright, that was a smart hit. I'm a little proud."),
            ("Itna sambhal ke chali thi main! Achha dekha.", "Theek hai, smart chaal thi. Thoda garv bhi hua."),
            ("इतना सँभलकर चली थी मैं! अच्छा देखा।", "ठीक है, समझदारी की चाल थी। थोड़ा गर्व भी हुआ।")),
        "ludo_user_home": lines("One home! Look at you go.", "Ek goti ghar! Wah, kya baat hai.", "एक गोटी घर! वाह, क्या बात है।"),
        "ludo_user_finished": lines("You're all home! I'm cheering, even from behind.", "Saari goti ghar! Peeche rehke bhi khush hoon.",
                                    "सारी गोटी घर! पीछे रहकर भी ख़ुश हूँ।"),
        "ludo_finished": lines("All mine are home. Slow and careful does it.", "Meri saari ghar. Dheere aur sambhal ke.",
                               "मेरी सारी घर। धीरे और सँभलकर।"),
        "ludo_rival_finished": lines("Well done to them. We're still in this.", "Shabaash unhe. Hum abhi khel mein hain.",
                                     "शाबाश उन्हें। हम अभी खेल में हैं।"),
        "ludo_user_stuck": lines("No luck this time. Keep your chin up.", "Is baar nahi bana. Himmat rakho.",
                                 "इस बार नहीं बना। हिम्मत रखो।"),
        "ludo_user_risky": lines("Is that token safe there? Just asking.", "Wo goti wahan safe hai? Bas pooch rahi hoon.",
                                 "वो गोटी वहाँ सुरक्षित है? बस पूछ रही हूँ।"),
        "ludo_rival_captured": lines("Caught me off guard. That won't happen twice.", "Dhyaan hat gaya mera. Dobara nahi hoga.",
                                     "ध्यान हट गया मेरा। दोबारा नहीं होगा।"),
    },
    "papa": {
        "ludo_six": lines(
            ("A six. Patience pays, you see.", "Ah, a six. Let me think about this one."),
            ("Chhakka. Dekha, sabr ka phal.", "Achha, six aaya. Zara soch leta hoon."),
            ("छक्का। देखा, सब्र का फल।", "अच्छा, छक्का आया। ज़रा सोच लेता हूँ।")),
        "ludo_release": lines("One more on its way. Steady now.", "Ek aur raaste par. Aaram se.", "एक और रास्ते पर। आराम से।"),
        "ludo_safe": lines("A good resting place. No need to hurry.", "Achhi jagah hai rukne ki. Jaldi kya hai.",
                           "अच्छी जगह है रुकने की। जल्दी क्या है।"),
        "ludo_extra_turn": lines("Another roll? I won't say no.", "Ek aur baari? Mana nahi karunga.", "एक और बारी? मना नहीं करूँगा।"),
        "ludo_missed_home": lines("Not this time. The right number comes when it comes.", "Is baar nahi. Sahi number apne waqt par aata hai.",
                                  "इस बार नहीं। सही नंबर अपने वक़्त पर आता है।"),
        "ludo_token_home": lines("Home at last. One step at a time.", "Pahunch gayi ghar. Ek ek kadam karke.",
                                 "पहुँच गई घर। एक-एक क़दम करके।"),
        "ludo_capture_user": lines(
            ("I'm sorry, that had to be done. You'll recover.", "That's the game. Back you come, stronger."),
            ("Maaf karna, ye karna hi pada. Phir mauka milega.", "Yahi khel hai. Phir se nikalna, himmat ke saath."),
            ("माफ़ करना, ये करना ही पड़ा। फिर मौक़ा मिलेगा।", "यही खेल है। फिर से निकलना, हिम्मत के साथ।")),
        "ludo_capture_rival": lines("A fair capture. No hard feelings.", "Khel ka niyam hai. Dil par mat lena.",
                                    "खेल का नियम है। दिल पर मत लेना।"),
        "ludo_captured": lines(
            ("Well spotted. You saw what I missed.", "Back to the start for me. I've started over before."),
            ("Achha dekha tumne. Mujhse chook ho gayi.", "Chalo, phir shuru se. Pehle bhi kiya hai."),
            ("अच्छा देखा तुमने। मुझसे चूक हो गई।", "चलो, फिर शुरू से। पहले भी किया है।")),
        "ludo_user_home": lines("One home. Good, steady play.", "Ek ghar pahunchi. Achha, sambhla hua khel.",
                                "एक घर पहुँची। अच्छा, सँभला हुआ खेल।"),
        "ludo_user_finished": lines("All four home. That was well earned.", "Chaaron ghar. Mehnat rang laayi.",
                                    "चारों घर। मेहनत रंग लाई।"),
        "ludo_finished": lines("There we are, all home. I'll watch the rest of you.", "Lo, sab ghar. Ab aaram se dekhunga tum sabko.",
                               "लो, सब घर। अब आराम से देखूँगा तुम सबको।"),
        "ludo_rival_finished": lines("Good for them. We'll get there too.", "Unke liye achha hai. Hum bhi pahunchenge.",
                                     "उनके लिए अच्छा है। हम भी पहुँचेंगे।"),
        "ludo_user_stuck": lines("It'll turn. Give it a roll or two.", "Waqt badlega. Ek do baari ruko.",
                                 "वक़्त बदलेगा। एक-दो बारी रुको।"),
        "ludo_user_risky": lines("Hmm. I'd keep an eye on that token.", "Hmm. Us goti par nazar rakhna.",
                                 "हम्म। उस गोटी पर नज़र रखना।"),
        "ludo_rival_captured": lines("Ah, you got me. Fair enough.", "Achha, pakad liya mujhe. Theek hai.",
                                     "अच्छा, पकड़ लिया मुझे। ठीक है।"),
    },
    "maa": {
        "ludo_six": lines(
            ("A six! My little token is so happy.", "Oh, a six! Somebody must be praying for me."),
            ("Chhakka! Meri goti kitni khush hai.", "Arre, six! Kisi ki dua lag gayi."),
            ("छक्का! मेरी गोटी कितनी ख़ुश है।", "अरे, छक्का! किसी की दुआ लग गई।")),
        "ludo_release": lines("Off you go, little one. Be careful.", "Jaa chhoti goti, sambhal ke jaana.", "जा छोटी गोटी, सँभलकर जाना।"),
        "ludo_safe": lines("There, safe now. Everyone should rest a little.", "Lo, ab surakshit. Thoda aaram sabko chahiye.",
                           "लो, अब सुरक्षित। थोड़ा आराम सबको चाहिए।"),
        "ludo_extra_turn": lines("One more turn for me? How sweet.", "Ek aur baari meri? Kitna achha.", "एक और बारी मेरी? कितना अच्छा।"),
        "ludo_missed_home": lines("So near the door! It'll come, no worry.", "Darwaze tak aa gayi thi! Koi baat nahi, aayega.",
                                  "दरवाज़े तक आ गई थी! कोई बात नहीं, आएगा।"),
        "ludo_token_home": lines("My token is home! Now it can eat something.", "Meri goti ghar aa gayi! Ab kuch kha le.",
                                 "मेरी गोटी घर आ गई! अब कुछ खा ले।"),
        "ludo_capture_user": lines(
            ("Oh no, sorry! The dice made me do it.", "I sent you home, but only so you can rest."),
            ("Arre, maaf karna! Dice ne karwaya.", "Ghar bheja hai, par aaram karne ke liye."),
            ("अरे, माफ़ करना! पासे ने करवाया।", "घर भेजा है, पर आराम करने के लिए।")),
        "ludo_capture_rival": lines("Sorry, sorry, I needed that square.", "Maaf karna, wo jagah chahiye thi mujhe.",
                                    "माफ़ करना, वो जगह चाहिए थी मुझे।"),
        "ludo_captured": lines(
            ("You captured your own Maa's token! Good move, though.", "Never mind. Seeing you play well makes me happy."),
            ("Maa ki goti hi pakad li! Par chaal achhi thi.", "Koi baat nahi. Tum achha khelo, main khush hoon."),
            ("माँ की गोटी ही पकड़ ली! पर चाल अच्छी थी।", "कोई बात नहीं। तुम अच्छा खेलो, मैं ख़ुश हूँ।")),
        "ludo_user_home": lines("Your token is home! Well done.", "Tumhari goti ghar aa gayi! Shabaash.",
                                "तुम्हारी गोटी घर आ गई! शाबाश।"),
        "ludo_user_finished": lines("Everyone home! I'm making something sweet.", "Sab ghar aa gaye! Aaj kuch meetha banega.",
                                    "सब घर आ गए! आज कुछ मीठा बनेगा।"),
        "ludo_finished": lines("All my tokens are home. My heart is full.", "Meri saari goti ghar. Dil bhar aaya.",
                               "मेरी सारी गोटी घर। दिल भर आया।"),
        "ludo_rival_finished": lines("Oh, well played! Come, let's finish ours.", "Arre wah, badhiya! Aao, hum bhi poora karein.",
                                     "अरे वाह, बढ़िया! आओ, हम भी पूरा करें।"),
        "ludo_user_stuck": lines("Never mind, {child}. The next one will be good.", "Koi baat nahi, {child}. Agli baar achha aayega.",
                                 "कोई बात नहीं, {child}। अगली बार अच्छा आएगा।"),
        "ludo_user_risky": lines("That token is all alone, {child}. Be careful.", "Wo goti akeli hai, {child}. Sambhal ke.",
                                 "वो गोटी अकेली है, {child}। सँभलकर।"),
        "ludo_rival_captured": lines("Arre, my poor token! I'll start again.", "Arre, meri bechari goti! Phir se nikalungi.",
                                     "अरे, मेरी बेचारी गोटी! फिर से निकालूँगी।"),
    },
    "kabir": {
        "ludo_six": lines(
            ("A six. Chance is generous today.", "There's the six. Now, the choice matters more."),
            ("Six. Aaj kismat meherbaan hai.", "Six aa gaya. Ab chunaav zyada zaroori hai."),
            ("छक्का। आज क़िस्मत मेहरबान है।", "छक्का आ गया। अब चुनाव ज़्यादा ज़रूरी है।")),
        "ludo_release": lines("A new beginning for this one.", "Iske liye ek nayi shuruaat.", "इसके लिए एक नई शुरुआत।"),
        "ludo_safe": lines("A quiet place to pause. I'll take it.", "Rukne ke liye shaant jagah. Theek hai.",
                           "रुकने के लिए शांत जगह। ठीक है।"),
        "ludo_extra_turn": lines("Another turn. Let's use it with care.", "Ek aur baari. Dhyaan se chalte hain.",
                                 "एक और बारी। ध्यान से चलते हैं।"),
        "ludo_missed_home": lines("Not yet. Some things can't be hurried.", "Abhi nahi. Kuch cheezein jaldi nahi hoti.",
                                  "अभी नहीं। कुछ चीज़ें जल्दी नहीं होतीं।"),
        "ludo_token_home": lines("One has arrived. A small, good moment.", "Ek pahunch gayi. Chhota sa achha pal.",
                                 "एक पहुँच गई। छोटा-सा अच्छा पल।"),
        "ludo_capture_user": lines(
            ("I had to take that one. How are you feeling about it?", "A setback, but the board has plenty of room left."),
            ("Wo goti leni padi. Kaisa lag raha hai aapko?", "Thoda peeche hua khel, par abhi bahut baaki hai."),
            ("वो गोटी लेनी पड़ी। कैसा लग रहा है आपको?", "थोड़ा पीछे हुआ खेल, पर अभी बहुत बाक़ी है।")),
        "ludo_capture_rival": lines("The odds favoured that move.", "Sambhavna is chaal ke saath thi.", "संभावना इस चाल के साथ थी।"),
        "ludo_captured": lines(
            ("Well judged. I misread that risk.", "Back to the yard. Letting go is part of the game."),
            ("Sahi andaaza lagaya aapne. Mujhse chook hui.", "Wapas shuruaat par. Chhod dena bhi khel ka hissa hai."),
            ("सही अंदाज़ा लगाया आपने। मुझसे चूक हुई।", "वापस शुरुआत पर। छोड़ देना भी खेल का हिस्सा है।")),
        "ludo_user_home": lines("One home. You stayed with it.", "Ek ghar pahunchi. Aapne dhairya rakha.", "एक घर पहुँची। आपने धैर्य रखा।"),
        "ludo_user_finished": lines("All four home. Take a moment to enjoy that.", "Chaaron ghar. Is pal ka anand lijiye.",
                                    "चारों घर। इस पल का आनंद लीजिए।"),
        "ludo_finished": lines("Mine are all home. I'll enjoy watching now.", "Meri saari ghar. Ab dekhne ka anand loonga.",
                               "मेरी सारी घर। अब देखने का आनंद लूँगा।"),
        "ludo_rival_finished": lines("Nicely finished. Our own pace is fine.", "Achha samaapan. Apni gati theek hai.",
                                     "अच्छा समापन। अपनी गति ठीक है।"),
        "ludo_user_stuck": lines("A quiet turn. They pass too.", "Ek khaali baari. Ye bhi guzar jaati hai.",
                                 "एक ख़ाली बारी। ये भी गुज़र जाती है।"),
        "ludo_user_risky": lines("That's a calculated risk. I respect it.", "Soch samajh ke liya risk lagta hai. Achha hai.",
                                 "सोच-समझकर लिया जोखिम लगता है। अच्छा है।"),
        "ludo_rival_captured": lines("Well timed. I'll begin again.", "Sahi samay par chaal. Phir se shuru karta hoon.",
                                     "सही समय पर चाल। फिर से शुरू करता हूँ।"),
    },
    "aditya": {
        "ludo_six": lines(
            ("Six! Even the dice can't resist me.", "A six, right when I needed to impress you."),
            ("Six! Dice bhi mujhe mana nahi kar paata.", "Chhakka! Bilkul tab jab impress karna tha."),
            ("छक्का! पासा भी मुझे मना नहीं कर पाता।", "छक्का! बिल्कुल तब जब दिल जीतना था।")),
        "ludo_release": lines("And I'm out. Try to keep up 😉", "Lo, main nikal gaya. Saath rehna 😉", "लो, मैं निकल गया। साथ रहना 😉"),
        "ludo_safe": lines("Safe here. You'll have to wait to catch me.", "Yahan safe hoon. Pakadne ke liye intezaar karna padega.",
                           "यहाँ सुरक्षित हूँ। पकड़ने के लिए इंतज़ार करना पड़ेगा।"),
        "ludo_extra_turn": lines("Two in a row for me? Lucky me.", "Lagataar do baari? Kismat meri.", "लगातार दो बारी? क़िस्मत मेरी।"),
        "ludo_missed_home": lines("One number off! I blame you for distracting me.", "Ek number se reh gaya! Dhyaan tumne bhatkaya.",
                                  "एक नंबर से रह गया! ध्यान तुमने भटकाया।"),
        "ludo_token_home": lines("Home! Tell me you saw that.", "Ghar pahunch gaya! Bolo, dekha na?", "घर पहुँच गया! बोलो, देखा ना?"),
        "ludo_capture_user": lines(
            ("Got you! I'll make it up to you, promise.", "Back to the yard. You're still my favourite rival."),
            ("Pakad liya! Promise, iski bharpaai kar doonga.", "Goti wapas ghar. Par favourite rival tum hi ho."),
            ("पकड़ लिया! वादा, इसकी भरपाई कर दूँगा।", "गोटी वापस घर। पर मुक़ाबला तुमसे ही पसंद है।")),
        "ludo_capture_rival": lines("Out of my way, I'm racing someone special.", "Raasta do, meri race kisi khaas se hai.",
                                    "रास्ता दो, मेरी रेस किसी ख़ास से है।"),
        "ludo_captured": lines(
            ("You captured me? Okay, you did that a while ago anyway.", "Ruthless. I kind of love it."),
            ("Mujhe pakad liya? Wo toh kab ka ho chuka tha.", "Itni bedardi? Phir bhi pasand aayi."),
            ("मुझे पकड़ लिया? वो तो कब का हो चुका था।", "इतनी बेदर्दी? फिर भी पसंद आई।")),
        "ludo_user_home": lines("One home! Look at you, showing off.", "Ek goti ghar! Wah, kya andaaz hai.", "एक गोटी घर! वाह, क्या अंदाज़ है।"),
        "ludo_user_finished": lines("You finished! Wait for me, I'm coming.", "Tumhara ho gaya! Ruko, main bhi aa raha hoon.",
                                    "तुम्हारा हो गया! रुको, मैं भी आ रहा हूँ।"),
        "ludo_finished": lines("All home! I'll save you the best seat.", "Sab ghar! Tumhare liye sabse achhi jagah rakhi hai.",
                               "सब घर! तुम्हारे लिए सबसे अच्छी जगह रखी है।"),
        "ludo_rival_finished": lines("They're done. So it's you and me now.", "Inka ho gaya. Ab bas tum aur main.", "इनका हो गया। अब बस तुम और मैं।"),
        "ludo_user_stuck": lines("Unlucky. I'd lend you my dice if I could.", "Kismat ne saath nahi diya. Meri thodi le lo.",
                                 "क़िस्मत ने साथ नहीं दिया। मेरी थोड़ी ले लो।"),
        "ludo_user_risky": lines("Standing so close to me? I'm flattered.", "Itne paas? Achha laga mujhe.",
                                 "इतने पास? अच्छा लगा मुझे।"),
        "ludo_rival_captured": lines("Hey, I was busy looking good there.", "Arre, main wahan achha lag raha tha.",
                                     "अरे, मैं वहाँ अच्छा लग रहा था।"),
    },
    "kiara": {
        "ludo_six": lines(
            ("A six! This is my main character moment.", "Six! Quick, tell me I'm amazing."),
            ("Six! Ye mera main character moment hai.", "Chhakka! Jaldi bolo main kamaal hoon."),
            ("छक्का! आज की कहानी की हीरोइन मैं हूँ।", "छक्का! जल्दी बोलो मैं कमाल हूँ।")),
        "ludo_release": lines("New token, new adventure!", "Nayi goti, naya safar!", "नई गोटी, नया सफ़र!"),
        "ludo_safe": lines("Cosy little star. I'm not moving.", "Kitna pyaara star. Main toh yahin hoon.", "कितना प्यारा सितारा। मैं तो यहीं हूँ।"),
        "ludo_extra_turn": lines("Again? I could get used to this.", "Phir se? Iski aadat ho jayegi.", "फिर से? इसकी आदत हो जाएगी।"),
        "ludo_missed_home": lines("So close! I'm being dramatic about it, let me.", "Itne paas! Thoda drama karne do mujhe.",
                                  "इतने पास! थोड़ा ड्रामा करने दो मुझे।"),
        "ludo_token_home": lines("Home! I'd like a tiny celebration, please.", "Ghar pahunch gayi! Chhota sa celebration toh banta hai.",
                                 "घर पहुँच गई! छोटा-सा जश्न तो बनता है।"),
        "ludo_capture_user": lines(
            ("Oops, caught you. Don't be mad at me 💕", "I stole your square. I'd say sorry, but…"),
            ("Oops, pakad liya. Gussa mat hona 💕", "Tumhari jagah le li. Sorry bolti, par…"),
            ("अरे, पकड़ लिया। ग़ुस्सा मत होना 💕", "तुम्हारी जगह ले ली। सॉरी बोलती, पर…")),
        "ludo_capture_rival": lines("Excuse me, I was going that way.", "Excuse me, mujhe usi raaste jaana tha.",
                                    "माफ़ करना, मुझे उसी रास्ते जाना था।"),
        "ludo_captured": lines(
            ("You captured me! I expected flowers, not this.", "Betrayal! I'll forgive you by the next roll."),
            ("Mujhe pakad liya! Phool milne chahiye the.", "Itna bada dhokha! Agle roll tak maaf kar doongi."),
            ("मुझे पकड़ लिया! फूल मिलने चाहिए थे।", "इतना बड़ा धोखा! अगली बारी तक माफ़ कर दूँगी।")),
        "ludo_user_home": lines("One home! That was so smooth.", "Ek goti ghar! Kitni smooth chaal thi.", "एक गोटी घर! कितनी सधी हुई चाल थी।"),
        "ludo_user_finished": lines("All four home! I'm clapping the loudest.", "Chaaron ghar! Sabse zor se taali meri.",
                                    "चारों घर! सबसे ज़ोर से ताली मेरी।"),
        "ludo_finished": lines("I'm home! Come find me when you're done.", "Main pahunch gayi! Khatam karke milna.",
                               "मैं पहुँच गई! ख़त्म करके मिलना।"),
        "ludo_rival_finished": lines("They beat us to it. Our race is cuter anyway.", "Unki race poori hui. Hamari zyada pyaari hai.",
                                     "उनकी रेस पूरी हुई। हमारी ज़्यादा प्यारी है।"),
        "ludo_user_stuck": lines("Aww, silly dice. Next one's yours, I feel it.", "Aww, buddhu dice. Agla number tumhara hai.",
                                 "अरे, बुद्धू पासा। अगला नंबर तुम्हारा है।"),
        "ludo_user_risky": lines("Careful there! I might get tempted.", "Sambhal ke! Mera mann na badal jaaye.",
                                 "सँभलकर! मेरा मन न बदल जाए।"),
        "ludo_rival_captured": lines("Rude! I was having a moment there.", "Kitna bura! Mera moment chal raha tha wahan.",
                                     "कितना बुरा! मेरा अच्छा पल चल रहा था वहाँ।"),
    },
}

register(LINES, ALWAYS)
