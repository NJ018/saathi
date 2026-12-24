// Curated writing prompts in English, Roman Hinglish and Devanagari Hindi. Chosen by date or by the user,
// never by a model. Gentle and optional; the Hindi and Hinglish avoid assuming the writer's gender and
// still need a fluent reader's review (docs/MY_DIARY.md).
const prompts = [
  ["What did you notice today that you usually walk past?", "Aaj aisi kaun si cheez dikhi jo roz nazar se chhoot jaati hai?", "आज ऐसी कौन-सी चीज़ दिखी जो रोज़ नज़र से छूट जाती है?"],
  ["What would you tell a friend who had the day you just had?", "Agar aaj jaisa din kisi dost ka hota, to uske liye aapke paas kya baat hoti?", "अगर आज जैसा दिन किसी दोस्त का होता, तो उसके लिए आपके पास क्या बात होती?"],
  ["What moment would you keep if you could put one in your pocket?", "Aaj ka kaun sa pal jeb mein rakh lene ka mann hai?", "आज का कौन-सा पल जेब में रख लेने का मन है?"],
  ["When did you feel most like yourself today?", "Aaj kis waqt sabse zyada apne jaisa mehsoos hua?", "आज किस वक़्त सबसे ज़्यादा अपने जैसा महसूस हुआ?"],
  ["What made today feel a little lighter?", "Aaj kis baat ne din ko thoda halka bana diya?", "आज किस बात ने दिन को थोड़ा हल्का बना दिया?"],
  ["What could you set aside until tomorrow?", "Kaun si baat kal tak ke liye ek taraf rakhi ja sakti hai?", "कौन-सी बात कल तक के लिए एक तरफ़ रखी जा सकती है?"],
  ["Who made your day easier, and how?", "Aaj kisne aapka din aasaan banaya, aur kaise?", "आज किसने आपका दिन आसान बनाया, और कैसे?"],
  ["What surprised you about how you felt today?", "Aaj apni feelings ke baare mein kis baat ne aapko hairaan kiya?", "आज अपनी भावनाओं के बारे में किस बात ने आपको हैरान किया?"],
  ["What would make tomorrow morning a little gentler?", "Kal ki subah thodi aur sukoon bhari kaise ho sakti hai?", "कल की सुबह थोड़ी और सुकून भरी कैसे हो सकती है?"],
  ["What’s one thing you did today that you want to give yourself credit for?", "Aaj aapne aisa kya kiya jiske liye khud ko shabaashi deni chahiye?", "आज आपने ऐसा क्या किया जिसके लिए खुद को शाबाशी देनी चाहिए?"],
  ["What thought keeps coming back? What happens when you write it down?", "Kaun sa khayal baar-baar laut aata hai? Use likhne par kya badalta hai?", "कौन-सा ख़याल बार-बार लौट आता है? उसे लिखने पर क्या बदलता है?"],
  ["What’s something ordinary you’d like to remember?", "Aaj ki kaun si aam si baat yaad rakhne layak hai?", "आज की कौन-सी आम-सी बात याद रखने लायक है?"],
  ["When did you give yourself a moment to slow down?", "Aaj khud ko thoda thamne ka mauka kab diya?", "आज खुद को थोड़ा थमने का मौका कब दिया?"],
  ["What would you like to make more room for this week?", "Is hafte kis cheez ke liye thodi aur jagah honi chahiye?", "इस हफ़्ते किस चीज़ के लिए थोड़ी और जगह होनी चाहिए?"],
  ["What small step would move one of your goals forward this week?", "Is hafte kaun sa chhota kadam aapke kisi goal ko aage badha sakta hai?", "इस हफ़्ते कौन-सा छोटा कदम आपके किसी लक्ष्य को आगे बढ़ा सकता है?"],
  ["Which goal matters most to you right now, and why?", "Abhi aapke liye kaun sa goal sabse zyada maayne rakhta hai, aur kyon?", "अभी आपके लिए कौन-सा लक्ष्य सबसे ज़्यादा मायने रखता है, और क्यों?"],
  ["What went better than you expected recently?", "Haal hi mein kya ummeed se behtar hua?", "हाल ही में क्या उम्मीद से बेहतर हुआ?"],
  ["What’s a small win from this week that nobody else noticed?", "Is hafte ki koi chhoti si jeet, jo shayad kisi aur ne nahi dekhi?", "इस हफ़्ते की कोई छोटी-सी जीत, जो शायद किसी और ने नहीं देखी?"],
  ["Who have you been thinking about lately, and what would you say to them?", "Aajkal kiska khayal aata hai, aur unse kya kehne ka mann hai?", "आजकल किसका ख़याल आता है, और उनसे क्या कहने का मन है?"],
  ["What does a good conversation feel like for you?", "Aapke liye ek achhi baatcheet kaisi hoti hai?", "आपके लिए एक अच्छी बातचीत कैसी होती है?"],
  ["Who would you like to spend more time with, and what would you do together?", "Kiske saath zyada waqt bitane ka mann hai, aur saath mein kya karna achha lagega?", "किसके साथ ज़्यादा वक़्त बिताने का मन है, और साथ में क्या करना अच्छा लगेगा?"],
  ["What’s something you have now that you once hoped for?", "Aaj aapke paas aisa kya hai jiski kabhi sirf ummeed thi?", "आज आपके पास ऐसा क्या है जिसकी कभी सिर्फ़ उम्मीद थी?"],
  ["Which simple comfort are you glad to have today?", "Aaj kaun si chhoti si sahooliyat achhi lagi?", "आज कौन-सी छोटी-सी सुविधा अच्छी लगी?"],
  ["What do you need more of right now, and what do you need less of?", "Abhi kis cheez ki zyada zaroorat hai, aur kis cheez ki kam?", "अभी किस चीज़ की ज़्यादा ज़रूरत है, और किस चीज़ की कम?"],
  ["What’s a belief about yourself you’d like to look at again?", "Apne baare mein aisi kaun si soch hai jise phir se dekhna chahiye?", "अपने बारे में ऐसी कौन-सी सोच है जिसे फिर से देखना चाहिए?"],
  ["What did you learn this week, from a book, a person or a mistake?", "Is hafte aapne kya seekha, kisi kitaab, kisi insaan ya kisi galti se?", "इस हफ़्ते आपने क्या सीखा, किसी किताब, किसी इंसान या किसी ग़लती से?"],
  ["What’s something you’re curious about at the moment?", "Aajkal kis cheez ke baare mein aur jaanne ka mann karta hai?", "आजकल किस चीज़ के बारे में और जानने का मन करता है?"],
  ["What are you looking forward to in the coming weeks?", "Aane wale hafton mein kis baat ka intezaar hai?", "आने वाले हफ़्तों में किस बात का इंतज़ार है?"],
  ["Imagine a good day a year from now. What’s in it?", "Ek saal baad ke kisi achhe din ki kalpana kijiye. Usmein kya-kya hai?", "एक साल बाद के किसी अच्छे दिन की कल्पना कीजिए। उसमें क्या-क्या है?"],
  ["What’s one thing you’d like to try in the next few months?", "Agle kuch mahinon mein kaun si ek cheez try karne ka mann hai?", "अगले कुछ महीनों में कौन-सी एक चीज़ आज़माने का मन है?"],
];

const gratitude = [
  "Name one small thing you’re glad happened. What made it matter?",
  "Aaj ki koi ek chhoti si baat likhiye jo achhi lagi. Wo khaas kyon thi?",
  "आज की कोई एक छोटी-सी बात लिखिए जो अच्छी लगी। वह ख़ास क्यों थी?",
];

const column = language => ({ hinglish: 1, hindi: 2 })[language] ?? 0;

export const PROMPT_COUNT = prompts.length;

export function promptIndexFor(day) {
  const dayNumber = Math.floor(Date.parse(day) / 86_400_000);
  return ((dayNumber % prompts.length) + prompts.length) % prompts.length;
}

export const promptAt = (index, language) => prompts[((index % prompts.length) + prompts.length) % prompts.length][column(language)];
export const gratitudePrompt = language => gratitude[column(language)];
