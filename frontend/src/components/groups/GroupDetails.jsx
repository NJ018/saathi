import { useEffect, useId, useState } from "react";
import { createGroup, deleteGroupMemory, getGroupImage, getGroupMemories, removeGroupImage, setGroupImage, setGroupMembers,
  updateGroup } from "../../api/client";
import { DESCRIPTION_LIMIT, MAX_COMPANIONS, NAME_LIMIT, imageProblem, membersProblem, newTurnId } from "../../lib/groups";
import { formatChatTimestamp } from "../../lib/state";
import Dialog from "../Dialog";
import { Icon, Portrait } from "../Ui";

// Pictures come from an account-scoped route, so they are fetched with the session and shown from a
// local copy. One copy per picture version, kept while the page is open.
const pictures = new Map();

function usePicture(accountId, group) {
  const key = accountId && group?.image ? `${group.id}:${group.image.digest}` : "";
  const [source, setSource] = useState({ key: "", url: "" });
  useEffect(() => {
    if (!key || typeof URL.createObjectURL !== "function") return undefined;
    let live = true;
    if (!pictures.has(key)) {
      pictures.set(key, getGroupImage(accountId, group.id).then(blob => URL.createObjectURL(blob))
        .catch(() => { pictures.delete(key); return ""; }));
    }
    pictures.get(key).then(url => { if (live) setSource({ key, url }); });
    return () => { live = false; };
  }, [key, accountId, group?.id]);
  return source.key === key ? source.url : "";
}

function useFilePreview(file) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    if (!file || typeof URL.createObjectURL !== "function") { setUrl(""); return undefined; }
    const next = URL.createObjectURL(file);
    setUrl(next);
    return () => URL.revokeObjectURL(next);
  }, [file]);
  return url;
}

export function GroupArtwork({ group, accountId, file = null, hidePicture = false }) {
  const stored = usePicture(hidePicture ? "" : accountId, group);
  const picked = useFilePreview(file);
  const source = picked || stored;
  return <span className="group-artwork" data-tone={group.tone} aria-hidden="true">
    {source ? <img src={source} alt=""/> : <Icon name={group.icon ?? "people"} size={22}/>}
  </span>;
}

export function GroupMemberList({ members, profileName }) {
  return <ul className="group-members-list">
    <li><span className="group-user-avatar" aria-hidden="true">{Array.from(profileName.trim())[0]?.toUpperCase() || "Y"}</span>
      <span><strong>You</strong><small>{profileName}</small></span></li>
    {members.map(member => <li key={member.key} data-unavailable={member.available ? undefined : "true"}>
      <Portrait image={member.image}/><span><strong>{member.name}</strong>
        <small>{member.available ? member.role : "Unavailable to your profile"}</small></span>
    </li>)}
  </ul>;
}

function Toggle({ label, note, checked, disabled, onChange }) {
  const noteId = useId();
  return <label className="group-setting-toggle">
    <input type="checkbox" checked={checked} disabled={disabled} aria-describedby={note ? noteId : undefined}
      onChange={event => onChange(event.target.checked)}/>
    <span>{label}{note && <small id={noteId}>{note}</small>}</span>
  </label>;
}

function SavedDetails({ accountId, group, looks, onForget, onError }) {
  const [items, setItems] = useState(null);
  const [failed, setFailed] = useState(false);
  const revision = `${group.id}:${group.revision}:${group.epoch}:${group.last_seq}:${looks}`;
  useEffect(() => {
    const controller = new AbortController();
    setFailed(false);
    getGroupMemories(accountId, group.id, controller.signal).then(setItems).catch(error => {
      if (error.name !== "AbortError") setFailed(true);
    });
    return () => controller.abort();
  }, [accountId, group.id, revision]);

  async function forget(item) {
    try {
      await deleteGroupMemory(accountId, group.id, item.id);
      setItems(previous => previous.filter(entry => entry.id !== item.id));
      onForget?.();
    } catch (error) {
      onError(error.message);
    }
  }

  if (failed) return <p className="group-info-note">Saved details couldn’t be loaded.</p>;
  if (!items) return <p className="group-info-note" role="status">Loading saved details…</p>;
  if (!items.length) return <p className="group-info-note">{group.settings.remember_details
    ? "Nothing saved yet. Details you share, like a goal or a plan, can be kept here."
    : "Nothing saved."}</p>;
  return <ul className="group-memories" aria-label="Saved details">
    {items.map(item => <li key={item.id}><span>{item.content}<small>Saved {formatChatTimestamp(item.created_at, { dayOnly: true })}</small></span>
      <button className="icon-button" aria-label={`Forget “${item.content}”`} title="Forget" onClick={() => forget(item)}>
        <Icon name="trash" size={16}/></button></li>)}
  </ul>;
}

// What the side panel (or, on a phone, the group info dialog) shows about the open group.
export function GroupInfo({ accountId, group, members, profileName, looks = 0, onGroup, onForget, onDialog }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const settings = group.settings;

  async function change(patch) {
    setBusy(true);
    setError("");
    try {
      onGroup(await updateGroup(accountId, group.id, { revision: group.revision, settings: patch }));
    } catch (failure) {
      if (failure.group) onGroup(failure.group);
      setError(failure.code === "version_conflict" ? "This group changed in another tab. Try again." : failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="group-info-body">
    <div className="group-info-profile"><GroupArtwork group={group} accountId={accountId}/>
      <div><strong>{group.name}</strong>{group.description && <small>{group.description}</small>}</div></div>
    <section aria-labelledby={`${group.id}-members`}>
      <header><h3 id={`${group.id}-members`}>Members</h3><span>{members.length + 1}</span></header>
      <GroupMemberList members={members} profileName={profileName}/>
      <button className="button soft" onClick={() => onDialog("members")}>Manage members</button>
    </section>
    <section aria-labelledby={`${group.id}-settings`}>
      <h3 id={`${group.id}-settings`}>Settings</h3>
      <Toggle label="Colour-code companions" checked={settings.accents} disabled={busy} onChange={accents => change({ accents })}/>
      <Toggle label="Use earlier messages" note="Off: companions read only your latest message." checked={settings.use_history}
        disabled={busy} onChange={value => change({ use_history: value })}/>
      <Toggle label="Remember details I share here" note="Kept for this group only, for up to 90 days."
        checked={settings.remember_details} disabled={busy} onChange={value => change({ remember_details: value })}/>
      {error && <p className="group-form-error" role="alert">{error}</p>}
    </section>
    <section aria-labelledby={`${group.id}-details`}>
      <h3 id={`${group.id}-details`}>Saved details</h3>
      <SavedDetails accountId={accountId} group={group} looks={looks} onForget={onForget} onError={setError}/>
    </section>
    <p className="group-info-note">JoySide AI keeps the latest {group.history_limit.toLocaleString()} messages in each group. Older
      ones are removed as new ones arrive.</p>
    <div className="group-info-actions">
      <button className="button soft" onClick={() => onDialog("edit")}><Icon name="pen" size={16}/>Edit name and picture</button>
      <button className="button soft" onClick={() => onDialog("clear")}><Icon name="restart" size={16}/>Clear…</button>
      <button className="button soft danger" onClick={() => onDialog("delete")}><Icon name="trash" size={16}/>Delete group</button>
    </div>
  </div>;
}

function MemberPicker({ legend, choices, chosen, onToggle, locked = new Set(), extra }) {
  return <fieldset className="group-picker">
    <legend>{legend}</legend>
    <div className="group-picker-list">
      {choices.map(member => <label key={member.key} data-unavailable={member.available === false ? "true" : undefined}>
        <Portrait image={member.image}/><span><strong>{member.name}</strong>
          <small>{member.available === false ? "Unavailable to your profile" : member.role}</small></span>
        <input type="checkbox" checked={chosen.includes(member.key)} disabled={locked.has(member.key) && !chosen.includes(member.key)}
          onChange={event => onToggle(member.key, event.target.checked)}/>
      </label>)}
    </div>
    {extra}
  </fieldset>;
}

function PictureField({ group, accountId, file, removed, onFile, onRemove, error }) {
  const hasPicture = Boolean(file || (group?.image && !removed));
  return <div className="group-image-field">
    <GroupArtwork group={group ?? { icon: "people", tone: "lilac" }} accountId={accountId} file={file} hidePicture={removed}/>
    <label className="group-image-input">Group picture <small>Optional · PNG, JPEG or WebP up to 512 KB</small>
      <input className="sr-only" type="file" aria-label="Group picture" accept="image/png,image/jpeg,image/webp"
        onChange={event => { const picked = event.target.files[0]; event.target.value = ""; if (picked) onFile(picked); }}/>
      <span className="group-file-control"><span className="group-file-button">{hasPicture ? "Change picture" : "Choose picture"}</span>
        {file && <small title={file.name}>{file.name}</small>}</span>
    </label>
    {hasPicture && <button type="button" className="text-button" onClick={onRemove}>Remove picture</button>}
    {error && <p className="group-form-error" role="alert">{error}</p>}
  </div>;
}

export function NewGroupDialog({ accountId, companions, roster, onCreated, onClose }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [members, setMembers] = useState([]);
  const [file, setFile] = useState(null);
  const [pictureError, setPictureError] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [requestId] = useState(() => newTurnId("group"));
  const problem = membersProblem(members, roster);
  const full = members.length >= MAX_COMPANIONS;

  async function submit(event) {
    event.preventDefault();
    if (problem || !name.trim()) return;
    setBusy(true);
    setError("");
    try {
      let group = await createGroup(accountId, { name: name.trim(), description: description.trim(), members, request_id: requestId });
      if (file) {
        try { group = await setGroupImage(accountId, group.id, file, group.revision); }
        catch (failure) { setPictureError(`The group was made, but its picture wasn’t saved: ${failure.message}`); }
      }
      onCreated(group);
    } catch (failure) {
      setError(failure.message);
      setBusy(false);
    }
  }

  return <Dialog title="New group" className="group-dialog group-setup-dialog" onClose={onClose}>
    <form onSubmit={submit}>
      <label className="setting-field">Group name<input type="text" placeholder="e.g. Sunday Chai" value={name} maxLength={NAME_LIMIT}
        required onChange={event => setName(event.target.value)}/></label>
      <label className="setting-field">What it’s for <small>Optional</small><input type="text" value={description}
        maxLength={DESCRIPTION_LIMIT} placeholder="e.g. Planning the weekend" onChange={event => setDescription(event.target.value)}/></label>
      <PictureField accountId={accountId} file={file} error={pictureError}
        onFile={picked => { const issue = imageProblem(picked); setPictureError(issue); if (!issue) setFile(picked); }}
        onRemove={() => { setFile(null); setPictureError(""); }}/>
      <MemberPicker legend={`Choose 2 to ${MAX_COMPANIONS} companions`} choices={companions} chosen={members}
        locked={full ? new Set(companions.map(member => member.key)) : undefined}
        onToggle={(key, on) => setMembers(on ? [...members, key] : members.filter(item => item !== key))}/>
      {members.length > 0 && problem && <p className="group-form-error" role="alert">{problem}</p>}
      {error && <p className="group-form-error" role="alert">{error}</p>}
      <footer className="group-dialog-actions">
        <button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button className="button primary" disabled={busy || Boolean(problem) || !name.trim()}>{busy ? "Creating…" : "Create group"}</button>
      </footer>
    </form>
  </Dialog>;
}

export function EditGroupDialog({ accountId, group, onGroup, onClose }) {
  const [name, setName] = useState(group.name);
  const [description, setDescription] = useState(group.description);
  const [file, setFile] = useState(null);
  const [removed, setRemoved] = useState(false);
  const [pictureError, setPictureError] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      let latest = group;
      if (name.trim() !== group.name || description.trim() !== group.description) {
        latest = await updateGroup(accountId, group.id, { revision: latest.revision, name: name.trim(), description: description.trim() });
      }
      if (file) latest = await setGroupImage(accountId, group.id, file, latest.revision);
      else if (removed && group.image) latest = await removeGroupImage(accountId, group.id, latest.revision);
      onGroup(latest);
      onClose();
    } catch (failure) {
      if (failure.group) onGroup(failure.group);
      setError(failure.code === "version_conflict" ? "This group changed in another tab. Check it and try again." : failure.message);
      setBusy(false);
    }
  }

  return <Dialog title="Edit group" className="group-dialog group-setup-dialog" onClose={onClose}>
    <form onSubmit={submit}>
      <label className="setting-field">Group name<input type="text" value={name} maxLength={NAME_LIMIT} required
        onChange={event => setName(event.target.value)}/></label>
      <label className="setting-field">What it’s for <small>Optional</small><input type="text" value={description}
        maxLength={DESCRIPTION_LIMIT} onChange={event => setDescription(event.target.value)}/></label>
      <PictureField group={group} accountId={accountId} file={file} removed={removed} error={pictureError}
        onFile={picked => { const issue = imageProblem(picked); setPictureError(issue); if (!issue) { setFile(picked); setRemoved(false); } }}
        onRemove={() => { setFile(null); setRemoved(true); setPictureError(""); }}/>
      {error && <p className="group-form-error" role="alert">{error}</p>}
      <footer className="group-dialog-actions">
        <button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button className="button primary" disabled={busy || !name.trim()}>{busy ? "Saving…" : "Save"}</button>
      </footer>
    </form>
  </Dialog>;
}

export function MembersDialog({ accountId, group, members, companions, roster, onGroup, onClose }) {
  const current = members.map(member => member.key);
  const [chosen, setChosen] = useState(current);
  const [shared, setShared] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // Everyone the account can add, plus current members who aren't among them, such as a Partner the user no
  // longer prefers or a companion the profile can no longer talk to (they may stay, or be removed).
  const offered = new Set(companions.map(member => member.key));
  const choices = [...companions.map(member => ({ ...member, available: true })),
    ...members.filter(member => !offered.has(member.key))];
  const added = chosen.filter(key => !current.includes(key));
  const problem = membersProblem(chosen, roster);
  const full = chosen.length >= MAX_COMPANIONS;
  const locked = new Set([...members.filter(member => !member.available).map(member => member.key),
    ...(full ? choices.map(member => member.key) : [])]);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      onGroup(await setGroupMembers(accountId, group.id, { revision: group.revision, members: chosen,
        share_history: shared.filter(key => added.includes(key)) }));
      onClose();
    } catch (failure) {
      if (failure.group) onGroup(failure.group);
      setError(failure.code === "version_conflict" ? "This group changed in another tab. Check it and try again." : failure.message);
      setBusy(false);
    }
  }

  const sharing = added.length > 0 && group.last_seq > 0 && <div className="group-share-history">
    {added.map(key => <label key={key} className="group-setting-toggle">
      <input type="checkbox" checked={shared.includes(key)}
        onChange={event => setShared(event.target.checked ? [...shared, key] : shared.filter(item => item !== key))}/>
      <span>Share the earlier conversation with {roster.get(key)?.name ?? "this companion"}.
        <small>Otherwise they only see what’s said from now on.</small></span>
    </label>)}
  </div>;

  return <Dialog title="Manage members" className="group-dialog group-setup-dialog" onClose={onClose}>
    <form onSubmit={submit}>
      <MemberPicker legend={`2 to ${MAX_COMPANIONS} companions`} choices={choices} chosen={chosen} locked={locked} extra={sharing}
        onToggle={(key, on) => setChosen(on ? [...chosen, key] : chosen.filter(item => item !== key))}/>
      <p className="group-dialog-note">Changing members stops any reply that’s still being written.</p>
      {problem && <p className="group-form-error" role="alert">{problem}</p>}
      {error && <p className="group-form-error" role="alert">{error}</p>}
      <footer className="group-dialog-actions">
        <button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button className="button primary" disabled={busy || Boolean(problem)}>{busy ? "Saving…" : "Save members"}</button>
      </footer>
    </form>
  </Dialog>;
}

const CLEARING = {
  conversation: { label: "The conversation", note: "Every message goes. Saved details stay, and you can clear them separately.",
    body: { conversation: true, memories: false } },
  memories: { label: "Saved details", note: "Details this group remembered go. The conversation stays.",
    body: { conversation: false, memories: true } },
  both: { label: "Both", note: "The conversation and the saved details go.", body: { conversation: true, memories: true } },
};

export function ClearDialog({ group, onClear, onClose }) {
  const [choice, setChoice] = useState("conversation");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    try {
      await onClear(CLEARING[choice].body);
      onClose();
    } catch (failure) {
      setError(failure.message);
      setBusy(false);
    }
  }

  return <Dialog title={`Clear ${group.name}`} className="group-dialog" onClose={onClose}>
    <form onSubmit={submit}>
      <fieldset className="group-clear-choices">
        <legend>What should be cleared?</legend>
        {Object.entries(CLEARING).map(([key, option]) => <label key={key}>
          <input type="radio" name="clear" value={key} checked={choice === key} onChange={() => setChoice(key)}/>
          <span><strong>{option.label}</strong><small>{option.note}</small></span>
        </label>)}
      </fieldset>
      <p className="group-dialog-note">This can’t be undone. Anything being written now is stopped. JoySide AI’s server backups
        and the AI provider may keep copies for a limited time under their own retention rules.</p>
      {error && <p className="group-form-error" role="alert">{error}</p>}
      <footer className="group-dialog-actions">
        <button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button className="button primary danger" disabled={busy}>{busy ? "Clearing…" : "Clear"}</button>
      </footer>
    </form>
  </Dialog>;
}

export function DeleteDialog({ group, onDelete, onClose }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function confirm() {
    setBusy(true);
    try {
      await onDelete();
    } catch (failure) {
      setError(failure.message);
      setBusy(false);
    }
  }

  return <Dialog title={`Delete ${group.name}?`} className="group-dialog" onClose={onClose}>
    <p className="group-dialog-note">Its messages, members, saved details and picture are deleted.
      {group.template ? " This starter group won’t come back." : ""} This can’t be undone.</p>
    {error && <p className="group-form-error" role="alert">{error}</p>}
    <footer className="group-dialog-actions">
      <button type="button" className="button soft" onClick={onClose}>Cancel</button>
      <button className="button primary danger" disabled={busy} onClick={confirm}>{busy ? "Deleting…" : "Delete group"}</button>
    </footer>
  </Dialog>;
}
