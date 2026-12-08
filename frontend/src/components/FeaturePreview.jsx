import ScreenLink from "./ScreenLink";
import ScreenPage from "./ScreenPage";
import { Icon, Portrait } from "./Ui";

const previews = {
  "play-together": {
    tone: "peach",
    description: "A preview of short games to play with a companion.",
    note: "These are examples of game formats. Playing games is unavailable in this preview.",
    examples: [
      ["Ludo with companions", "A classic race around the board with bright tokens and a bit of luck. Imagine taking turns rolling the die with a companion."],
      ["Word association", "Start with a word like “monsoon” and take turns saying the first word that comes to mind."],
      ["Would you rather?", "A rainy afternoon with a book or an early-morning walk? Pick one and tell the story behind it."],
      ["Story starters", "Someone left a handwritten note on the train seat. Take turns adding a line to the story."],
    ],
  },
  "voice-lounge": {
    tone: "lilac",
    description: "A preview of a space for live voice conversations with companions.",
    note: "Live voice sessions are unavailable. You can still send voice notes and listen to replies in Chats.",
    examples: [
      ["A one-to-one conversation", "An example session could start with a quick check-in with a companion."],
      ["Session controls", "A live room could bring microphone controls and a clear way to leave into one place."],
    ],
    link: { to: "chats", label: "Open Chats" },
  },
  "group-chats": {
    tone: "peach",
    description: "A preview of conversations with more than one companion.",
    note: "These are example groups. Creating and joining group chats is unavailable.",
    examples: [
      ["The weekend table", "Aarav and Meera offer different takes on what to do with a free afternoon."],
      ["A little perspective", "Ananya Didi and Arjun Bhaiya bring two perspectives to a decision you’re thinking through."],
    ],
  },
  "my-diary": {
    tone: "lilac",
    description: "A preview of a diary for writing and revisiting your own reflections.",
    note: "Diary entries can’t be written or saved in this preview.",
    examples: [
      ["Example writing prompt", "What’s one thing from today you’d like to remember?"],
      ["Example diary entry", "I took the long way home and noticed how quiet the park gets just before dusk."],
    ],
  },
  "mood-insights": {
    tone: "sage",
    description: "A preview of how mood check-ins could be collected and reviewed over time.",
    note: "A fictional check-in and reflection show what a mood review could look like.",
    examples: [
      ["Example check-in", "Mixed · I felt rushed this morning and more settled after lunch."],
      ["Example weekly reflection", "What helped you feel more settled this week? What would you like to make more time for?"],
    ],
  },
  "memory-lane": {
    tone: "peach",
    description: "A preview of a timeline for revisiting moments you choose to keep.",
    note: "The timeline uses sample moments. You can manage real saved companion details in Settings.",
    examples: [
      ["Example milestone", "The day I finished a project I’d been working on for months."],
      ["Example small moment", "An evening chai with an old friend after a long week."],
    ],
    link: { to: "settings", label: "Open Settings" },
  },
  "relax-together": {
    tone: "sage",
    description: "A preview of quiet ways to pause with a companion.",
    note: "These are example session ideas. Guided sessions and audio are unavailable.",
    examples: [
      ["A quiet pause", "Take a brief break together and make room for a moment of stillness."],
      ["Notice your surroundings", "Pay attention to a few ordinary details you can see, hear, or feel."],
    ],
  },
};

export default function FeaturePreview({ screen, navigate, companion, onReturnToChat }) {
  const { tone, description, note, examples, link } = previews[screen.id];
  return <ScreenPage title={screen.label} description={description} icon={screen.icon} tone={tone} preview>
    {companion && <div className="game-companion">
      <Portrait image={companion.image}/>
      <p>Game ideas with <strong>{companion.name}</strong></p>
      <button className="button soft small" onClick={onReturnToChat}>Back to chat</button>
    </div>}
    <p className="preview-notice"><Icon name="info" size={19}/><span>{note}</span></p>
    <section className="preview-examples" aria-labelledby="examples-title">
      <h2 id="examples-title">What it could look like</h2>
      <div className="preview-cards">
        {examples.map(([title, example]) => <article className={`preview-card tone-${tone}`} key={title}>
          <h3>{title}</h3><p>{example}</p>
        </article>)}
      </div>
    </section>
    {link && <ScreenLink to={link.to} navigate={navigate} className="button soft preview-link">{link.label}<Icon name="arrow" size={17}/></ScreenLink>}
  </ScreenPage>;
}
