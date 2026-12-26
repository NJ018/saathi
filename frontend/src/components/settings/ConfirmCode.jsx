import { useEffect, useState } from "react";
import { requestRecentCode, verifyRecentCode } from "../../api/client";
import Dialog from "../Dialog";

// Confirm it's really the account holder before a sensitive action, with a fresh code sent to the account's
// own sign-in email. The confirmation lasts ten minutes on this browser's session, for this purpose only
// (docs/SETTINGS_PRIVACY.md#recent-confirmation-and-sessions-s11-s12).
export default function ConfirmCode({ accountId, email, purpose, action, onConfirmed, onClose }) {
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [resendAfter, setResendAfter] = useState(0);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!resendAfter) return;
    const timer = setTimeout(() => setResendAfter(0), Math.max(0, resendAfter - Date.now()));
    return () => clearTimeout(timer);
  }, [resendAfter]);

  async function perform(step) {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      if (step === "verify") {
        await verifyRecentCode(accountId, purpose, code.trim());
        onConfirmed();
        return;
      }
      await requestRecentCode(accountId, purpose);
      setCode("");
      setSent(true);
      setResendAfter(Date.now() + 60_000);
    } catch (issue) {
      setError(issue.message);
    } finally {
      setPending(false);
    }
  }

  return <Dialog title="Confirm it’s you" className="settings-confirm" onClose={() => { if (!pending) onClose(); }}>
    <p>{sent ? `Enter the code we sent to ${email}.` : `To ${action}, we’ll email a one-time code to ${email}.`}</p>
    <form onSubmit={event => { event.preventDefault(); perform(sent ? "verify" : "send"); }}>
      {sent && <label className="setting-field">Email code
        <input value={code} onChange={event => setCode(event.target.value)} type="text" inputMode="numeric"
          autoComplete="one-time-code" pattern="[0-9]{6,10}" maxLength={10} required disabled={pending}/>
      </label>}
      {error && <p className="settings-error" role="alert">{error}</p>}
      <div className="settings-actions">
        <button className="button soft" type="button" disabled={pending} onClick={onClose}>Cancel</button>
        <button className="button primary" type="submit" disabled={pending}>{sent ? "Confirm" : "Send code"}</button>
        {sent && <button className="button soft" type="button" disabled={pending || Boolean(resendAfter)} onClick={() => perform("send")}>Resend code</button>}
      </div>
    </form>
  </Dialog>;
}

// Run an action that may need a recent confirmation: if the server asks for one, show the code dialog, then
// run the action again once it's confirmed.
export function useConfirmed() {
  const [asking, setAsking] = useState(null);
  async function confirmed(purpose, action, run) {
    try { return await run(); }
    catch (issue) {
      if (issue.code !== "recent_auth_required") throw issue;
      return new Promise((resolve, reject) => setAsking({ purpose: issue.purpose ?? purpose, action, resolve, reject, run }));
    }
  }
  function dialog(accountId, email) {
    if (!asking) return null;
    const { purpose, action, resolve, reject, run } = asking;
    return <ConfirmCode accountId={accountId} email={email} purpose={purpose} action={action}
      onClose={() => { setAsking(null); resolve(undefined); }}
      onConfirmed={() => { setAsking(null); run().then(resolve, reject); }}/>;
  }
  return [confirmed, dialog];
}
