import ScreenLink from "./ScreenLink";
import ScreenPage from "./ScreenPage";
import { Icon } from "./Ui";

const previews = {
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

export default function FeaturePreview({ screen, navigate }) {
  const { tone, description, note, examples, link } = previews[screen.id];
  return <ScreenPage title={screen.label} description={description} icon={screen.icon} tone={tone} preview>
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
