import { useState } from "react";
import { Icon } from "./Ui";

export function ProfileForm({ initial, onSave, onCancel, onboarding = false, settings = false }) {
  const [name, setName] = useState(initial?.preferred_name || "");
  const [age, setAge] = useState(initial?.age ?? "");
  const [gender, setGender] = useState(initial?.gender || "");
  const [language, setLanguage] = useState(initial?.preferred_language || "english");
  const [address, setAddress] = useState(initial?.hindi_address || "neutral");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const changed = name.trim() !== initial?.preferred_name || Number(age) !== initial?.age || (gender || null) !== (initial?.gender ?? null)
    || language !== initial?.preferred_language || address !== initial?.hindi_address;

  function show(profile) {
    setName(profile.preferred_name || "");
    setAge(profile.age ?? "");
    setGender(profile.gender || "");
    setLanguage(profile.preferred_language || "english");
    setAddress(profile.hindi_address || "neutral");
  }

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    if (!name.trim()) { setError("Enter the name you’d like JoySide AI to use."); return; }
    setBusy(true);
    setError("");
    // Editing a saved profile sends the version this form started from, so the server refuses to save over a
    // change made since in another tab or device.
    const expected = !onboarding && initial?.age != null ? { preferred_name: initial.preferred_name, age: initial.age,
      gender: initial.gender ?? null, preferred_language: initial.preferred_language, hindi_address: initial.hindi_address } : undefined;
    try {
      await onSave({ preferred_name: name.trim(), age: Number(age), gender: gender || null,
        preferred_language: language, hindi_address: address, ...(expected ? { expected } : {}) });
      setSaved(true);
    } catch (issue) {
      if (issue.code === "profile_changed" && issue.current) show(issue.current);
      setError(issue.message);
    } finally { setBusy(false); }
  }

  const nameField = <label className="setting-field">Preferred name
        <input autoComplete="nickname" value={name} onChange={event => setName(event.target.value)} maxLength={50} placeholder="What should we call you?" required/>
      </label>;
  const ageField = <label className="setting-field">Age
        <input value={age} onChange={event => setAge(event.target.value)} type="number" inputMode="numeric" min={1} max={130} step={1} placeholder="In years" required/>
      </label>;
  const languageField = <label className="setting-field">Conversation language
        <select value={language} onChange={event => setLanguage(event.target.value)}>
          <option value="english">English</option><option value="hindi">Hindi (देवनागरी)</option><option value="hinglish">Hinglish (Roman script)</option>
        </select>
      </label>;
  const genderField = <label className="setting-field"><span>Gender <span className="field-note">(optional)</span></span>
        <select value={gender} onChange={event => setGender(event.target.value)}>
          <option value="">Prefer to leave blank</option><option value="woman">Woman or girl</option><option value="man">Man or boy</option><option value="nonbinary">Nonbinary</option><option value="another">Another identity</option>
        </select>
      </label>;
  const addressField = <label className="setting-field address-field">How should JoySide AI address you in Hindi or Hinglish?
        <select value={address} onChange={event => setAddress(event.target.value)}>
          <option value="neutral">Use neutral wording</option><option value="feminine">Use feminine wording</option><option value="masculine">Use masculine wording</option>
        </select>
      </label>;

  return <form className={`profile-form${settings ? " settings-profile-form" : ""}`} onSubmit={submit} aria-busy={busy} onChange={settings ? () => setSaved(false) : undefined}>
    {settings ? <fieldset className="settings-profile-fields" disabled={busy}>
      <section className="settings-panel" aria-labelledby="settings-personal-profile">
        <header className="settings-panel-heading"><span><Icon name="user" size={21}/></span><div>
          <h2 id="settings-personal-profile">Personal profile</h2><p>Your age determines partner eligibility. Gender is optional.</p>
        </div></header>
        <div className="settings-field-grid">{nameField}{ageField}{genderField}</div>
      </section>
      <section className="settings-panel" aria-labelledby="settings-conversation-language">
        <header className="settings-panel-heading"><span><Icon name="globe" size={21}/></span><div>
          <h2 id="settings-conversation-language">Preferred conversation language</h2><p>Choose how companions speak and address you in chats.</p>
        </div></header>
        <div className="settings-field-grid settings-language-fields">{languageField}{addressField}</div>
      </section>
    </fieldset> : <fieldset className="profile-fields" disabled={busy}>{nameField}{ageField}{languageField}{genderField}{addressField}</fieldset>}
    {error && <p className="error-banner" role="alert">{error}</p>}
    <div className="profile-actions">
      {onCancel && <button className="button soft" type="button" disabled={busy} onClick={onCancel}>Cancel</button>}
      <button className="button primary" type="submit" disabled={busy || (settings && !changed)}>{busy ? "Saving…" : onboarding ? "Continue to chats" : settings ? "Save profile and language" : "Save preferences"} <Icon name={onboarding ? "arrow" : "check"} size={16}/></button>
      {settings && saved && <p className="settings-saved" role="status">Profile and language saved to your account.</p>}
    </div>
  </form>;
}

export default function Onboarding({ email, initial, onSave, onSignOut, signingOut, signOutError }) {
  return <main className="onboarding-screen">
    <div className="onboarding-card">
      <aside className="onboarding-aside">
        <div className="onboarding-brand"><Icon name="leaf" size={25}/>JoySide AI</div>
        <div><h1>Make yourself <br/>at home.</h1><p>Set up how your companions chat with you. You can change these details anytime in Settings.</p></div>
        <div className="onboarding-portraits" aria-hidden="true">
          {['friend.jpg', 'parent.jpg', 'counsellor.jpg'].map(image => <img key={image} src={`${import.meta.env.BASE_URL}images/personas/${image}`} alt=""/>)}</div>
      </aside>
      <section className="onboarding-content" aria-labelledby="onboarding-form-title">
        <h2 id="onboarding-form-title">Set up your profile</h2>
        <p>Your profile is saved to your account. Partner companions are available from age 18.</p>
        <ProfileForm initial={initial} onSave={onSave} onboarding/>
        <div className="profile-account"><span>{email}</span><button className="text-button" type="button" disabled={signingOut} onClick={onSignOut}>Sign out</button></div>
        {signOutError && <p role="alert">{signOutError}</p>}
      </section>
    </div>
  </main>;
}
