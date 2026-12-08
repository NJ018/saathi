import { useEffect, useState } from "react";
import Dialog from "../Dialog";
import { Icon, Portrait } from "../Ui";

export function GroupArtwork({ group }) {
  const [source, setSource] = useState("");
  const file = group.imageFile;
  useEffect(() => {
    if (!file) { setSource(""); return; }
    const url = URL.createObjectURL(file);
    setSource(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  return <span className="group-artwork" data-tone={group.tone} aria-hidden="true">
    {file && source ? <img src={source} alt=""/> : <Icon name={group.icon} size={22}/>}
  </span>;
}

export function GroupMemberList({ members, profileName }) {
  return <ul className="group-members-list">
    <li><span className="group-user-avatar" aria-hidden="true">{Array.from(profileName.trim())[0]?.toUpperCase() || "Y"}</span>
      <span><strong>You</strong><small>{profileName}</small></span></li>
    {members.map(member => <li key={member.key}>
      <Portrait image={member.image}/><span><strong>{member.name}</strong><small>{member.role}</small></span>
    </li>)}
  </ul>;
}

export function GroupSettings({ group, profileName, accents, onAccents, onEdit, onClose }) {
  return <Dialog title="Group settings" className="group-dialog" onClose={onClose}>
    <div className="group-settings-profile"><GroupArtwork group={group}/><div><strong>{group.name}</strong><small>Preview group</small></div></div>
    <h3>Members</h3>
    <GroupMemberList members={group.members} profileName={profileName}/>
    <label className="group-setting-toggle"><input type="checkbox" checked={accents} onChange={event => onAccents(event.target.checked)}/>
      Colour-code companion messages</label>
    {group.editableMembers && <button className="button soft" onClick={onEdit}>{group.id === "custom" ? "Edit group" : "Choose companions"}</button>}
  </Dialog>;
}

export function GroupSetup({ group, companions, onSave, onClose }) {
  const custom = group.id === "custom";
  const [name, setName] = useState(group.name ?? "");
  const [members, setMembers] = useState(group.members.map(member => member.key));
  const [imageFile, setImageFile] = useState(group.imageFile ?? null);
  const [imageError, setImageError] = useState("");
  const eligibleMembers = members.filter(key => companions.some(member => member.key === key));
  const canSave = eligibleMembers.length >= 2 && (!custom || name.trim());

  function changeImage(event) {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    if (!/^image\/(png|jpeg|webp)$/.test(file.type) || file.size > 5 * 1024 * 1024) {
      setImageError("Choose a PNG, JPEG or WebP image up to 5 MB.");
      return;
    }
    setImageError("");
    setImageFile(file);
  }

  function submit(event) {
    event.preventDefault();
    if (canSave) onSave({ name: name.trim(), memberKeys: eligibleMembers, imageFile });
  }

  return <Dialog title={custom ? (group.name ? "Edit custom group" : "Create a custom group") : "Choose weekend companions"}
    className="group-dialog group-setup-dialog" onClose={onClose}>
    <p className="group-dialog-note">Changes stay in this preview while Group Chats is open.</p>
    <form onSubmit={submit}>
      {custom && <>
        <label className="setting-field">Group name<input type="text" placeholder="e.g. Sunday Chai" value={name} maxLength={48} required onChange={event => setName(event.target.value)}/></label>
        <div className="group-image-field">
          <GroupArtwork group={{ ...group, imageFile }}/>
          <label className="group-image-input">Group image <small>Optional · PNG, JPEG or WebP</small>
            <input className="sr-only" type="file" aria-label="Group image" accept="image/png,image/jpeg,image/webp" onChange={changeImage}/>
            <span className="group-file-control"><span className="group-file-button">{imageFile ? "Change image" : "Choose image"}</span>
              {imageFile && <small title={imageFile.name}>{imageFile.name}</small>}
            </span>
          </label>
          {imageFile && <button type="button" className="text-button" onClick={() => { setImageFile(null); setImageError(""); }}>Remove image</button>}
        </div>
        {imageError && <p className="group-form-error" role="alert">{imageError}</p>}
      </>}
      <fieldset className="group-picker">
        <legend>Choose at least two companions</legend>
        <div className="group-picker-list">
          {companions.map(member => <label key={member.key}>
            <Portrait image={member.image}/><span><strong>{member.name}</strong><small>{member.role}</small></span>
            <input type="checkbox" checked={members.includes(member.key)} onChange={event => {
              setMembers(event.target.checked ? [...members, member.key] : members.filter(key => key !== member.key));
            }}/>
          </label>)}
        </div>
      </fieldset>
      <footer className="group-dialog-actions">
        <button type="button" className="button soft" onClick={onClose}>Cancel</button>
        <button className="button primary" disabled={!canSave}>{group.name ? "Apply to preview" : "Open group preview"}</button>
      </footer>
    </form>
  </Dialog>;
}
