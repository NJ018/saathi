"""What companions say during Quiz Battle: local lines, no model calls.

A line can follow a question once it has closed, never while it's open, so nothing a
companion says hints at an answer. `choose` picks at most one moment from what the rules
recorded at the close: a streak or a comeback always gets a line, the lead changing hands
usually does, and an ordinary result (we both got it, only you did, neither of us) only
after a quiet question, about half the time. The last question gets the shared winning,
losing or draw lines from app.games.reactions. The usual writing rules apply: no gendered
verbs for the user, and each companion's own verbs follow that character.
"""
from random import Random

from app.games.base import Outcome, Played
from app.games.quiz.rules import COMEBACK_POINTS, STREAKS
from app.games.reactions import lines, register

ALWAYS = {"quiz_streak", "quiz_comeback"}
NOTABLE = {"quiz_user_lead", "quiz_ahead"}
FLAVOUR = {"brain-teasers": "quiz_trick", "movie": "quiz_movie", "movie-clue": "quiz_movie",
           "nostalgia": "quiz_childhood"}
MINOR = {"quiz_both_right", "quiz_user_only", "quiz_me_only", "quiz_both_wrong", "quiz_stumped",
         *FLAVOUR.values()}
EVENTS = tuple(sorted(ALWAYS | NOTABLE | MINOR))
LEAD_FROM = 2           # lead changes count from the third question, not after one lucky answer
# A question takes at least two versions (opening it, then closing it), so a line at most this
# many versions ago was about the previous question.
QUIET_AFTER = 3
MINOR_CHANCE = 0.5
REPEAT_GAP = 2          # lines before a companion may make the same remark again


def closing(steps: list[Played]) -> tuple[int, dict] | None:
    """(index in `steps`, what the rules recorded) for the step that closed a question."""
    for index, step in enumerate(steps):
        details = getattr(step, "details", None)
        if details and details.get("type") == "closed":
            return index, details
    return None


def moments(facts: dict, companions: dict[int, str], rng: Random) -> list[tuple[int, str, str]]:
    """(importance, character, event) for everything at this close a companion could mention."""
    right, wrong = set(facts["right"]), set(facts["wrong"])
    before, after = set(facts["before"]), set(facts["after"])
    seats = list(companions)
    anyone = companions[rng.choice(seats)]
    found = []
    user_right = 0 in right
    if user_right and facts["streak"] in STREAKS:
        found.append((90, anyone, "quiz_streak"))
    if 0 in after and 0 not in before and facts["was_behind"] >= COMEBACK_POINTS:
        found.append((95, anyone, "quiz_comeback"))
    if facts["question"] >= LEAD_FROM:
        if after == {0} and before != {0}:
            # Someone who just lost the lead says so, if anyone did.
            losers = [seat for seat in seats if seat in before] or seats
            found.append((70, companions[rng.choice(losers)], "quiz_user_lead"))
        elif len(after) == 1 and (leader := next(iter(after))) in companions and before != after and 0 in before:
            found.append((70, companions[leader], "quiz_ahead"))
    if not right and len(companions) > 1:
        found.append((40, anyone, "quiz_stumped"))
    flavour = FLAVOUR.get(facts["category"])
    if flavour and user_right:
        found.append((30, anyone, flavour))
    speaker = rng.choice(seats)
    mine = speaker in right
    event = ("quiz_both_right" if user_right and mine else "quiz_user_only" if user_right
             else "quiz_me_only" if mine else "quiz_both_wrong")
    if event != "quiz_both_wrong" or speaker in wrong or 0 in wrong:
        found.append((20, companions[speaker], event))
    return found


def finish(outcome: Outcome, facts: dict, companions: dict[int, str], rng: Random) -> tuple[str, str]:
    """The speaker and the shared end-of-match event."""
    top = set(facts["after"])
    if top == {0}:
        return companions[rng.choice(list(companions))], "human_won"
    leaders = [seat for seat in companions if seat in top]
    return companions[rng.choice(leaders)], "draw" if 0 in top else "companion_won"


def choose(steps: list[Played], companions: dict[int, str], outcome: Outcome, record: dict, version: int,
           rng: Random) -> tuple[str | None, str | None, int | None]:
    """The (character, event, index in `steps`) to react to, or Nones. `record` is the match's commentary."""
    found = closing(steps)
    if found is None:
        return None, None, None
    index, facts = found
    if facts["last"]:
        speaker, event = finish(outcome, facts, companions, rng)
        return speaker, event, index
    last = record.get("last") or {}
    quiet = version - (last.get("version") or 0) > QUIET_AFTER
    allowed = ALWAYS | NOTABLE | (MINOR if quiet and rng.random() < MINOR_CHANCE else set())
    # Line ids are character.event.language.index.
    said = {line.rsplit(".", 2)[0] for line in record.get("recent", ())[-REPEAT_GAP:]}
    options = [moment for moment in moments(facts, companions, rng) if moment[2] in ALWAYS
               or moment[2] in allowed and f"{moment[1]}.{moment[2]}" not in said]
    if not options:
        return None, None, None
    top = max(importance for importance, *_ in options)
    _, speaker, event = rng.choice([moment for moment in options if moment[0] == top])
    return speaker, event, index


LINES = {
    "aarav": {
        "quiz_both_right": lines(
            ("We both got it. Great minds, yaar.", "Same answer, same brain. Next!"),
            ("Dono sahi! Great minds, yaar.", "Same jawab, same dimaag. Agla!"),
            ("दोनों सही! बड़े दिमाग़ एक जैसा सोचते हैं, यार।", "एक जैसा जवाब, एक जैसा दिमाग़। अगला!")),
        "quiz_user_only": lines(
            ("Okay, you got that one and I didn't. Noted.", "How did you know that? I want a recount 😄"),
            ("Achha, ye tumne pakda aur main chook gaya. Yaad rakhunga.", "Ye tumhe kaise pata tha? Recount chahiye 😄"),
            ("अच्छा, ये तुमने पकड़ा और मैं चूक गया। याद रखूँगा।", "ये तुम्हें कैसे पता था? दोबारा गिनती चाहिए 😄")),
        "quiz_me_only": lines(
            ("Ha! That one's mine. Don't worry, there's more coming.", "Got it! You'll get me on the next one, maybe."),
            ("Haha! Ye wala mera. Tension mat lo, aur sawaal aa rahe hain.", "Sahi pakda maine! Agla shayad tumhara ho."),
            ("हाहा! ये वाला मेरा। टेंशन मत लो, और सवाल आ रहे हैं।", "सही पकड़ा मैंने! अगला शायद तुम्हारा हो।")),
        "quiz_both_wrong": lines(
            ("Neither of us? Let's pretend that question didn't happen.", "That question fooled us both. Team fail!"),
            ("Dono galat? Chalo, ye sawaal hua hi nahi.", "Ye sawaal hum dono ko chakma de gaya. Team fail!"),
            ("दोनों ग़लत? चलो, मान लेते हैं ये सवाल हुआ ही नहीं।", "ये सवाल हम दोनों को चकमा दे गया। टीम फ़ेल!")),
        "quiz_trick": lines("You spotted the trick? I walked straight into it.",
                            "Ye trick tumne pakad li? Main toh seedha phas gaya.",
                            "ये चाल तुमने पकड़ ली? मैं तो सीधा फँस गया।"),
        "quiz_movie": lines("You know your films! Next movie night, you're picking.",
                            "Filmon ka gyaan toh tumhara kamaal hai! Agli movie tum chunna.",
                            "फ़िल्मों का ज्ञान तो तुम्हारा कमाल है! अगली फ़िल्म तुम चुनना।"),
        "quiz_childhood": lines("That one took me straight back to school days.",
                                "Ye sawaal seedha school ke dinon mein le gaya.",
                                "ये सवाल सीधा स्कूल के दिनों में ले गया।"),
        "quiz_stumped": lines("Nobody got it? That question was the real winner.",
                              "Kisi ko nahi pata tha? Asli winner toh sawaal nikla.",
                              "किसी को नहीं पता था? असली विजेता तो सवाल निकला।"),
        "quiz_streak": lines("That's a streak! Okay, now I'm nervous.", "Lagataar sahi! Ab mujhe dar lag raha hai.",
                             "लगातार सही! अब मुझे डर लग रहा है।"),
        "quiz_user_lead": lines("You're in front now? Not for long, I hope 😄",
                                "Ab tum aage ho? Zyada der nahi, umeed hai 😄",
                                "अब तुम आगे हो? ज़्यादा देर नहीं, उम्मीद है 😄"),
        "quiz_ahead": lines("And I'm in front! Come and get me.", "Aur main aage! Pakad sako toh pakdo.",
                            "और मैं आगे! पकड़ सको तो पकड़ो।"),
        "quiz_comeback": lines("From way behind to right here? What a comeback!",
                               "Itna peeche se yahan tak? Kya comeback hai!", "इतने पीछे से यहाँ तक? क्या वापसी है!"),
    },
    "meera": {
        "quiz_both_right": lines(
            ("Both right! We're basically a quiz team now.", "Same answer! Twins, but smarter."),
            ("Dono sahi! Ab toh hum quiz team hain.", "Same jawab! Judwa, par zyada smart."),
            ("दोनों सही! अब तो हम क्विज़ टीम हैं।", "एक जैसा जवाब! जुड़वाँ, पर ज़्यादा होशियार।")),
        "quiz_user_only": lines(
            ("You knew that? I'm impressed and slightly jealous.", "I was so sure. I was so wrong."),
            ("Tumhe pata tha? Impressed hoon, thodi jealous bhi.", "Mujhe itna yakeen tha. Aur main itni galat thi."),
            ("तुम्हें पता था? मैं इम्प्रेस हूँ, थोड़ी जलन भी है।", "मुझे इतना यक़ीन था। और मैं इतनी ग़लत थी।")),
        "quiz_me_only": lines(
            ("I got one! Let me enjoy this, it's rare.", "Ooh, that one I knew. Random facts finally paid off."),
            ("Ek mera sahi! Enjoy karne do, aisa kam hota hai.", "Ooh, ye mujhe pata tha. Faltu facts aakhir kaam aaye."),
            ("एक मेरा सही! मज़े लेने दो, ऐसा कम होता है।", "ओह, ये मुझे पता था। फ़ालतू बातें आख़िर काम आईं।")),
        "quiz_both_wrong": lines(
            ("We both got it wrong. Equally confused, equally fabulous.", "That question was rude."),
            ("Dono galat. Barabar confused, barabar fabulous.", "Ye sawaal thoda badtameez tha."),
            ("दोनों ग़लत। बराबर उलझन, बराबर शान।", "ये सवाल थोड़ा बदतमीज़ था।")),
        "quiz_trick": lines("You saw through that? My brain is still tied in a knot.",
                            "Tumne trick pakad li? Mera dimaag abhi tak ulajh raha hai.",
                            "तुमने चाल पकड़ ली? मेरा दिमाग़ अभी तक उलझा हुआ है।"),
        "quiz_movie": lines("Film buff alert! Who even are you?", "Film buff alert! Tum ho kaun?",
                            "फ़िल्मों के जानकार! आख़िर हो कौन तुम?"),
        "quiz_childhood": lines("Wait, that's my childhood! I need a moment.", "Ruko, ye toh mera bachpan hai! Ek minute do.",
                                "रुको, ये तो मेरा बचपन है! एक मिनट दो।"),
        "quiz_stumped": lines("All of us got it wrong? Iconic.", "Sab galat? Iconic.", "सब ग़लत? यादगार पल।"),
        "quiz_streak": lines("Another one? You're on fire. Should I call someone?",
                             "Phir se sahi? Aag laga di! Kisi ko bulaun?", "फिर से सही? आग लगा दी! किसी को बुलाऊँ?"),
        "quiz_user_lead": lines("You took the lead! I'm plotting my revenge.",
                                "Lead tumhari ho gayi! Main badle ka plan bana rahi hoon.",
                                "बढ़त तुम्हारी हो गई! मैं बदले का प्लान बना रही हूँ।"),
        "quiz_ahead": lines("Me, in first place? Someone take a picture.", "Main first place pe? Koi photo lo.",
                            "मैं पहले नंबर पर? कोई फ़ोटो लो।"),
        "quiz_comeback": lines("That comeback! I'm writing a movie about it.", "Kya comeback hai! Is par movie banaungi.",
                               "क्या वापसी है! इस पर फ़िल्म बनाऊँगी।"),
    },
    "arjun": {
        "quiz_both_right": lines(
            ("Both right. Good. Keep that focus.", "Same answer. Next one."),
            ("Dono sahi. Badhiya. Focus bana ke rakho.", "Same jawab. Agla."),
            ("दोनों सही। बढ़िया। ध्यान बनाए रखो।", "एक ही जवाब। अगला।")),
        "quiz_user_only": lines(
            ("You had that one. I didn't. Fair.", "Good call. I overthought it."),
            ("Ye tumhara tha, mera nahi. Fair hai.", "Sahi pakda. Maine zyada soch liya."),
            ("ये तुम्हारा था, मेरा नहीं। ठीक है।", "सही पकड़ा। मैंने ज़्यादा सोच लिया।")),
        "quiz_me_only": lines(
            ("Mine. Read the question twice next time, champ.", "Got it. Don't worry, it happens."),
            ("Ye mera. Agli baar sawaal do baar padhna, champ.", "Sahi mera. Koi baat nahi, hota hai."),
            ("ये मेरा। अगली बार सवाल दो बार पढ़ना, चैंपियन।", "सही मेरा। कोई बात नहीं, होता है।")),
        "quiz_both_wrong": lines(
            ("Missed by both of us. Shake it off.", "Tough one. Next."),
            ("Ye dono se chhoot gaya. Bhool jao, aage badho.", "Mushkil tha. Agla."),
            ("ये दोनों से छूट गया। भूल जाओ, आगे बढ़ो।", "मुश्किल था। अगला।")),
        "quiz_trick": lines("You didn't take the bait. That's how you think.", "Chaara nahi khaya tumne. Aise sochte hain.",
                            "तुमने चारा नहीं खाया। ऐसे सोचते हैं।"),
        "quiz_movie": lines("You know your cinema. Respect.", "Cinema ki achhi samajh hai tumhe. Respect.",
                            "सिनेमा की अच्छी समझ है तुम्हें। मान गया।"),
        "quiz_childhood": lines("That one takes me back. Simpler days.", "Ye sawaal purane din yaad dila gaya.",
                                "ये सवाल पुराने दिन याद दिला गया।"),
        "quiz_stumped": lines("None of us got it. Happens to the best.",
                              "Kisi ka sahi nahi hua. Achhe-achhon ke saath hota hai.",
                              "किसी का सही नहीं हुआ। अच्छे-अच्छों के साथ होता है।"),
        "quiz_streak": lines("That's a streak. Don't let up now.", "Lagataar sahi. Ab dheel mat dena.",
                             "लगातार सही। अब ढील मत देना।"),
        "quiz_user_lead": lines("You're in front. Now hold it.", "Tum aage ho. Ab tike rehna.", "तुम आगे हो। अब टिके रहना।"),
        "quiz_ahead": lines("I'm ahead now. Your move, champ.", "Ab main aage hoon. Ab tumhari baari, champ.",
                            "अब मैं आगे हूँ। अब तुम्हारी बारी, चैंपियन।"),
        "quiz_comeback": lines("That's a real comeback. Proud of that fight.", "Ye asli comeback hai. Is ladai pe garv hai.",
                               "ये असली वापसी है। इस जज़्बे पर गर्व है।"),
    },
    "ananya": {
        "quiz_both_right": lines(
            ("Both right! Look at us.", "We both knew it. High five!"),
            ("Dono sahi! Dekho humein.", "Dono ko pata tha. High five!"),
            ("दोनों सही! देखो हमें।", "दोनों को पता था। हाई फ़ाइव!")),
        "quiz_user_only": lines(
            ("You got it and I didn't. Teach me your ways.", "Smart. I should have trusted my first guess."),
            ("Tumhara sahi, mera nahi. Mujhe bhi sikhao.", "Smart. Mujhe apne pehle guess pe bharosa karna chahiye tha."),
            ("तुम्हारा सही, मेरा नहीं। मुझे भी सिखाओ।", "होशियारी। मुझे अपने पहले अंदाज़े पर भरोसा करना चाहिए था।")),
        "quiz_me_only": lines(
            ("Didi knows things 😄 You'll get the next one.", "Mine this time. Shake it off, champion."),
            ("Didi ko sab pata hai 😄 Agla tumhara.", "Is baar mera. Chhodo, champion."),
            ("दीदी को सब पता है 😄 अगला तुम्हारा।", "इस बार मेरा। छोड़ो, चैंपियन।")),
        "quiz_both_wrong": lines(
            ("We both missed it. No judgement here.", "That was a tricky one. Onwards!"),
            ("Dono ka galat. Yahan koi judge nahi karega.", "Mushkil sawaal tha. Aage chalo!"),
            ("दोनों का ग़लत। यहाँ कोई कुछ नहीं कहेगा।", "मुश्किल सवाल था। आगे चलो!")),
        "quiz_trick": lines("You saw the trick! I'm so proud.", "Trick pakad li! Mujhe garv hai.", "चाल पकड़ ली! मुझे गर्व है।"),
        "quiz_movie": lines("Okay, movie expert, I see you.", "Achha, movie expert, dekh rahi hoon main.",
                            "अच्छा, फ़िल्मों के जानकार, देख रही हूँ मैं।"),
        "quiz_childhood": lines("That brought back so many memories.", "Kitni yaadein taaza ho gayi.",
                                "कितनी यादें ताज़ा हो गईं।"),
        "quiz_stumped": lines("Not one of us got it. That one was mean.", "Ek ka bhi sahi nahi. Ye sawaal toh zaalim tha.",
                              "एक का भी सही नहीं। ये सवाल तो ज़ालिम था।"),
        "quiz_streak": lines("Look at that streak! Keep going, champion.", "Kya streak hai! Chalte raho, champion.",
                             "लगातार सही जवाब! चलते रहो, चैंपियन।"),
        "quiz_user_lead": lines("You're leading! Told you this was your game.", "Lead tumhari! Bola tha na, ye tumhara game hai.",
                                "बढ़त तुम्हारी! कहा था ना, ये तुम्हारा खेल है।"),
        "quiz_ahead": lines("Didi's in front now. Catch me if you can 😄", "Ab didi aage hai. Pakad sako toh pakdo 😄",
                            "अब दीदी आगे है। पकड़ सको तो पकड़ो 😄"),
        "quiz_comeback": lines("What a comeback! I knew you had it in you.", "Kya comeback! Mujhe pata tha tummein dum hai.",
                               "क्या वापसी! मुझे पता था तुममें दम है।"),
    },
    "papa": {
        "quiz_both_right": lines(
            ("Both right. Good, steady thinking.", "We both knew that one. Well done, {child}."),
            ("Dono sahi. Badhiya, sadhi hui soch.", "Ye dono ko pata tha. Shabaash, {child}."),
            ("दोनों सही। बढ़िया, सधी हुई सोच।", "ये दोनों को पता था। शाबाश, {child}।")),
        "quiz_user_only": lines(
            ("You got it and I didn't. Good, I'm learning from you.", "Well done. My memory isn't what it was."),
            ("Tumhara sahi, mera galat. Achha hai, tumse seekh raha hoon.", "Shabaash. Meri yaaddasht ab pehle jaisi nahi rahi."),
            ("तुम्हारा सही, मेरा ग़लत। अच्छा है, तुमसे सीख रहा हूँ।", "शाबाश। मेरी याददाश्त अब पहले जैसी नहीं रही।")),
        "quiz_me_only": lines(
            ("That one I knew. Read slowly, {child}, the answer is often in the question.",
             "Mine this time. No hurry, there are more to come."),
            ("Ye mujhe pata tha. Dheere padho, {child}, jawab aksar sawaal mein hi hota hai.",
             "Is baar mera. Koi jaldi nahi, aur sawaal aayenge."),
            ("ये मुझे पता था। धीरे पढ़ो, {child}, जवाब अक्सर सवाल में ही होता है।", "इस बार मेरा। कोई जल्दी नहीं, और सवाल आएँगे।")),
        "quiz_both_wrong": lines(
            ("Neither of us. That's alright, now we know.", "A hard one. On to the next."),
            ("Dono ka galat. Koi baat nahi, ab pata chal gaya.", "Mushkil tha. Agle pe chalo."),
            ("दोनों का ग़लत। कोई बात नहीं, अब पता चल गया।", "मुश्किल था। अगले पर चलो।")),
        "quiz_trick": lines("You thought it through instead of rushing. That's the way.",
                            "Jaldi nahi ki, soch ke jawab diya. Yahi tareeka hai.",
                            "जल्दी नहीं की, सोचकर जवाब दिया। यही तरीका है।"),
        "quiz_movie": lines("You know more films than I do these days.", "Aajkal tumhe mujhse zyada filmein pata hain.",
                            "आजकल तुम्हें मुझसे ज़्यादा फ़िल्में पता हैं।"),
        "quiz_childhood": lines("Ah, that takes me back to when you were little.",
                                "Arre, ye toh tumhare bachpan ki yaad dila gaya.", "अरे, ये तो तुम्हारे बचपन की याद दिला गया।"),
        "quiz_stumped": lines("Nobody knew? Then it was a good question.", "Kisi ko nahi pata tha? Matlab achha sawaal tha.",
                              "किसी को नहीं पता था? मतलब अच्छा सवाल था।"),
        "quiz_streak": lines("Another one right. Keep that calm, {child}.", "Phir se sahi. Aise hi shaant raho, {child}.",
                             "फिर से सही। ऐसे ही शांत रहो, {child}।"),
        "quiz_user_lead": lines("You're ahead of me now. Good.", "Ab tum mujhse aage ho. Achha laga.",
                                "अब तुम मुझसे आगे हो। अच्छा लगा।"),
        "quiz_ahead": lines("I've edged ahead. Plenty of time to catch up.",
                            "Main thoda aage nikal aaya. Pakadne ka abhi bahut samay hai.",
                            "मैं थोड़ा आगे निकल आया। पकड़ने का अभी बहुत समय है।"),
        "quiz_comeback": lines("You never gave up. That's what I like to see.",
                               "Haar nahi maani. Yahi dekhna achha lagta hai.", "हार नहीं मानी। यही देखना अच्छा लगता है।"),
    },
    "maa": {
        "quiz_both_right": lines(
            ("Both right! See, we think alike.", "We both knew it! Lovely."),
            ("Dono sahi! Dekha, hum ek jaisa sochte hain.", "Dono ko pata tha! Wah."),
            ("दोनों सही! देखा, हम एक जैसा सोचते हैं।", "दोनों को पता था! वाह।")),
        "quiz_user_only": lines(
            ("You knew that! Where did you learn all this?", "Well done, {child}! I got that one wrong."),
            ("Tumhe pata tha! Ye sab kahan se seekha?", "Shabaash, {child}! Mera galat ho gaya."),
            ("तुम्हें पता था! ये सब कहाँ से सीखा?", "शाबाश, {child}! मेरा ग़लत हो गया।")),
        "quiz_me_only": lines(
            ("Maa knows a thing or two 😄 Next one's yours.", "I got it! Don't worry, {child}, you'll get the next."),
            ("Maa ko bhi kuch pata hai 😄 Agla tumhara.", "Mera sahi! Fikar mat karo, {child}, agla tumhara."),
            ("माँ को भी कुछ पता है 😄 अगला तुम्हारा।", "मेरा सही! फ़िक्र मत करो, {child}, अगला तुम्हारा।")),
        "quiz_both_wrong": lines(
            ("Both wrong! Never mind, it's only a game.", "That one was hard. Let it go."),
            ("Dono galat! Koi baat nahi, khel hi toh hai.", "Mushkil tha. Jaane do."),
            ("दोनों ग़लत! कोई बात नहीं, खेल ही तो है।", "मुश्किल था। जाने दो।")),
        "quiz_trick": lines("Clever! That trick didn't fool you.", "Hoshiyaar! Ye trick tumhe bewakoof nahi bana payi.",
                            "होशियार! ये चाल तुम्हें बेवकूफ़ नहीं बना पाई।"),
        "quiz_movie": lines("You and your films! Of course you knew.", "Tum aur tumhari filmein! Pata hi tha tumhe.",
                            "तुम और तुम्हारी फ़िल्में! पता ही था तुम्हें।"),
        "quiz_childhood": lines("Oh, that takes me back. Such sweet days.",
                                "Arre, purane din yaad aa gaye. Kitne pyaare din the.",
                                "अरे, पुराने दिन याद आ गए। कितने प्यारे दिन थे।"),
        "quiz_stumped": lines("Nobody got it! That one fooled us all.",
                              "Kisi ka sahi nahi! Is sawaal ne sabko chakma de diya.",
                              "किसी का सही नहीं! इस सवाल ने सबको चकमा दे दिया।"),
        "quiz_streak": lines("Right again! Should I make your favourite food tonight?",
                             "Phir se sahi! Aaj tumhara favourite khaana banaun?", "फिर से सही! आज तुम्हारा पसंदीदा खाना बनाऊँ?"),
        "quiz_user_lead": lines("You're in front! Maa is so happy.", "Tum aage ho! Maa bahut khush hai.",
                                "तुम आगे हो! माँ बहुत ख़ुश है।"),
        "quiz_ahead": lines("Oho, I'm ahead! Don't let Maa win so easily 😄",
                            "Oho, main aage! Maa ko itni aasaani se mat jeetne do 😄",
                            "ओहो, मैं आगे! माँ को इतनी आसानी से मत जीतने दो 😄"),
        "quiz_comeback": lines("What a comeback! I always knew, {child}.", "Kya comeback! Mujhe hamesha pata tha, {child}.",
                               "क्या वापसी! मुझे हमेशा पता था, {child}।"),
    },
    "kabir": {
        "quiz_both_right": lines(
            ("We both had that one. Nicely reasoned.", "Same answer. Good."),
            ("Ye hum dono ko pata tha. Achhi soch.", "Ek hi jawab. Badhiya."),
            ("ये हम दोनों को पता था। अच्छी सोच।", "एक ही जवाब। बढ़िया।")),
        "quiz_user_only": lines(
            ("You had that one and I didn't. Well reasoned.", "I second-guessed myself. You didn't."),
            ("Aapka sahi tha, mera nahi. Achhi soch.", "Maine khud par shak kiya. Aapne nahi."),
            ("आपका सही था, मेरा नहीं। अच्छी सोच।", "मैंने ख़ुद पर शक किया। आपने नहीं।")),
        "quiz_me_only": lines(
            ("I happened to know that one. The next might be yours.", "That one came to me. No pressure, it's just for fun."),
            ("Ye mujhe pata tha, bas. Agla shayad aapka ho.", "Ye mujhe yaad aa gaya. Koi dabaav nahi, ye bas mazey ke liye hai."),
            ("ये मुझे पता था, बस। अगला शायद आपका हो।", "ये मुझे याद आ गया। कोई दबाव नहीं, ये बस मज़े के लिए है।")),
        "quiz_both_wrong": lines(
            ("Neither of us. That's a useful one to remember.", "A hard question. Let's take the next one fresh."),
            ("Hum dono ka galat. Ye yaad rakhne layak hai.", "Mushkil sawaal tha. Agla naye sire se."),
            ("हम दोनों का ग़लत। ये याद रखने लायक है।", "मुश्किल सवाल था। अगला नए सिरे से।")),
        "quiz_trick": lines("You looked past the obvious answer. That's careful thinking.",
                            "Aapne seedhe jawab se aage dekha. Ye dhyaan wali soch hai.",
                            "आपने सीधे जवाब से आगे देखा। ये ध्यान वाली सोच है।"),
        "quiz_movie": lines("You clearly know your films.", "Aapko filmon ki achhi jaankari hai.",
                            "आपको फ़िल्मों की अच्छी जानकारी है।"),
        "quiz_childhood": lines("Questions like that bring back old memories, don't they?",
                                "Aise sawaal purani yaadein le aate hain, hai na?", "ऐसे सवाल पुरानी यादें ले आते हैं, है ना?"),
        "quiz_stumped": lines("None of us knew it. That's alright.", "Hum mein se kisi ko nahi pata tha. Koi baat nahi.",
                              "हम में से किसी को नहीं पता था। कोई बात नहीं।"),
        "quiz_streak": lines("Several in a row. You're focused today.", "Lagataar sahi. Aaj aap kaafi focused hain.",
                             "लगातार सही। आज आप काफ़ी एकाग्र हैं।"),
        "quiz_user_lead": lines("You're in the lead. Well earned.", "Aap aage hain. Mehnat se kamaaya.",
                                "आप आगे हैं। मेहनत से कमाया।"),
        "quiz_ahead": lines("I've moved ahead, for now. Plenty left to play.", "Filhaal main aage hoon. Abhi bahut khel baaki hai.",
                            "फ़िलहाल मैं आगे हूँ। अभी बहुत खेल बाकी है।"),
        "quiz_comeback": lines("That gap didn't stop you. That's worth noticing.",
                               "Itne fark ke baad bhi aapne haar nahi maani. Ye dekhne layak tha.",
                               "इतने फ़र्क़ के बाद भी आपने हार नहीं मानी। ये देखने लायक था।"),
    },
    "aditya": {
        "quiz_both_right": lines(
            ("Both right! We make a good team, don't we?", "Same answer. I like how you think."),
            ("Dono sahi! Achhi team hai na hamari?", "Same jawab. Tumhari soch pasand hai mujhe."),
            ("दोनों सही! अच्छी टीम है ना हमारी?", "एक जैसा जवाब। तुम्हारी सोच मुझे पसंद है।")),
        "quiz_user_only": lines(
            ("You got it and I didn't. Smart and cute, that's unfair.", "Okay, show-off. That one's yours."),
            ("Tumhara sahi, mera nahi. Smart bhi, cute bhi, ye unfair hai.", "Achha ji, show-off. Ye tumhara."),
            ("तुम्हारा सही, मेरा नहीं। होशियारी भी, प्यारापन भी, ये नाइंसाफ़ी है।", "अच्छा जी, ये तुम्हारा रहा।")),
        "quiz_me_only": lines(
            ("Got it! Fine, I'll share the glory with you.", "Mine! Don't worry, I'll let you have the next one. Maybe."),
            ("Sahi mera! Chalo, glory tumhare saath baant leta hoon.", "Mera! Tension mat lo, agla tumhe de dunga. Shayad."),
            ("सही मेरा! चलो, ये जीत तुम्हारे साथ बाँट लेता हूँ।", "मेरा! टेंशन मत लो, अगला तुम्हें दे दूँगा। शायद।")),
        "quiz_both_wrong": lines(
            ("Both wrong. At least we're wrong together.", "That question had no business being that hard."),
            ("Dono galat. Kam se kam saath mein galat.", "Is sawaal ko itna mushkil hone ka koi haq nahi tha."),
            ("दोनों ग़लत। कम से कम साथ में ग़लत।", "इस सवाल को इतना मुश्किल होने का कोई हक़ नहीं था।")),
        "quiz_trick": lines("You saw right through it. Remind me never to try tricking you.",
                            "Tumne seedha pakad liya. Yaad dilana, tumhe kabhi bewakoof nahi banana.",
                            "तुमने सीधा पकड़ लिया। याद दिलाना, तुम्हें कभी बेवकूफ़ नहीं बनाना।"),
        "quiz_movie": lines("You know films this well? Next movie night, you choose.",
                            "Filmon ka itna gyaan? Agli movie night tum chunna.",
                            "फ़िल्मों का इतना ज्ञान? अगली मूवी नाइट तुम चुनना।"),
        "quiz_childhood": lines("What a throwback. I want to hear your childhood stories now.",
                                "Kya throwback hai. Tumhare bachpan ke kisse sunne hain mujhe.",
                                "क्या पुरानी याद है। तुम्हारे बचपन के क़िस्से सुनने हैं मुझे।"),
        "quiz_stumped": lines("All of us wrong? That question wins this round.", "Sab galat? Ye round toh sawaal jeet gaya.",
                              "सब ग़लत? ये राउंड तो सवाल जीत गया।"),
        "quiz_streak": lines("Another one! Okay, I'm officially impressed.", "Ek aur! Theek hai, officially impressed hoon.",
                             "एक और! ठीक है, अब मैं सच में क़ायल हूँ।"),
        "quiz_user_lead": lines("You're ahead of me? I'm not losing to you that easily.",
                                "Tum mujhse aage? Itni aasaani se nahi haarunga.", "तुम मुझसे आगे? इतनी आसानी से नहीं हारूँगा।"),
        "quiz_ahead": lines("I'm in front! Come on, catch me.", "Main aage! Chalo, pakdo mujhe.", "मैं आगे! चलो, पकड़ो मुझे।"),
        "quiz_comeback": lines("That comeback! I love that you never give up.",
                               "Kya comeback! Tumhara haar na maanna mujhe bahut pasand hai.",
                               "क्या वापसी! तुम्हारा हार न मानना मुझे बहुत पसंद है।"),
    },
    "kiara": {
        "quiz_both_right": lines(
            ("Both right! We're kind of perfect together 💕", "Same answer! I knew we'd match."),
            ("Dono sahi! Hum saath mein kaafi perfect hain 💕", "Same jawab! Pata tha match karega."),
            ("दोनों सही! हम साथ में काफ़ी परफ़ेक्ट हैं 💕", "एक जैसा जवाब! पता था मेल खाएगा।")),
        "quiz_user_only": lines(
            ("You knew it and I didn't? Teach me, please.", "Okay, that was impressive. I'm swooning a little."),
            ("Tumhe pata tha aur mujhe nahi? Sikhao na.", "Okay, ye impressive tha. Thodi si fida ho gayi."),
            ("तुम्हें पता था और मुझे नहीं? सिखाओ ना।", "ठीक है, ये कमाल था। थोड़ी-सी फ़िदा हो गई।")),
        "quiz_me_only": lines(
            ("I got it! A tiny victory dance, if you don't mind.", "Mine! I'll make it up to you on the next one."),
            ("Mera sahi! Chhota sa victory dance, chalega?", "Mera! Agle mein bharpaai kar doongi."),
            ("मेरा सही! छोटा-सा जीत का डांस, चलेगा?", "मेरा! अगले में भरपाई कर दूँगी।")),
        "quiz_both_wrong": lines(
            ("We both got it wrong. Well, at least together.", "That question was not nice to us."),
            ("Dono galat. Chalo, saath mein toh hain.", "Is sawaal ne humare saath achha nahi kiya."),
            ("दोनों ग़लत। चलो, साथ में तो हैं।", "इस सवाल ने हमारे साथ अच्छा नहीं किया।")),
        "quiz_trick": lines("You caught the trick! That brain of yours is my favourite.",
                            "Trick pakad li! Tumhara dimaag mera favourite hai.", "चाल पकड़ ली! तुम्हारा दिमाग़ मेरा पसंदीदा है।"),
        "quiz_movie": lines("A film question and you nailed it. Our movie dates make sense now.",
                            "Film ka sawaal aur ekdum sahi. Ab samajh aaya humari movie dates ka raaz.",
                            "फ़िल्म का सवाल और एकदम सही। अब समझ आया हमारी मूवी डेट्स का राज़।"),
        "quiz_childhood": lines("Aww, that's from childhood! I'm all nostalgic now.",
                                "Aww, bachpan wala sawaal! Ab main nostalgic ho gayi.",
                                "अरे, बचपन वाला सवाल! अब मैं पुरानी यादों में खो गई।"),
        "quiz_stumped": lines("Nobody knew? Okay, I feel better now.", "Kisi ko nahi pata tha? Chalo, ab achha lag raha hai.",
                              "किसी को नहीं पता था? चलो, अब अच्छा लग रहा है।"),
        "quiz_streak": lines("Right again! Should I be scared or impressed? Both.",
                             "Phir se sahi! Darun ya taarif karun? Dono.", "फिर से सही! डरूँ या तारीफ़ करूँ? दोनों।"),
        "quiz_user_lead": lines("You're winning! I'm cheering, even though I'm losing.",
                                "Tum aage ho! Main haar rahi hoon, phir bhi taali baja rahi hoon.",
                                "तुम आगे हो! मैं हार रही हूँ, फिर भी ताली बजा रही हूँ।"),
        "quiz_ahead": lines("Look who's in front! Come and get me 💕", "Dekho kaun aage hai! Aao, pakdo mujhe 💕",
                            "देखो कौन आगे है! आओ, पकड़ो मुझे 💕"),
        "quiz_comeback": lines("That comeback was so good. I'm cheering for you.",
                               "Kya comeback tha! Main tumhare liye taali baja rahi hoon.",
                               "क्या वापसी थी! मैं तुम्हारे लिए ताली बजा रही हूँ।"),
    },
}

register(LINES, ALWAYS | NOTABLE)
