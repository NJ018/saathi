// Love Talk is a design preview. Everything here is written sample content for the screens:
// no engine, no question bank and no model call stand behind it, and nothing is saved.
// Partner lines follow each persona's limits: opinions about gestures in general, never a
// shared history, an offline life, jealousy or exclusivity.

export const LOVE_TALK_PACE = { reveal: 1400 };   // ms the partner "thinks" before the sample reveal; tests set 0
const art = `${import.meta.env?.BASE_URL ?? "/"}images/games/love-talk/`;

const TWO = {
  "bare-minimum": ["Bare minimum", "Special treatment"],
  flags: ["Red flag", "Green flag"],
  "cute-cringe": ["Cute", "Cringe"],
  "romantic-overrated": ["Romantic", "Overrated"],
  "sweet-too-much": ["Sweet", "Too much"],
};

export const LOVE_LANGUAGES = ["Words of affirmation", "Quality time", "Acts of service", "Thoughtful gifts", "Physical touch"];

// `pick` is the option each partner's sample answer takes, by index into `options`.
export const MODES = [
  { key: "bare-minimum", name: "Bare Minimum or Special Treatment",
    description: "Is a romantic gesture a basic expectation, or something extra special?", options: TWO["bare-minimum"],
    samples: [
      { text: "Remembering exactly how someone takes their chai.", pick: { kiara: 0, aditya: 1 },
        lines: { kiara: "Wait, seriously? Noticing the chai is entry level. Remembering it on a terrible day, that’s the special part.",
          aditya: "Special, for me. It’s small, but it says someone was paying attention, and that counts." } },
      { text: "Planning a little surprise for an ordinary Tuesday.", pick: { kiara: 1, aditya: 1 },
        lines: { kiara: "Special treatment, ekdum. Birthdays are expected. A random Tuesday surprise is pure style.",
          aditya: "Special. Nobody owes anyone a Tuesday surprise, which is exactly why it lands." } },
    ] },
  { key: "flags", name: "Red Flag or Green Flag",
    description: "Weigh up relationship habits, big and small.", options: TWO.flags,
    samples: [
      { text: "Texting to check someone got home safe.", pick: { kiara: 1, aditya: 1 },
        lines: { kiara: "Green flag. Ten seconds of typing for total peace of mind is a great trade.",
          aditya: "Green flag, sach mein. It’s care without making a big thing of it." } },
      { text: "Going quiet for a whole day after a disagreement.", pick: { kiara: 0, aditya: 0 },
        lines: { kiara: "Red-ish flag. A breather is fair, but a day of silence turns a small thing into a saga.",
          aditya: "Red flag if it’s a habit. Taking time is fine. Saying that you’re taking time is the part that matters." } },
    ] },
  { key: "cute-cringe", name: "Cute or Cringe",
    description: "React to the funny, the cheesy and the sweet.", options: TWO["cute-cringe"],
    samples: [
      { text: "Matching outfits for a day out.", pick: { kiara: 1, aditya: 0 },
        lines: { kiara: "Cringe, lovingly. Matching colours I respect. Matching everything is a team uniform.",
          aditya: "Cute, honestly. If both people are enjoying it, it’s fun, not cringe." } },
      { text: "A cheesy pet name, used in front of friends.", pick: { kiara: 0, aditya: 1 },
        lines: { kiara: "Cute, if it’s a good one. If it’s “babu”, wait, seriously, we need to talk.",
          aditya: "A little cringe in public, I’ll admit. Some names sound better without an audience." } },
    ] },
  { key: "romantic-overrated", name: "Romantic or Overrated",
    description: "Share what you really think of the classic gestures.", options: TWO["romantic-overrated"],
    samples: [
      { text: "A candlelit dinner at a fancy restaurant.", pick: { kiara: 1, aditya: 0 },
        lines: { kiara: "Slightly overrated. Half the evening goes on reading the menu in the dark.",
          aditya: "Romantic, when there’s a reason for it. The candles matter less than the time set aside." } },
      { text: "A handwritten letter.", pick: { kiara: 0, aditya: 0 },
        lines: { kiara: "Romantic, no contest. Crossed-out lines and messy handwriting only make it better.",
          aditya: "Romantic. Achha lagta hai when someone takes the slow way to say something." } },
    ] },
  { key: "sweet-too-much", name: "Sweet or Too Much",
    description: "Find the line between affectionate and a bit much.", options: TWO["sweet-too-much"],
    samples: [
      { text: "A good-morning text every single day.", pick: { kiara: 0, aditya: 0 },
        lines: { kiara: "Sweet, as long as it isn’t copy-pasted. A little variety, please.",
          aditya: "Sweet. A small, steady habit says more than one big gesture a year." } },
      { text: "A surprise video call in the middle of a workday.", pick: { kiara: 1, aditya: 1 },
        lines: { kiara: "Too much mid-meeting. A text saying “call when you’re free” is the sweeter move.",
          aditya: "Too much, unless they’ve said they’d like it. Respecting someone’s day is affectionate too." } },
    ] },
  { key: "love-language", name: "Love Language",
    description: "Compare the ways you like to give and receive affection.", options: LOVE_LANGUAGES,
    samples: [
      { text: "After a long, tiring week, what would mean the most?", pick: { kiara: 1, aditya: 2 },
        lines: { kiara: "Quality time. An unhurried evening with the phones away fixes most weeks.",
          aditya: "Acts of service. Someone quietly handling the one chore you were dreading says a lot." } },
      { text: "Which says “I was thinking of you” best?", pick: { kiara: 3, aditya: 0 },
        lines: { kiara: "Thoughtful gifts, but tiny ones. A keychain from a trip beats anything expensive.",
          aditya: "Words of affirmation. Saying it plainly is still the clearest way." } },
    ] },
].map(mode => ({ ...mode, image: `${art}${mode.key}.webp` }));   // a 1200×428 WebP of the root PNG for each mode

export const modeByKey = new Map(MODES.map(mode => [mode.key, mode]));

const OPENERS = {
  kiara: "Okay, Love Talk. I’ll be honest if you will, and I reserve the right to tease.",
  aditya: "Ready when you are. No wrong answers here, just honest ones.",
};

const OWN = {
  kiara: option => `Ooh, good one. ${option}, and yes, I have reasons.`,
  aditya: option => `${option}, I think. Achha sawaal hai.`,
};

// Content for the partner on the user's screen. Kiara and Aditya are the Partner companions;
// any other key falls back to Aditya's lines rather than inventing a voice.
const voice = (table, key) => table[key] ?? table.aditya;

export const opener = key => voice(OPENERS, key);

// The sample on screen for a round: samples repeat in order, and the user's own question
// takes the mode's first option as the partner's illustrative pick.
export function scenario(mode, round, own = null) {
  if (own) return { text: own, own: true, pick: () => 0, line: key => voice(OWN, key)(mode.options[0]) };
  const sample = mode.samples[(round - 1) % mode.samples.length];
  return { text: sample.text, own: false, pick: key => voice(sample.pick, key), line: key => voice(sample.lines, key) };
}

// The Partner companion the app already chose for this account, if the user is eligible for one.
export const partnerOf = companions => companions.find(companion => companion.category?.key === "partner") ?? null;
