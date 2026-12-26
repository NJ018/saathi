// Home's own words in English, Hinglish and Hindi. No model writes any of it.
// The Hinglish and Hindi lines are drafts awaiting a native speaker's review (docs/HOME_DASHBOARD.md).
import { parseLocalDay } from "../dates.js";

const column = language => language === "hindi" ? 2 : language === "hinglish" ? 1 : 0;

// Hinglish speakers usually greet in English, so its greetings are the English ones.
const greetings = {
  morning: ["Good morning", "Good morning", "सुप्रभात"],
  afternoon: ["Good afternoon", "Good afternoon", "नमस्ते"],
  evening: ["Good evening", "Good evening", "शुभ संध्या"],
};

export function greetingFor(date, language = "english") {
  const hour = date.getHours();
  const period = hour >= 5 && hour < 12 ? "morning" : hour >= 12 && hour < 17 ? "afternoon" : "evening";
  return { text: greetings[period][column(language)], icon: period === "evening" ? "moon" : "sun" };
}

// [English, Hinglish, Hindi]. Ten themes: gratitude, everyday moments, growth, small wins, relationships, rest,
// self-kindness, creativity, learning and goals. Short, optional and never clinical.
export const REFLECTIONS = [
  ["What’s something ordinary you’d like to remember about today?", "Aaj ki kaunsi chhoti si baat aap yaad rakhna chahenge?", "आज की कौन-सी साधारण बात आप याद रखना चाहेंगे?"],
  ["What’s one small thing today that you’re glad happened?", "Aaj kya hua jiski aapko khushi hai, chahe chhoti si hi sahi?", "आज ऐसा क्या हुआ जिसकी आपको खुशी है, चाहे छोटी-सी ही सही?"],
  ["Who or what made today a little easier?", "Aaj kisne ya kis cheez ne aapka din thoda aasaan banaya?", "आज किसने या किस चीज़ ने आपका दिन थोड़ा आसान बनाया?"],
  ["What do you have now that you once hoped for?", "Aaj aapke paas aisa kya hai jiski kabhi aapne ummeed ki thi?", "आज आपके पास ऐसा क्या है जिसकी कभी आपने उम्मीद की थी?"],
  ["What did you notice today that you usually walk past?", "Aaj aapne kya notice kiya jis par aksar dhyaan nahi jaata?", "आज आपने ऐसा क्या देखा जिस पर आमतौर पर ध्यान नहीं जाता?"],
  ["What was the best thing you ate or drank today?", "Aaj aapne sabse achha kya khaaya ya piya?", "आज आपने सबसे अच्छा क्या खाया या पिया?"],
  ["Which part of today would you happily live again?", "Aaj ka kaunsa hissa aap khushi se phir jeena chahenge?", "आज का कौन-सा हिस्सा आप खुशी से फिर से जीना चाहेंगे?"],
  ["What sound, smell or sight stayed with you today?", "Aaj kaunsi awaaz, khushboo ya nazaara aapke saath reh gaya?", "आज कौन-सी आवाज़, खुशबू या नज़ारा आपके साथ रह गया?"],
  ["When did you feel most like yourself today?", "Aaj aap kab sabse zyada khud jaise feel kar rahe the?", "आज आप कब सबसे ज़्यादा खुद जैसा महसूस कर रहे थे?"],
  ["What did you handle today a little better than you once would have?", "Aaj aapne kya pehle se thoda behtar sambhala?", "आज आपने क्या पहले से थोड़ा बेहतर संभाला?"],
  ["What do you see differently than you did a year ago?", "Aisi kaunsi baat hai jise aap ek saal pehle se alag dekhte hain?", "ऐसी कौन-सी बात है जिसे आप एक साल पहले से अलग नज़र से देखते हैं?"],
  ["What did today teach you about what you need?", "Aaj ke din ne aapko apni zaroorat ke baare mein kya sikhaya?", "आज के दिन ने आपको अपनी ज़रूरतों के बारे में क्या सिखाया?"],
  ["What did you do today that a past version of you would be proud of?", "Aaj aapne aisa kya kiya jis par kuch samay pehle wale aap ko garv hota?", "आज आपने ऐसा क्या किया जिस पर कुछ समय पहले के आप को गर्व होता?"],
  ["What’s one thing you finished today, however small?", "Aaj aapne kya poora kiya, chahe kitna bhi chhota ho?", "आज आपने क्या पूरा किया, चाहे वह कितना भी छोटा हो?"],
  ["What did you start today that you’d been putting off?", "Aaj aapne kya shuru kiya jo kab se taal rahe the?", "आज आपने क्या शुरू किया जिसे आप कब से टाल रहे थे?"],
  ["What went right today, even if it was tiny?", "Aaj kya sahi hua, chahe bahut chhota hi kyon na ho?", "आज क्या ठीक रहा, चाहे वह बहुत छोटा ही क्यों न हो?"],
  ["Who would you like to thank, even if only in your head?", "Aap kisko thank you kehna chahenge, chahe sirf mann mein hi?", "आप किसे धन्यवाद कहना चाहेंगे, चाहे मन ही मन में?"],
  ["Which conversation today stayed with you, and why?", "Aaj ki kaunsi baatcheet aapke mann mein reh gayi, aur kyon?", "आज की कौन-सी बातचीत आपके मन में रह गई, और क्यों?"],
  ["Who would you like to spend more time with?", "Aap kiske saath aur zyada waqt bitaana chahenge?", "आप किसके साथ और ज़्यादा समय बिताना चाहेंगे?"],
  ["What’s a kindness someone showed you that you haven’t forgotten?", "Kisi ki kaunsi meharbaani aap ab tak nahi bhoole?", "किसी की कौन-सी मेहरबानी आप अब तक नहीं भूले?"],
  ["What’s something you can set aside for tomorrow?", "Aisi kaunsi cheez hai jo aap kal ke liye chhod sakte hain?", "ऐसी कौन-सी चीज़ है जिसे आप कल के लिए छोड़ सकते हैं?"],
  ["What helps you slow down when the day feels full?", "Jab din bahut bhara-bhara lage, tab aapko dheema hone mein kya madad karta hai?", "जब दिन बहुत भरा-भरा लगे, तब आपको धीमा होने में क्या मदद करता है?"],
  ["What would a restful evening look like tonight?", "Aaj ki shaam aaraam se bitaane ke liye kya kar sakte hain?", "आज की शाम आराम से बिताने के लिए क्या कर सकते हैं?"],
  ["What did you notice when you gave yourself a moment to slow down?", "Jab aapne khud ko ek pal rukne diya, tab aapne kya mehsoos kiya?", "जब आपने खुद को एक पल रुकने दिया, तब आपने क्या महसूस किया?"],
  ["What’s one small kindness you can give yourself today?", "Aaj aap khud ke saath kaunsi chhoti si meharbaani kar sakte hain?", "आज आप खुद के साथ कौन-सी छोटी-सी मेहरबानी कर सकते हैं?"],
  ["What would you say to a friend who had the day you had?", "Agar kisi dost ka din aapke jaisa hota, to aap use kya kehte?", "अगर किसी दोस्त का दिन आपके जैसा होता, तो आप उससे क्या कहते?"],
  ["Where could you go a little easier on yourself this week?", "Is hafte aap khud par kahan thodi narmi baratna chahenge?", "इस हफ़्ते आप खुद के साथ कहाँ थोड़ी नरमी बरतना चाहेंगे?"],
  ["What’s something about yourself you’re quietly glad of?", "Apne baare mein aisi kaunsi baat hai jis par aap mann hi mann khush hain?", "अपने बारे में ऐसी कौन-सी बात है जिस पर आप मन ही मन खुश हैं?"],
  ["If today were a picture, what would be in it?", "Agar aaj ka din ek tasveer hota, to usmein kya hota?", "अगर आज का दिन एक तस्वीर होता, तो उसमें क्या होता?"],
  ["What would you like to make, just for the fun of it?", "Aisi kaunsi cheez hai jo aap bas mazze ke liye banana chahenge?", "ऐसी कौन-सी चीज़ है जो आप बस मज़े के लिए बनाना चाहेंगे?"],
  ["What idea has been on your mind lately?", "Aajkal aapke mann mein kaunsa idea ghoom raha hai?", "आजकल आपके मन में कौन-सा विचार घूम रहा है?"],
  ["What colour would you give today, and why?", "Aaj ke din ko aap kaunsa rang denge, aur kyon?", "आप आज के दिन को कौन-सा रंग देंगे, और क्यों?"],
  ["What’s one new thing you learned today?", "Aaj aapne kaunsi nayi baat seekhi?", "आज आपने कौन-सी नई बात सीखी?"],
  ["What’s a question you’d like to know the answer to?", "Aisa kaunsa sawaal hai jiska jawaab aap jaanna chahenge?", "ऐसा कौन-सा सवाल है जिसका जवाब आप जानना चाहेंगे?"],
  ["What are you slowly getting better at?", "Aisi kaunsi cheez hai jismein aap dheere-dheere behtar ho rahe hain?", "ऐसी कौन-सी चीज़ है जिसमें आप धीरे-धीरे बेहतर हो रहे हैं?"],
  ["Who taught you something useful, and what was it?", "Kisne aapko koi kaam ki baat sikhayi, aur woh kya thi?", "किसने आपको कोई काम की बात सिखाई, और वह क्या थी?"],
  ["What’s one step, however small, toward something you want?", "Jo aap chahte hain, uski taraf ek chhota sa kadam kya ho sakta hai?", "आप जो चाहते हैं, उसकी ओर एक छोटा-सा कदम क्या हो सकता है?"],
  ["What would make tomorrow feel a little lighter?", "Kal ko thoda halka banaane mein kya madad karega?", "कल को थोड़ा हल्का बनाने में क्या मदद करेगा?"],
  ["What are you looking forward to this week?", "Is hafte aap kis baat ka intezaar kar rahe hain?", "इस हफ़्ते आप किस बात का इंतज़ार कर रहे हैं?"],
  ["What matters to you most this month?", "Is mahine aapke liye sabse zyada kya maayne rakhta hai?", "इस महीने आपके लिए सबसे ज़्यादा क्या मायने रखता है?"],
  ["What made you smile today?", "Aaj kis baat par aap muskuraaye?", "आज किस बात पर आप मुस्कुराए?"],
  ["What would you like to carry with you into tomorrow?", "Aaj ki kaunsi baat aap kal tak saath le jaana chahenge?", "आज की कौन-सी बात आप कल तक साथ ले जाना चाहेंगे?"],
];

// Whole days since 1 January 1970 for a local `YYYY-MM-DD`, counted in UTC so daylight saving never shifts it.
export function dayNumber(day) {
  if (!parseLocalDay(day)) return 0;
  const [year, month, date] = day.split("-").map(Number);
  return Math.floor(Date.UTC(year, month - 1, date) / 86_400_000);
}

// The same question all through a local day, a different one the next; each returns every 42 days.
export function reflectionFor(day, language = "english") {
  const row = REFLECTIONS[((dayNumber(day) % REFLECTIONS.length) + REFLECTIONS.length) % REFLECTIONS.length];
  return { text: row[column(language)] || row[0], lang: language === "hindi" ? "hi" : language === "hinglish" ? "hi-Latn" : "en" };
}
