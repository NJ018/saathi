import { useEffect, useState } from "react";
import { requestCode, verifyCode } from "../api/client";
import Dialog from "./Dialog";

export default function SignIn({ onClose, onSignedIn }) {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [codeSent, setCodeSent] = useState(false);
  const [resendAfter, setResendAfter] = useState(0);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!resendAfter) return;
    const timer = setTimeout(() => setResendAfter(0), Math.max(0, resendAfter - Date.now()));
    return () => clearTimeout(timer);
  }, [resendAfter]);

  async function submit(event) {
    event.preventDefault();
    await perform(codeSent ? "verify" : "send");
  }

  async function perform(action) {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      if (action === "verify") {
        onSignedIn(await verifyCode(email.trim(), code));
      } else {
        await requestCode(email.trim());
        setCode("");
        setCodeSent(true);
        setResendAfter(Date.now() + 60_000);
      }
    } catch (issue) {
      setError(issue.message);
    } finally {
      setPending(false);
    }
  }

  return <Dialog title={codeSent ? "Enter your sign-in code" : "Sign in to JoySide AI"} onClose={() => { if (!pending) onClose(); }}>
    <p>{codeSent ? `If ${email.trim()} can sign in to JoySide AI, a one-time code is on its way. It can take a minute to arrive.` : "We’ll email you a one-time code to sign in."}</p>
    <form onSubmit={submit}>
      {codeSent ? <label className="setting-field">Email code
        <input value={code} onChange={event => setCode(event.target.value)} type="text"
          inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6,10}"
          maxLength={10} required disabled={pending}/>
      </label> : <label className="setting-field">Email address
        <input value={email} onChange={event => setEmail(event.target.value)}
          type="email" autoComplete="email" maxLength={254} required disabled={pending}/>
      </label>}
      {error && <p className="error-banner" role="alert">{error}</p>}
      <button className="button primary" type="submit" disabled={pending}>
        {codeSent ? "Verify code" : "Send code"}
      </button>
      {codeSent && <>
        <button className="button soft" type="button" disabled={pending || Boolean(resendAfter)} onClick={() => perform("send")}>Resend code</button>
        <button className="button soft" type="button" disabled={pending} onClick={() => { setCodeSent(false); setError(""); }}>Change email</button>
      </>}
    </form>
  </Dialog>;
}
