import { Icon } from "./Ui";

export default function ScreenPage({ title, description, icon, tone, preview = false, children }) {
  return <main className="screen-page" tabIndex={-1}>
    <div className="screen-content">
      <header className={`screen-heading${tone ? ` tone-${tone}` : ""}`}>
        <span className="screen-symbol"><Icon name={icon} size={28}/></span>
        <div>
          {preview && <span className="preview-label">Preview</span>}
          <h1>{title}</h1>
          <p>{description}</p>
        </div>
      </header>
      {children}
    </div>
  </main>;
}
