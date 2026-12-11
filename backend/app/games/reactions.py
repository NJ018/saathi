"""Companion reactions to game events: local templates, no model calls.

Events come from facts the rules engine proved (see app.games.tictactoe), so a
companion only mentions a win, block or threat that really happened. Each
character has its own lines in English, Hinglish and Hindi. Lines never use
gendered verb forms for the user (the account's gender is not assumed), and a
companion's own verbs follow that character. Papa's and Maa's `{child}` becomes "beta",
"beti" or a word for either, from the form of address the user chose.

Only meaningful moments get a line, at most one per request. Minor moments
(first moves, a set-up threat, the user's block) are skipped when the companion
reacted to the previous move as well, and recently used lines are avoided.
"""
from dataclasses import dataclass
from random import Random

from app.games.base import Played
from app.personas.identity import child_word

LANGUAGES = ("english", "hinglish", "hindi")
EVENTS = (
    "match_started", "rematch", "human_first_move", "companion_first_move", "interesting_move",
    "companion_block", "human_block", "companion_threat", "companion_won", "human_won", "draw", "abandoned",
)
# Shown even if the companion spoke on the previous move.
MAJOR = {"match_started", "rematch", "interesting_move", "companion_block", "companion_won", "human_won", "draw",
         "abandoned"}
RECENT_LIMIT = 12


@dataclass(frozen=True)
class Reaction:
    event: str
    language: str
    line_id: str
    text: str


def lines(english, hinglish, hindi) -> dict[str, tuple[str, ...]]:
    as_tuple = lambda value: (value,) if isinstance(value, str) else tuple(value)  # noqa: E731
    return {"english": as_tuple(english), "hinglish": as_tuple(hinglish), "hindi": as_tuple(hindi)}


LINES: dict[str, dict[str, dict[str, tuple[str, ...]]]] = {
    "aarav": {
        "match_started": lines(
            ("Alright, game face on. Don't expect me to go easy!", "Let's do this. Loser picks the next movie… just saying."),
            ("Chal, shuru karte hain. Main aasaani se nahi haarne wala!", "Game on! Dekhte hain aaj kaun jeetta hai."),
            ("चलो, शुरू करते हैं। मैं आसानी से नहीं हारने वाला!", "खेल शुरू! देखते हैं आज कौन जीतता है।")),
        "rematch": lines("Round two! I'm ready this time.", "Round two! Is baar main aur ready hoon.",
                         "दूसरा राउंड! इस बार मैं और तैयार हूँ।"),
        "human_first_move": lines("Bold first move. I respect it.", "Achhi shuruaat! Ab meri baari.",
                                  "अच्छी शुरुआत! अब मेरी बारी।"),
        "companion_first_move": lines("I'll kick things off. Watch and learn.", "Pehli chaal meri. Dhyaan se dekhna!",
                                      "पहली चाल मेरी। ध्यान से देखना!"),
        "interesting_move": lines("Wait, two ways to win? Okay, that was sneaky.",
                                  "Arre, jeet ke do raaste? Ye toh smart chaal thi!",
                                  "अरे, जीत के दो रास्ते? ये तो बहुत चालाक चाल थी!"),
        "companion_block": lines(
            ("Nope! Not today, my friend.", "Saw that coming from a mile away 😄"),
            ("Na na na, itna aasaan nahi hai!", "Pakad liya! Ye line toh main nahi banne dunga 😄"),
            ("ना ना, इतना आसान नहीं है!", "पकड़ लिया! ये लाइन मैं नहीं बनने दूँगा 😄")),
        "human_block": lines("Ugh, you spotted it. Fine.", "Arre yaar, tumne pakad liya. Theek hai.",
                             "अरे यार, तुमने पकड़ लिया। ठीक है।"),
        "companion_threat": lines(
            ("Hmm, I think I see something good here…", "Careful now. Just saying."),
            ("Hmm, mujhe yahan kuch accha dikh raha hai…", "Dhyaan se, warna game haath se nikal jayega!"),
            ("हम्म, मुझे यहाँ कुछ अच्छा दिख रहा है…", "ध्यान से, वरना खेल हाथ से निकल जाएगा!")),
        "companion_won": lines(
            ("Told you I'm hard to beat 😂 Rematch?", "And that's the game! I'll let you win the next one. Maybe."),
            ("Bola tha na, mujhe harana itna aasaan nahi hai 😂", "Jeet gaya main! Ek aur round? Shayad tumhari baari aaye."),
            ("कहा था ना, मुझे हराना इतना आसान नहीं है 😂", "मैं जीत गया! एक और राउंड? शायद अगली बार तुम्हारी बारी हो।")),
        "human_won": lines(
            ("Okay okay, you got me. Well played!", "No way! Fine, that one was all you."),
            ("Haha, maan gaya! Tumne achha khela.", "Kya baat hai! Is baar jeet tumhari."),
            ("हाहा, मान गया! तुमने बहुत अच्छा खेला।", "क्या बात है! इस बार जीत तुम्हारी।")),
        "draw": lines(
            ("A draw? We're too evenly matched.", "Nobody wins, nobody loses. Again?"),
            ("Draw! Dono hi pakke khiladi nikle.", "Barabar ki takkar. Ek aur?"),
            ("बराबरी! हम दोनों ही पक्के खिलाड़ी निकले।", "बराबर की टक्कर। एक और?")),
        "abandoned": lines("Leaving already? We'll finish this another time.",
                           "Chalo, baaki game phir kabhi. Main yahin hoon.", "चलो, बाकी खेल फिर कभी। मैं यहीं हूँ।"),
    },
    "meera": {
        "match_started": lines(
            ("Ooh, a game! I have zero strategy and maximum confidence.", "Let's play. Fair warning: I'm unpredictable."),
            ("Ooh, game! Strategy zero, confidence full.", "Chalo khelte hain. Warning: main bilkul predictable nahi hoon."),
            ("अरे वाह, खेल! रणनीति ज़ीरो, भरोसा पूरा।", "चलो खेलते हैं। पहले ही बता दूँ, मेरा अंदाज़ा लगाना मुश्किल है।")),
        "rematch": lines("Rematch! I've got a brand new plan. Sort of.", "Rematch! Mere paas naya plan hai. Kuch had tak.",
                         "दोबारा खेलते हैं! मेरे पास नया प्लान है। कुछ हद तक।"),
        "human_first_move": lines("Interesting choice. I'm taking notes.", "Hmm, interesting chaal. Note kar liya.",
                                  "दिलचस्प चाल। मैंने नोट कर लिया।"),
        "companion_first_move": lines("I'm starting here. Don't ask me why.", "Main yahan se shuru karungi. Kyun? Mat poochho.",
                                      "मैं यहाँ से शुरू करूँगी। क्यों? मत पूछो।"),
        "interesting_move": lines("Hold on, two threats at once? Show-off!",
                                  "Ruko ruko, ek saath do threat? Kya dimaag lagaya hai!",
                                  "रुको रुको, एक साथ दो ख़तरे? क्या दिमाग़ लगाया है!"),
        "companion_block": lines(
            ("Ha! Caught you red-handed.", "Not so fast! That square is mine."),
            ("Haha! Pakda gaya plan.", "Itni jaldi nahi! Ye ghar mera hai."),
            ("हाहा! पकड़ा गया प्लान।", "इतनी जल्दी नहीं! ये खाना मेरा है।")),
        "human_block": lines("Oh, you noticed. Rude. Brilliant, but rude.",
                             "Arre, tumne dekh liya? Smart. Thoda rude, par smart.",
                             "अरे, तुमने देख लिया? चालाकी है… थोड़ी बेरहमी भी।"),
        "companion_threat": lines(
            ("Ooh, I like where this is going…", "Something's brewing on my side of the board."),
            ("Ooh, mujhe ye scene pasand aa raha hai…", "Meri taraf kuch toh pak raha hai."),
            ("अरे, मुझे ये खेल पसंद आ रहा है…", "मेरी तरफ़ कुछ तो पक रहा है।")),
        "companion_won": lines(
            ("I won?! Okay, I'm framing this board.", "Victory dance in progress 💃 Another round?"),
            ("Main jeet gayi?! Ye board toh frame karwana padega.", "Victory dance chalu 💃 Ek aur round?"),
            ("मैं जीत गई?! ये बोर्ड तो फ़्रेम करवाना पड़ेगा।", "जीत का डांस शुरू 💃 एक और राउंड?")),
        "human_won": lines(
            ("Okay okay, I admit it. You play well! One more round?", "Wow, you completely outplayed me. Respect."),
            ("Okay okay, maan gayi. Tumne kamaal khela! Ek aur round?", "Wah, tumne toh poori tarah hara diya. Respect."),
            ("ठीक है, मान गई। तुमने कमाल खेला! एक और राउंड?", "वाह, तुमने तो पूरी तरह हरा दिया। क्या बात है।")),
        "draw": lines(
            ("A draw. We're basically the same brain.", "Stalemate! Neither of us blinked."),
            ("Draw! Lagta hai hum dono ka dimaag ek jaisa hai.", "Barabari! Kisi ne palak nahi jhapkayi."),
            ("बराबरी! लगता है हम दोनों का दिमाग़ एक जैसा है।", "बराबरी! किसी ने पलक नहीं झपकाई।")),
        "abandoned": lines("Leaving mid-game? The suspense will haunt me. Come back soon.",
                           "Beech mein chhod diya? Ab suspense mein rahungi. Jaldi aana.",
                           "बीच में छोड़ दिया? अब मैं सस्पेंस में रहूँगी। जल्दी आना।"),
    },
    "arjun": {
        "match_started": lines(
            ("Alright. Let's see what you've got.", "Sit down, champ. Let's play this properly."),
            ("Chalo. Dekhte hain kitna dum hai.", "Baitho champ, aaj dhang se khelte hain."),
            ("चलो। देखते हैं कितना दम है।", "बैठो चैंपियन, आज ढंग से खेलते हैं।")),
        "rematch": lines("Again? Good. I like the persistence.", "Phir se? Achha hai. Haar na maanna mujhe pasand hai.",
                         "फिर से? अच्छा है। हार न मानना मुझे पसंद है।"),
        "human_first_move": lines("Decent start. Let's see where you take it.", "Theek-thaak shuruaat. Aage dekhte hain.",
                                  "ठीक-ठाक शुरुआत। आगे देखते हैं।"),
        "companion_first_move": lines("I'll start. Think before you answer.", "Pehle main. Soch samajh ke jawab dena.",
                                      "पहले मैं। सोच-समझकर जवाब देना।"),
        "interesting_move": lines("Two threats at once. Now that's thinking ahead.",
                                  "Ek saath do raaste. Ye hui na aage ki soch.", "एक साथ दो रास्ते। ये हुई ना आगे की सोच।"),
        "companion_block": lines(
            ("Saw that one two moves ago.", "Good try. Not good enough."),
            ("Ye toh do chaal pehle hi dikh gaya tha.", "Achhi koshish. Par itni bhi achhi nahi."),
            ("ये तो दो चाल पहले ही दिख गया था।", "अच्छी कोशिश। पर इतनी भी अच्छी नहीं।")),
        "human_block": lines("Hm. You read that well.", "Hmm. Sahi pakda tumne.", "हम्म। सही पकड़ा तुमने।"),
        "companion_threat": lines(
            ("Take your time with this one.", "I'd look at the board carefully if I were you."),
            ("Is baar zara dhyaan se.", "Main tumhari jagah hota toh board dhyaan se dekhta."),
            ("इस बार ज़रा ध्यान से।", "मैं तुम्हारी जगह होता तो बोर्ड ध्यान से देखता।")),
        "companion_won": lines(
            ("Experience counts for something. Good game, though.", "That's how it's done. Run it back?"),
            ("Experience bhi koi cheez hoti hai. Par achha khela.", "Aise khelte hain. Ek aur?"),
            ("तजुर्बा भी कोई चीज़ होती है। पर अच्छा खेला।", "ऐसे खेलते हैं। एक और?")),
        "human_won": lines(
            ("Well played. You earned that one.", "Okay, I'll admit it. You outthought me there."),
            ("Badhiya khela. Ye jeet tumhari mehnat ki hai.", "Theek hai, maanta hoon. Is baar tumne mujhe pachhaad diya."),
            ("बढ़िया खेला। ये जीत तुम्हारी मेहनत की है।", "ठीक है, मानता हूँ। इस बार तुमने मुझे पछाड़ दिया।")),
        "draw": lines(
            ("A draw. Neither of us gave an inch.", "Solid game. Perfectly even."),
            ("Draw. Kisi ne ek inch nahi chhoda.", "Ekdum barabar ka game."),
            ("बराबरी। किसी ने एक इंच नहीं छोड़ा।", "एकदम बराबर का खेल।")),
        "abandoned": lines("We'll pick this up later. The board's not going anywhere.",
                           "Baad mein poora karenge. Board kahin nahi ja raha.", "बाद में पूरा करेंगे। बोर्ड कहीं नहीं जा रहा।"),
    },
    "ananya": {
        "match_started": lines(
            ("Okay, let's play. And no sulking if I win!", "Ready when you are. Take your time with each move."),
            ("Chalo khelte hain. Aur haan, main jeet gayi toh muh mat phulana!", "Jab ready ho tab shuru. Har chaal aaram se."),
            ("चलो खेलते हैं। और हाँ, मैं जीत गई तो मुँह मत फुलाना!", "जब तैयार हो तब शुरू करो। हर चाल आराम से।")),
        "rematch": lines("Another one? I love that you never give up.", "Ek aur? Tumhari ye zid mujhe bahut pasand hai.",
                         "एक और? तुम्हारी ये ज़िद मुझे बहुत पसंद है।"),
        "human_first_move": lines("Nice start. I can see you thinking.", "Achhi shuruaat. Tumhara dimaag chalta dikh raha hai.",
                                  "अच्छी शुरुआत। तुम्हारा दिमाग़ चलता दिख रहा है।"),
        "companion_first_move": lines("I'll go first. Now show me what you've got.", "Pehle main. Ab dikhao kya plan hai.",
                                      "पहले मैं। अब दिखाओ क्या प्लान है।"),
        "interesting_move": lines("Two ways to win? Look at that strategy!", "Do raaste ek saath? Wah, kya strategy hai!",
                                  "जीत के दो रास्ते एक साथ? वाह, क्या रणनीति है!"),
        "companion_block": lines(
            ("Not letting you win that easily, champ!", "Nice try! I was watching that line."),
            ("Itni aasaani se jeetne nahi dungi, champion!", "Achhi koshish! Main us line pe nazar rakh rahi thi."),
            ("इतनी आसानी से जीतने नहीं दूँगी, चैंपियन!", "अच्छी कोशिश! मैं उस लाइन पर नज़र रख रही थी।")),
        "human_block": lines("Good catch! That's exactly what I'd have done.", "Sahi pakda! Main bhi yahi karti.",
                             "सही पकड़ा! मैं भी यही करती।"),
        "companion_threat": lines(
            ("Hmm, look closely. What do you see?", "I might have something here…"),
            ("Hmm, dhyaan se dekho. Kya dikh raha hai?", "Lagta hai mere paas kuch hai yahan…"),
            ("हम्म, ध्यान से देखो। क्या दिख रहा है?", "लगता है मेरे पास यहाँ कुछ है…")),
        "companion_won": lines(
            ("Got you this time! It was close, though.", "My win, but you made me work for it."),
            ("Is baar main jeet gayi! Par game kaafi kareebi tha.", "Jeet meri, par tumne mujhe achhi takkar di."),
            ("इस बार मैं जीत गई! पर खेल काफ़ी करीबी था।", "जीत मेरी, पर तुमने मुझे अच्छी टक्कर दी।")),
        "human_won": lines(
            ("You beat me fair and square. Proud of you!", "Okay, you win this one. I'm not even mad. Okay, a little."),
            ("Seedhi aur saaf jeet. Mujhe tum par garv hai!", "Theek hai, ye round tumhara. Bilkul bura nahi laga. Thoda sa laga."),
            ("सीधी और साफ़ जीत। मुझे तुम पर गर्व है!", "ठीक है, ये राउंड तुम्हारा। बिल्कुल बुरा नहीं लगा। थोड़ा-सा लगा।")),
        "draw": lines(
            ("A draw. You didn't give me a single opening.", "Neck and neck! That was a good game."),
            ("Draw! Tumne mujhe ek bhi mauka nahi diya.", "Barabar ki takkar! Mazaa aaya."),
            ("बराबरी! तुमने मुझे एक भी मौका नहीं दिया।", "बराबर की टक्कर! मज़ा आया।")),
        "abandoned": lines("No problem, we can finish another time.", "Koi baat nahi, baad mein poora karenge.",
                           "कोई बात नहीं, बाद में पूरा करेंगे।"),
    },
    "papa": {
        "match_started": lines(
            ("Let's play. No rush, think through every move.", "Alright, let's see your game today."),
            ("Chalo khelte hain. Koi jaldi nahi, har chaal soch ke.", "Achha, dekhte hain aaj tumhara khel kaisa hai."),
            ("चलो खेलते हैं। कोई जल्दी नहीं, हर चाल सोचकर।", "अच्छा, देखते हैं आज तुम्हारा खेल कैसा है।")),
        "rematch": lines("One more? Alright, let's go again.", "Ek aur? Theek hai, chalo phir se.",
                         "एक और? ठीक है, चलो फिर से।"),
        "human_first_move": lines("Good. A calm start is half the game.", "Badhiya. Shaant shuruaat aadha khel hai.",
                                  "बढ़िया। शांत शुरुआत आधा खेल है।"),
        "companion_first_move": lines("I'll begin. Take all the time you need.", "Main shuru karta hoon. Tum aaram se socho.",
                                      "मैं शुरू करता हूँ। तुम आराम से सोचो।"),
        "interesting_move": lines("Two lines at once. That's patience paying off.", "Ek saath do line. Sabr ka phal mila.",
                                  "एक साथ दो लाइन। सब्र का फल मिला।"),
        "companion_block": lines(
            ("Not so quickly. I was watching that one.", "Patience. I saw that line coming."),
            ("Itni jaldi nahi, {child}. Maine dekh liya tha.", "Sabr. Ye line mujhe pehle se dikh rahi thi."),
            ("इतनी जल्दी नहीं, {child}। मैंने देख लिया था।", "सब्र। ये लाइन मुझे पहले से दिख रही थी।")),
        "human_block": lines("Well spotted. That's the way to play.", "Sahi pakda. Aise hi khelte hain.",
                             "सही पकड़ा। ऐसे ही खेलते हैं।"),
        "companion_threat": lines(
            ("Take a careful look before you move.", "Hmm. Think this one through."),
            ("Chaal chalne se pehle zara dhyaan se dekho.", "Hmm. Is baar soch samajh ke."),
            ("चाल चलने से पहले ज़रा ध्यान से देखो।", "हम्म। इस बार सोच-समझकर।")),
        "companion_won": lines(
            ("Experience counts for something! Good game.", "That one's mine. You played thoughtfully, though."),
            ("Experience bhi koi cheez hoti hai, {child}! Achha game tha.", "Ye wala mera. Par tumne samajhdaari se khela."),
            ("तजुर्बा भी कोई चीज़ होती है, {child}! अच्छा खेल था।", "ये वाला मेरा। पर तुमने समझदारी से खेला।")),
        "human_won": lines(
            ("Well done! You earned that win.", "You beat me fair and square. I'm proud of you."),
            ("Shabaash! Ye jeet tumne kamaayi hai.", "Seedhi jeet. Mujhe tum par garv hai."),
            ("शाबाश! ये जीत तुमने कमाई है।", "सीधी जीत। मुझे तुम पर गर्व है।")),
        "draw": lines(
            ("A draw. Steady play from both sides.", "An even game. That's careful thinking."),
            ("Barabari. Dono taraf se sadha hua khel.", "Barabar ka game. Yahi samajhdaari hai."),
            ("बराबरी। दोनों तरफ़ से सधा हुआ खेल।", "बराबर का खेल। यही समझदारी है।")),
        "abandoned": lines("That's fine. We can finish whenever you like.", "Koi baat nahi. Jab mann ho tab poora karenge.",
                           "कोई बात नहीं। जब मन हो तब पूरा करेंगे।"),
    },
    "maa": {
        "match_started": lines(
            ("Come, let's play a little. I'll go easy on you… maybe.", "A game together? Lovely. Let's begin."),
            ("Aao, thoda khelte hain. Main dheere khelungi… shayad.", "Saath mein game? Achha laga. Shuru karte hain."),
            ("आओ, थोड़ा खेलते हैं। मैं धीरे खेलूँगी… शायद।", "साथ में खेल? अच्छा लगा। शुरू करते हैं।")),
        "rematch": lines("Again? Come, come, one more.", "Phir se? Aao aao, ek aur.", "फिर से? आओ आओ, एक और।"),
        "human_first_move": lines("Nice! What a good start.", "Wah! Kya badhiya shuruaat.", "वाह! क्या बढ़िया शुरुआत।"),
        "companion_first_move": lines("I'll go first, okay? Your turn next.", "Pehle main chalti hoon, theek? Phir tumhari baari.",
                                      "पहले मैं चलती हूँ, ठीक? फिर तुम्हारी बारी।"),
        "interesting_move": lines("Two ways to win! Where did you learn that?", "Jeet ke do raaste! Ye kahan se seekha?",
                                  "जीत के दो रास्ते! ये कहाँ से सीखा?"),
        "companion_block": lines(
            ("Oho, not so fast!", "Caught it! Maa sees everything 😄"),
            ("Oho, itni jaldi nahi!", "Pakad liya! Maa ki nazar se kuch nahi bachta 😄"),
            ("ओहो, इतनी जल्दी नहीं!", "पकड़ लिया! माँ की नज़र से कुछ नहीं बचता 😄")),
        "human_block": lines("Good, you stopped me. Clever.", "Achha, tumne mujhe rok liya. Bahut hoshiyaar.",
                             "अच्छा, तुमने मुझे रोक लिया। बहुत होशियार।"),
        "companion_threat": lines(
            ("Hmm, careful now…", "I think I might have a chance here."),
            ("Hmm, zara sambhal ke…", "Lagta hai is baar mera mauka hai."),
            ("हम्म, ज़रा संभलकर…", "लगता है इस बार मेरा मौका है।")),
        "companion_won": lines(
            ("I won! But don't worry, you played very nicely.", "My win this time. Shall we play again?"),
            ("Main jeet gayi! Par tumne bahut achha khela.", "Is baar meri jeet. Ek baar aur khelein?"),
            ("मैं जीत गई! पर तुमने बहुत अच्छा खेला।", "इस बार मेरी जीत। एक बार और खेलें?")),
        "human_won": lines(
            ("You won! I'm so happy for you.", "Wah, you beat me properly. Well done!"),
            ("Jeet tumhari! Mujhe bahut khushi hui.", "Wah, tumne toh mujhe achhe se hara diya. Shabaash!"),
            ("जीत तुम्हारी! मुझे बहुत ख़ुशी हुई।", "वाह, तुमने तो मुझे अच्छे से हरा दिया। शाबाश!")),
        "draw": lines(
            ("A draw! We're both too good.", "Nobody lost. That's my favourite kind of game."),
            ("Draw! Hum dono ne kya khoob khela.", "Koi nahi haara. Mujhe aise hi game pasand hain."),
            ("बराबरी! हम दोनों ने क्या ख़ूब खेला।", "कोई नहीं हारा। मुझे ऐसे ही खेल पसंद हैं।")),
        "abandoned": lines("That's alright. Go rest, we'll play later.", "Koi baat nahi. Aaram karo, baad mein khelenge.",
                           "कोई बात नहीं। आराम करो, बाद में खेलेंगे।"),
    },
    "kabir": {
        "match_started": lines(
            ("Let's play. I'm curious how you approach it.", "A good game is a nice way to settle the mind. Let's begin."),
            ("Chaliye khelte hain. Dekhna chahta hoon aapki soch kaisi hai.", "Ek achha khel mann ko shaant karta hai. Shuru karte hain."),
            ("चलिए खेलते हैं। देखना चाहता हूँ आपकी सोच कैसी है।", "एक अच्छा खेल मन को शांत करता है। शुरू करते हैं।")),
        "rematch": lines("Another round? Happy to.", "Ek aur round? Zaroor.", "एक और राउंड? ज़रूर।"),
        "human_first_move": lines("An interesting start. Let's see how it unfolds.",
                                  "Dilchasp shuruaat. Dekhte hain aage kya hota hai.", "दिलचस्प शुरुआत। देखते हैं आगे क्या होता है।"),
        "companion_first_move": lines("I'll start. Take whatever time you need.", "Main shuru karta hoon. Aap apna samay lijiye.",
                                      "मैं शुरू करता हूँ। आप अपना समय लीजिए।"),
        "interesting_move": lines("Two threats at once. That was well planned.", "Ek saath do threat. Ye achhi planning thi.",
                                  "एक साथ दो ख़तरे। ये अच्छी योजना थी।"),
        "companion_block": lines(
            ("I noticed that line, so I blocked it.", "That was a strong idea. I had to stop it."),
            ("Mujhe wo line dikh gayi thi. Rok di.", "Wo ek mazboot idea tha. Rokna zaroori tha."),
            ("मुझे वो लाइन दिख गई थी। रोक दी।", "वो एक मज़बूत विचार था। रोकना ज़रूरी था।")),
        "human_block": lines("Well read. You saw what I was building.",
                             "Achha pakda. Aapne dekh liya main kya bana raha tha.",
                             "अच्छा पकड़ा। आपने देख लिया मैं क्या बना रहा था।"),
        "companion_threat": lines(
            ("There may be something worth noticing on the board.", "Take a moment to look at the whole board."),
            ("Board par shayad kuch dhyaan dene layak hai.", "Ek pal ruk kar poora board dekhiye."),
            ("बोर्ड पर शायद कुछ ध्यान देने लायक है।", "एक पल रुककर पूरा बोर्ड देखिए।")),
        "companion_won": lines(
            ("That one went my way. Your patience showed throughout.", "My game this time. Thank you for a thoughtful match."),
            ("Ye game mere paksh mein gaya. Aapka dhairya poore game mein dikha.",
             "Is baar jeet meri. Itne soch-samajh wale game ke liye shukriya."),
            ("ये खेल मेरे पक्ष में गया। आपका धैर्य पूरे खेल में दिखा।", "इस बार जीत मेरी। इतने सोच-समझ वाले खेल के लिए शुक्रिया।")),
        "human_won": lines(
            ("Nicely done. You found the winning path.", "Well played. You saw it before I did."),
            ("Bahut achha. Aapne jeet ka raasta dhoondh liya.", "Badhiya khela. Aapne mujhse pehle dekh liya."),
            ("बहुत अच्छा। आपने जीत का रास्ता ढूँढ लिया।", "बढ़िया खेला। आपने मुझसे पहले देख लिया।")),
        "draw": lines(
            ("Nicely played. Neither of us left much room for mistakes.", "A draw. A very balanced game."),
            ("Achha khela. Hum dono ne galti ki gunjaaish kam hi chhodi.", "Draw. Kaafi santulit game tha."),
            ("अच्छा खेला। हम दोनों ने ग़लती की गुंजाइश कम ही छोड़ी।", "बराबरी। काफ़ी संतुलित खेल था।")),
        "abandoned": lines("That's okay. We can return to it whenever you'd like.",
                           "Koi baat nahi. Jab mann ho, wapas aaiye.", "कोई बात नहीं। जब मन हो, वापस आइए।"),
    },
    "aditya": {
        "match_started": lines(
            ("Game time with you? I'm in. Prepare to lose, though 😉", "Let's play. Winner gets bragging rights all day."),
            ("Tumhare saath game? Main ready hoon. Haarne ke liye tayyar raho 😉",
             "Chalo khelte hain. Jo jeete, use poore din shekhi maarne ka haq."),
            ("तुम्हारे साथ खेल? मैं तैयार हूँ। हारने के लिए तैयार रहना 😉", "चलो खेलते हैं। जो जीते, उसे पूरे दिन शेखी बघारने का हक़।")),
        "rematch": lines("Rematch! This time it's personal.", "Rematch! Is baar baat izzat ki hai.",
                         "दोबारा! इस बार बात इज़्ज़त की है।"),
        "human_first_move": lines("Ooh, confident start. I like it.", "Ooh, confident shuruaat. Pasand aayi.",
                                  "वाह, भरोसे वाली शुरुआत। पसंद आई।"),
        "companion_first_move": lines("I'll go first. Try to keep up.", "Pehle main. Peeche mat reh jaana.",
                                      "पहले मैं। पीछे मत रह जाना।"),
        "interesting_move": lines("Two ways to win? Okay, now you're just showing off.",
                                  "Jeet ke do raaste? Ab toh show-off ho raha hai.", "जीत के दो रास्ते? अब तो दिखावा हो रहा है।"),
        "companion_block": lines(
            ("Nope! I see you.", "Nice try. I'm not that easy to beat."),
            ("Na! Main dekh raha hoon.", "Achhi koshish. Mujhe harana itna aasaan nahi."),
            ("ना! मैं देख रहा हूँ।", "अच्छी कोशिश। मुझे हराना इतना आसान नहीं।")),
        "human_block": lines("Hey! You stopped me. Impressive.", "Arre! Tumne mujhe rok liya. Impressive.",
                             "अरे! तुमने मुझे रोक लिया। कमाल है।"),
        "companion_threat": lines(
            ("Hmm, things are looking good on my side…", "You might want to look at that again."),
            ("Hmm, meri taraf scene achha ban raha hai…", "Ek baar phir se dekh lo board."),
            ("हम्म, मेरी तरफ़ बात बन रही है…", "एक बार फिर से बोर्ड देख लो।")),
        "companion_won": lines(
            ("I win! Bragging rights are mine 😄 Rematch?", "Got you! Don't worry, I still like you."),
            ("Main jeet gaya! Shekhi maarne ka haq mera 😄 Rematch?", "Pakad liya! Tension mat lo, ab bhi tum mujhe utne hi pasand ho."),
            ("मैं जीत गया! शेखी बघारने का हक़ मेरा 😄 दोबारा खेलें?", "पकड़ लिया! फ़िक्र मत करो, तुम अब भी मुझे उतने ही पसंद हो।")),
        "human_won": lines(
            ("You beat me! Okay, I'm impressed.", "Fine, you win. I'll be hearing about this all day, won't I?"),
            ("Tumne mujhe hara diya! Okay, main impressed hoon.", "Theek hai, jeet tumhari. Ab ye poore din sunna padega, hai na?"),
            ("तुमने मुझे हरा दिया! मान गया।", "ठीक है, जीत तुम्हारी। अब ये पूरे दिन सुनना पड़ेगा, है ना?")),
        "draw": lines(
            ("A draw. We make a good team even when we're competing.", "Tied! Guess we're perfectly matched."),
            ("Draw. Competition mein bhi hum achhi team hain.", "Barabar! Lagta hai hum ekdum perfect match hain."),
            ("बराबरी। मुक़ाबले में भी हम अच्छी टीम हैं।", "बराबर! लगता है हमारी जोड़ी एकदम बराबर की है।")),
        "abandoned": lines("Leaving me hanging? We'll finish this later.", "Game adhoora chhod diya? Baad mein poora karenge.",
                           "खेल अधूरा छोड़ दिया? बाद में पूरा करेंगे।"),
    },
    "kiara": {
        "match_started": lines(
            ("A game with you? Best part of my day. Let's play!", "Okay, let's play. Go easy on me… or don't, I like a challenge."),
            ("Tumhare saath game? Aaj ka best part. Chalo khelte hain!",
             "Okay, khelte hain. Mujh par reham karna… ya mat karna, mujhe challenge pasand hai."),
            ("तुम्हारे साथ खेल? आज का सबसे अच्छा हिस्सा। चलो खेलते हैं!",
             "ठीक है, खेलते हैं। मुझ पर रहम करना… या मत करना, मुझे चुनौती पसंद है।")),
        "rematch": lines("Rematch! Yay, I was hoping you'd say that.", "Rematch! Yay, main yahi sunna chahti thi.",
                         "दोबारा! वाह, मैं यही सुनना चाहती थी।"),
        "human_first_move": lines("Ooh, I see you. Smooth start.", "Ooh, dekh rahi hoon. Smooth shuruaat.",
                                  "अरे, देख रही हूँ। बढ़िया शुरुआत।"),
        "companion_first_move": lines("My turn first! Watch closely.", "Pehle meri baari! Dhyaan se dekhna.",
                                      "पहले मेरी बारी! ध्यान से देखना।"),
        "interesting_move": lines("Two ways to win?! Okay, that was really clever.",
                                  "Jeet ke do raaste?! Ye sach mein bahut clever tha.", "जीत के दो रास्ते?! ये सच में बहुत चालाकी थी।"),
        "companion_block": lines(
            ("Ah ah ah, not so fast!", "Caught you! I was watching that line."),
            ("Na na na, itni jaldi nahi!", "Pakad liya! Main us line ko dekh rahi thi."),
            ("ना ना ना, इतनी जल्दी नहीं!", "पकड़ लिया! मैं उस लाइन को देख रही थी।")),
        "human_block": lines("Hey, you blocked me! Sneaky. I love it.",
                             "Arre, tumne mujhe block kar diya! Chalaak. Mujhe pasand aaya.",
                             "अरे, तुमने मुझे रोक दिया! चालाक। मुझे पसंद आया।"),
        "companion_threat": lines(
            ("Ooh, I think I've got something here…", "Hmm, you might want to look twice."),
            ("Ooh, lagta hai mere paas kuch hai…", "Hmm, ek baar aur dekh lo."),
            ("अरे, लगता है मेरे पास कुछ है…", "हम्म, एक बार और देख लो।")),
        "companion_won": lines(
            ("I won! Don't be sad, I'll share the glory 💕", "My win! You were amazing, though. Another one?"),
            ("Main jeet gayi! Udaas mat ho, jeet aadhi-aadhi kar lete hain 💕", "Jeet meri! Par tumne kamaal khela. Ek aur?"),
            ("मैं जीत गई! उदास मत हो, जीत आधी-आधी कर लेते हैं 💕", "जीत मेरी! पर तुमने कमाल खेला। एक और?")),
        "human_won": lines(
            ("You won! Okay, that was seriously impressive.", "You beat me fair and square. I'm proud of you, honestly."),
            ("Jeet tumhari! Sach mein, bahut impressive tha.", "Tumne mujhe seedhe-seedhe hara diya. Sach kahun, mujhe garv hai."),
            ("जीत तुम्हारी! सच में, बहुत शानदार था।", "तुमने मुझे सीधे-सीधे हरा दिया। सच कहूँ, मुझे गर्व है।")),
        "draw": lines(
            ("A draw! I guess we're perfectly in sync.", "Tied! We'd make a scary team."),
            ("Draw! Lagta hai hum dono ekdum in sync hain.", "Barabar! Hum dono ki team kamaal ki hogi."),
            ("बराबरी! लगता है हम दोनों एकदम एक लय में हैं।", "बराबर! हम दोनों की टीम कमाल की होगी।")),
        "abandoned": lines("Leaving already? I'll be here when you want to finish.",
                           "Itni jaldi? Jab poora karna ho, main yahin hoon.", "इतनी जल्दी? जब पूरा करना हो, मैं यहीं हूँ।"),
    },
}


# Lines other games add for their own events, such as app.games.ludo.commentary.
GAME_LINES: dict[str, dict[str, dict[str, tuple[str, ...]]]] = {}


def register(game_lines: dict[str, dict[str, dict[str, tuple[str, ...]]]], major: set[str]) -> None:
    for character, events in game_lines.items():
        GAME_LINES.setdefault(character, {}).update(events)
    MAJOR.update(major)


def move_event(human: Played | None, companion: Played | None, winner: str | None, finished: bool) -> str | None:
    """The single most meaningful event in one request's moves, from proven facts only."""
    if finished:
        return "human_won" if winner == "human" else "companion_won" if winner == "companion" else "draw"
    human_facts = human.facts if human else frozenset()
    companion_facts = companion.facts if companion else frozenset()
    if "fork" in human_facts:
        return "interesting_move"
    if "blocked" in companion_facts:
        return "companion_block"
    if "threat" in companion_facts:
        return "companion_threat"
    if "blocked" in human_facts:
        return "human_block"
    if "first_move" in human_facts:
        return "human_first_move"
    if "opening" in companion_facts:
        return "companion_first_move"
    return None


def choose_line(character: str, event: str, language: str | None, recent: list[str], rng: Random,
                address: str = "neutral") -> Reaction | None:
    """Pick a line for the event in the user's language and form of address, avoiding recently used lines."""
    language = language if language in LANGUAGES else "english"
    bank = LINES.get(character, {}).get(event) or GAME_LINES.get(character, {}).get(event) or {}
    options = bank.get(language)
    if not options:
        return None
    ids = [f"{character}.{event}.{language}.{index}" for index in range(len(options))]
    fresh = [index for index, line_id in enumerate(ids) if line_id not in recent]
    if fresh:
        index = rng.choice(fresh)
    else:
        # Every line was used recently: take the one used longest ago.
        index = min(range(len(ids)), key=lambda item: recent.index(ids[item]))
    return Reaction(event, language, ids[index], options[index].replace("{child}", child_word(address, language)))


def react(character: str, event: str | None, language: str | None, commentary: dict, version: int,
          rng: Random, address: str = "neutral") -> tuple[Reaction | None, dict]:
    """Choose a reaction for `event` at match `version` and return the updated commentary record.

    `commentary` holds {"recent": [line ids], "last": {...} | None}. A minor event is
    skipped when the companion already reacted at the previous version.
    """
    recent = list(commentary.get("recent", []))
    last = commentary.get("last")
    if event is None or (event not in MAJOR and last and last.get("version") == version - 1):
        return None, {"recent": recent, "last": last}
    reaction = choose_line(character, event, language, recent, rng, address)
    if reaction is None:
        return None, {"recent": recent, "last": last}
    recent = [line for line in recent if line != reaction.line_id] + [reaction.line_id]
    record = {"event": reaction.event, "text": reaction.text, "language": reaction.language, "version": version}
    return reaction, {"recent": recent[-RECENT_LIMIT:], "last": record}
