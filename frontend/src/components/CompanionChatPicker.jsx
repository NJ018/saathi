import Dialog from "./Dialog";
import { Icon, Portrait } from "./Ui";

export default function CompanionChatPicker({ title, description, rows, loading, error, onRetry, onChat, onClose }) {
  return <Dialog title={title} className="companion-chat-picker" onClose={onClose}>
    <p>{description}</p>
    {loading && <p role="status">Finding your companions…</p>}
    {error && <p role="alert">{error} <button className="text-button" onClick={onRetry}>Try again</button></p>}
    {!loading && !error && !rows.length && <p>No companions are available.</p>}
    <ul>{rows.map(row => <li key={row.character.key}><button onClick={() => onChat(row)} aria-label={`Open ${row.character.name} chat`}>
      <Portrait image={row.character.image}/><span><strong>{row.character.name}</strong><small>{row.character.role}</small></span><Icon name="arrow" size={17}/>
    </button></li>)}</ul>
  </Dialog>;
}
