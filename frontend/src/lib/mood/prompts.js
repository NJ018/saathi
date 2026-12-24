// Reflection prompts for Mood Insights in English, Roman Hinglish and Devanagari Hindi. Chosen by date or by
// the user moving on, never from moods, notes or diary text. The Hindi and Hinglish avoid assuming the
// reader's gender and still need a fluent reader's review (docs/MOOD_INSIGHTS.md#reflection-prompts).
const prompts = [
  ["What felt meaningful today?", "Aaj kaun si baat sach mein maayne rakhti lagi?", "आज कौन-सी बात सच में मायने रखती लगी?"],
  ["Was there a moment you enjoyed?", "Kya aaj koi pal achha laga?", "क्या आज कोई पल अच्छा लगा?"],
  ["Is there something you could give yourself permission to leave unfinished?", "Kya koi kaam hai jise adhoora chhodne ki ijaazat khud ko di ja sakti hai?", "क्या कोई काम है जिसे अधूरा छोड़ने की इजाज़त ख़ुद को दी जा सकती है?"],
  ["What did your body need today?", "Aaj aapke shareer ko kis cheez ki zaroorat thi?", "आज आपके शरीर को किस चीज़ की ज़रूरत थी?"],
  ["When in the day did you feel most at ease?", "Din mein kab sabse zyada sukoon mehsoos hua?", "दिन में कब सबसे ज़्यादा सुकून महसूस हुआ?"],
  ["Which feeling did you notice but not have time for?", "Kaun si feeling mehsoos hui, par uske liye waqt nahi mila?", "कौन-सी भावना महसूस हुई, पर उसके लिए वक़्त नहीं मिला?"],
  ["What helped, even a little?", "Kis cheez ne thodi si bhi madad ki?", "किस चीज़ ने थोड़ी-सी भी मदद की?"],
  ["What would you like to put down before you sleep?", "Sone se pehle kis baat ko ek taraf rakh dena achha lagega?", "सोने से पहले किस बात को एक तरफ़ रख देना अच्छा लगेगा?"],
  ["Who or what gave you a reason to smile recently?", "Haal hi mein kisne ya kis baat ne muskurane ki wajah di?", "हाल ही में किसने या किस बात ने मुस्कुराने की वजह दी?"],
  ["What feels heavy, and how much of it is yours to carry?", "Kya baat bhaari lag rahi hai, aur uska kitna hissa sach mein aapka hai?", "क्या बात भारी लग रही है, और उसका कितना हिस्सा सच में आपका है?"],
  ["What would a kind word to yourself sound like right now?", "Abhi khud se ek narm baat kehni ho, to wo kya hogi?", "अभी ख़ुद से एक नरम बात कहनी हो, तो वह क्या होगी?"],
  ["What’s one thing you’re looking forward to?", "Kis ek cheez ka intezaar hai?", "किस एक चीज़ का इंतज़ार है?"],
  ["When did you last feel rested? What was different then?", "Aakhri baar kab aaraam mehsoos hua tha? Tab kya alag tha?", "आख़िरी बार कब आराम महसूस हुआ था? तब क्या अलग था?"],
  ["What would make the next hour a little easier?", "Agla ek ghanta thoda aasaan kaise ho sakta hai?", "अगला एक घंटा थोड़ा आसान कैसे हो सकता है?"],
  ["What did you handle better than you expected?", "Kaun si baat ummeed se behtar sambhli?", "कौन-सी बात उम्मीद से बेहतर सँभली?"],
  ["What small comfort could you give yourself today?", "Aaj khud ko kaun si chhoti si rahat di ja sakti hai?", "आज ख़ुद को कौन-सी छोटी-सी राहत दी जा सकती है?"],
  ["What did you need to hear today?", "Aaj aapko kya sunne ki zaroorat thi?", "आज आपको क्या सुनने की ज़रूरत थी?"],
  ["What’s taking up the most room in your mind?", "Abhi mann mein sabse zyada jagah kis baat ne li hui hai?", "अभी मन में सबसे ज़्यादा जगह किस बात ने ली हुई है?"],
  ["What have you noticed about your feelings this week?", "Is hafte apni feelings ke baare mein kya dhyaan mein aaya?", "इस हफ़्ते अपनी भावनाओं के बारे में क्या ध्यान में आया?"],
  ["Which part of today would you like to remember?", "Aaj ka kaun sa hissa yaad rakhne ka mann hai?", "आज का कौन-सा हिस्सा याद रखने का मन है?"],
  ["What limit would protect your energy this week?", "Is hafte kaun si seema aapki energy bacha sakti hai?", "इस हफ़्ते कौन-सी सीमा आपकी ऊर्जा बचा सकती है?"],
  ["Is there something you’d like to say that hasn’t been said yet?", "Aisi kaun si baat hai jo kehne ka mann hai, par abhi tak kahi nahi gayi?", "ऐसी कौन-सी बात है जो कहने का मन है, पर अभी तक कही नहीं गई?"],
  ["What gave you energy today, and what took it?", "Aaj kis cheez ne energy di, aur kisne li?", "आज किस चीज़ ने ऊर्जा दी, और किसने ली?"],
  ["If today had a colour, what would it be?", "Agar aaj ka koi rang hota, to kaun sa hota?", "अगर आज का कोई रंग होता, तो कौन-सा होता?"],
];

const column = language => ({ hinglish: 1, hindi: 2 })[language] ?? 0;

export const PROMPT_COUNT = prompts.length;

// The same prompt all day, a different one the next.
export function promptIndexFor(day) {
  const dayNumber = Math.floor(Date.parse(day) / 86_400_000);
  return ((dayNumber % prompts.length) + prompts.length) % prompts.length;
}

export const promptAt = (index, language) => prompts[((index % prompts.length) + prompts.length) % prompts.length][column(language)];
