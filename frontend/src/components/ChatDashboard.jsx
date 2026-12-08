import { useEffect, useRef, useState } from "react";
import { formatChatTimestamp } from "../lib/state";
import { Brand, Icon, Portrait } from "./Ui";

function CompanionRow({ row, active, openThreadId, onOpen }) {
  const { character, threads, lastMessage, timestamp } = row;
  const unread = threads.some(({ chat }) => chat.unread && chat.id !== openThreadId);
  const time = formatChatTimestamp(timestamp);
  const voice = lastMessage?.voice || lastMessage?.audio;
  const preview = lastMessage && (voice ? `Voice note · ${lastMessage.text}` : lastMessage.text);
  const id = `companion-${character.key}`;
  const description = [time && `${id}-time`, preview && `${id}-preview`, unread && `${id}-unread`].filter(Boolean).join(" ");

  return <li>
    <button className="companion-row" aria-labelledby={`${id}-name ${id}-role`} aria-describedby={description || undefined}
      aria-current={active ? "true" : undefined} onClick={() => onOpen(row)}>
      <Portrait image={character.image}/>
      <span className="companion-row-content">
        <span className="companion-row-heading">
          <strong id={`${id}-name`}>{character.name}</strong>
          {time && <time id={`${id}-time`} dateTime={new Date(timestamp).toISOString()}>{time}</time>}
        </span>
        <span id={`${id}-role`} className="companion-role">{character.category.key === "partner" ? "Partner" : character.role}</span>
        {preview && <span id={`${id}-preview`} className="companion-preview">
          {voice && <Icon name="mic" size={13}/>}<span>{lastMessage.from === "me" && "You: "}{preview}</span>
        </span>}
      </span>
      {unread && <span className="companion-unread"><span id={`${id}-unread`} className="sr-only">Unread reply</span></span>}
    </button>
  </li>;
}

export default function ChatDashboard({ rows, activeKey, openThreadId, mobileChatOpen,
  onOpen, onProfile, loading, error, onRetry, children }) {
  const [search, setSearch] = useState("");
  const heading = useRef(null);
  const searchBox = useRef(null);
  const wasChatOpen = useRef(false);
  const query = search.trim().toLowerCase();
  const filtered = rows.filter(({ character }) =>
    `${character.name} ${character.role} ${character.category.label}`.toLowerCase().includes(query),
  );

  useEffect(() => {
    if (wasChatOpen.current && !mobileChatOpen) heading.current?.focus({ preventScroll: true });
    wasChatOpen.current = mobileChatOpen;
  }, [mobileChatOpen]);

  return <div className={`workspace${mobileChatOpen ? " workspace-chat-open" : ""}`}>
    <aside className="companion-sidebar" aria-labelledby="companion-heading">
      <header className="sidebar-header">
        <div className="chat-dashboard-title"><span className="chat-mobile-brand" aria-hidden="true"><Brand/></span><h1>Chats</h1></div>
        <div className="sidebar-actions">
          <button className="icon-button profile-button" aria-label="Your profile" title="Your profile" onClick={onProfile}><Icon name="user" size={19}/></button>
        </div>
      </header>
      <div className="sidebar-search">
        <h2 id="companion-heading" ref={heading} tabIndex={-1}>Your companions</h2>
        <div className="search-field">
          <Icon name="search" size={18}/>
          <input type="search" ref={searchBox} placeholder="Search companions" aria-label="Search companions" value={search} onChange={event => setSearch(event.target.value)}/>
          {search && <button className="clear-chat-search" aria-label="Clear search" onClick={() => { setSearch(""); searchBox.current?.focus(); }}><Icon name="close" size={16}/></button>}
        </div>
      </div>
      <nav className="companion-list" aria-labelledby="companion-heading">
        {loading && <p className="sidebar-status" role="status">Opening your companions…</p>}
        {error && <div className="sidebar-status" role="alert"><p>{error}</p><button className="text-button" onClick={onRetry}>Try again</button></div>}
        {filtered.length > 0 ? <ul>{filtered.map(row => <CompanionRow key={row.character.key} row={row}
          active={activeKey === row.character.key} openThreadId={openThreadId} onOpen={onOpen}/>)}</ul>
          : !loading && !error && <p className="sidebar-status" role="status">{query ? "No companions match your search." : "No companions available."}</p>}
      </nav>
    </aside>
    <div className="workspace-main">{children}</div>
  </div>;
}
