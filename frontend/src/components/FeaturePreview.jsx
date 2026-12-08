import ScreenPage from "./ScreenPage";
import { Icon } from "./Ui";

const previews = {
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

export default function FeaturePreview({ screen }) {
  const { tone, description, note, examples } = previews[screen.id];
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
  </ScreenPage>;
}
