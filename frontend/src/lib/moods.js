// The one list of moods, shared by Home, Mood Insights and My Diary (docs/MOOD_INSIGHTS.md#mood-catalogue).
// IDs are stored in browser storage and on the server, so an ID never changes meaning and one mood is never
// converted into another. Home and My Diary offer the five quick moods, in the order they always had;
// Mood Insights offers all ten. The Hinglish and Hindi wording still needs a native speaker's review.

const face = (eyes, mouth) => ({ eyes, mouth });

export const catalog = [
  { id: "low", tone: "lilac", quick: true, ...face("M8 10.5h.01m8 0h.01", "M9 16c1.4-2 4.6-2 6 0"),
    labels: ["Low", "Mann bhaari", "मन भारी"], descriptions: ["Feeling down", "Mann thoda bhaari hai", "मन थोड़ा भारी है"] },
  { id: "tense", tone: "peach", quick: true, ...face("m7 10 2 1m8-1-2 1", "m9 15 2 1 2-1 2 1"),
    labels: ["Tense", "Tension mein", "तनाव में"], descriptions: ["Under pressure", "Dabaav mehsoos ho raha hai", "दबाव महसूस हो रहा है"] },
  { id: "okay", tone: "sand", quick: true, ...face("M8 10.5h.01m8 0h.01", "M9.5 15h5"),
    labels: ["Okay", "Theek-thaak", "ठीक-ठाक"], descriptions: ["Neither up nor down", "Na zyada achha, na bura", "न ज़्यादा अच्छा, न बुरा"] },
  { id: "good", tone: "sage", quick: true, ...face("M8 10.5h.01m8 0h.01", "M8.5 14c1.4 2.5 5.6 2.5 7 0"),
    labels: ["Good", "Achha", "अच्छा"], descriptions: ["Doing well", "Theek se chal raha hai", "ठीक चल रहा है"] },
  { id: "great", tone: "honey", quick: true, ...face("M6.5 10.5c.6-1.5 2.4-1.5 3 0m5 0c.6-1.5 2.4-1.5 3 0", "M8.5 14h7c-.6 3.8-6.4 3.8-7 0Z"),
    labels: ["Great", "Bahut badhiya", "बहुत बढ़िया"], descriptions: ["Feeling really good", "Mann bahut achha hai", "मन बहुत अच्छा है"] },
  { id: "happy", tone: "rose", quick: false, ...face("M6.5 11c.6-1.4 2.4-1.4 3 0m5 0c.6-1.4 2.4-1.4 3 0", "M8.5 14c1.4 2.5 5.6 2.5 7 0"),
    labels: ["Happy", "Khush", "ख़ुश"], descriptions: ["Glad and cheerful", "Khushi ho rahi hai", "ख़ुशी हो रही है"] },
  { id: "calm", tone: "teal", quick: false, ...face("M7 10.5c.6 1 1.4 1 2 0m6 0c.6 1 1.4 1 2 0", "M9 14.5c1.6 1.7 4.4 1.7 6 0"),
    labels: ["Calm", "Shaant", "शांत"], descriptions: ["Settled and at ease", "Sukoon hai", "सुकून है"] },
  { id: "sad", tone: "slate", quick: false, ...face("M8 10.5h.01m8 0h.01m1 2 1 1.5", "M9 16c1.4-2 4.6-2 6 0"),
    labels: ["Sad", "Udaas", "उदास"], descriptions: ["Feeling sorrow", "Dukh ho raha hai", "दुख हो रहा है"] },
  { id: "anxious", tone: "apricot", quick: false, ...face("m7 10 2-1m6 0 2 1M8 11.5h.01m8 0h.01", "m9 15 2 1 2-1 2 1"),
    labels: ["Anxious", "Bechain", "बेचैन"], descriptions: ["Worried or uneasy", "Fikar ho rahi hai", "फ़िक्र हो रही है"] },
  { id: "frustrated", tone: "clay", quick: false, ...face("m7 9 3 1m7-1-3 1M8 11.5h.01m8 0h.01", "M9 16c1.4-1.8 4.6-1.8 6 0"),
    labels: ["Frustrated", "Jhunjhlahat", "झुँझलाहट"], descriptions: ["Annoyed or blocked", "Kuch atak raha hai", "कुछ अटक रहा है"] },
];

const column = language => ({ hinglish: 1, hindi: 2 })[language] ?? 0;

// A mood as a screen shows it, in the account's language. `label` is the visible name.
export function moodFor(id, language) {
  const mood = catalog.find(item => item.id === id);
  if (!mood) return undefined;
  const index = column(language);
  return { id: mood.id, tone: mood.tone, quick: mood.quick, eyes: mood.eyes, mouth: mood.mouth,
    label: mood.labels[index], description: mood.descriptions[index] };
}

// The visible name of any stored mood ID. One this version doesn't know (from a newer version, say) is kept
// as it is and named as unknown, never shown as another mood.
const unknownMood = ["A mood this version doesn’t know", "Ek mood jo yeh version nahi jaanta", "ऐसा मूड जिसे यह संस्करण नहीं पहचानता"];
export const moodLabel = (id, language) => moodFor(id, language)?.label ?? unknownMood[column(language)];

export const moodIds = catalog.map(mood => mood.id);
export const quickMoodIds = catalog.filter(mood => mood.quick).map(mood => mood.id);
export const isMood = id => moodIds.includes(id);
export const isQuickMood = id => quickMoodIds.includes(id);
export const moodsFor = (language, { quick = false } = {}) =>
  (quick ? quickMoodIds : moodIds).map(id => moodFor(id, language));

// The five quick moods in English, as Home and My Diary have always listed them.
export const moods = moodsFor("english", { quick: true });

// How strongly a feeling was felt, never whether it was good or bad. Without one, a check-in says "Not given".
const intensities = [
  ["Very mild", "Bahut halka", "बहुत हल्का"],
  ["Mild", "Halka", "हल्का"],
  ["Moderate", "Beech ka", "मध्यम"],
  ["Strong", "Tez", "तेज़"],
  ["Very strong", "Bahut tez", "बहुत तेज़"],
];
const notGiven = ["Not given", "Nahi bataya", "नहीं बताया"];

export const isIntensity = value => Number.isInteger(value) && value >= 1 && value <= 5;
export const intensityLabel = (value, language) =>
  isIntensity(value) ? intensities[value - 1][column(language)] : notGiven[column(language)];
export const intensityLabels = language => intensities.map(row => row[column(language)]);
