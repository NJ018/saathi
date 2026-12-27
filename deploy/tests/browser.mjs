// Browser check through Caddy, with the production build and its security headers
// (docs/DEPLOYMENT.md#local-container-testing). Run by deploy/tests/run.sh against the saathi-prodtest stack.
//
// Starts its own headless Chrome with a throwaway profile (CHROME is its path), signs a synthetic account in
// with a session row in the test database, visits every screen and records Content Security Policy
// violations, script errors and any request to another site. It also checks the fonts, the microphone, audio
// playback, blob downloads and pictures, a chat turn and the account deletion status page under the CSP.
// No dependency beyond Node 24 (its WebSocket speaks Chrome's DevTools protocol). Exit status: failures.
import { spawn, execFileSync } from "node:child_process";
import { createHash, randomBytes } from "node:crypto";
import { mkdtempSync, readFileSync, readdirSync, rmSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ORIGIN = "https://localhost:8443";
const DEPLOY = join(dirname(fileURLToPath(import.meta.url)), "..");
const COMPOSE = ["compose", "-f", join(DEPLOY, "compose.test.yaml"), "--project-directory", DEPLOY];
const SCREENS = ["home", "chats", "play-together", "group-chats", "my-diary", "mood-insights", "memory-lane",
  "relax-together", "settings"];
const GAMES = ["Ludo", "Chess", "Tic-Tac-Toe", "Quiz Battle", "Truth or Dare", "Would You Rather", "20 Questions",
  "Love Talk"];
const failures = [];
// The one place the old name is meant to show: telling people their Saathi-era diary backups still restore.
const oldBrand = text => (text.replace("backups made when the app was called Saathi work too", "").match(/.{0,40}Saathi.{0,40}/) ?? [""])[0];
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

function check(name, ok, detail = "") {
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${!ok && detail ? `  (${detail})` : ""}`);
  if (!ok) failures.push(name);
  return ok;
}

function signIn(userId) {
  const token = randomBytes(32).toString("base64url");
  const hash = createHash("sha256").update(token).digest("hex");
  execFileSync("docker", [...COMPOSE, "exec", "-T", "postgres", "psql", "-U", "saathi", "-d", "saathi", "-tAc",
    `INSERT INTO auth_sessions (token_hash, user_id, email, expires_at, created_at, last_seen_at, client_label) ` +
    `VALUES ('${hash}', '${userId}', '${userId}@example.test', now() + interval '1 day', now(), now(), 'Browser check')`]);
  return token;
}

class Page {
  constructor(url) {
    this.socket = new WebSocket(url);
    this.next = 1;
    this.pending = new Map();
    this.listeners = [];
    this.socket.addEventListener("message", event => {
      const message = JSON.parse(event.data);
      if (message.id && this.pending.has(message.id)) {
        const { resolve, reject } = this.pending.get(message.id);
        this.pending.delete(message.id);
        message.error ? reject(new Error(message.error.message)) : resolve(message.result);
      } else if (message.method) {
        for (const listener of this.listeners) listener(message);
      }
    });
  }
  open() { return new Promise((resolve, reject) => { this.socket.onopen = resolve; this.socket.onerror = reject; }); }
  send(method, params = {}) {
    const id = this.next++;
    this.socket.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
  }
  on(listener) { this.listeners.push(listener); }
  async evaluate(expression) {
    const result = await this.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? "evaluation failed");
    return result.result.value;
  }
  async go(url, settle = 1500) {
    const loaded = new Promise(resolve => {
      const listener = message => { if (message.method === "Page.loadEventFired") resolve(); };
      this.listeners.push(listener);
    });
    await this.send("Page.navigate", { url });
    await Promise.race([loaded, sleep(15000)]);
    await sleep(settle);
  }
}

async function main() {
  const profile = mkdtempSync(join(tmpdir(), "saathi-prodtest-chrome-"));
  const downloads = mkdtempSync(join(tmpdir(), "saathi-prodtest-downloads-"));
  // A throwaway profile that accepts the test stack's local certificate; nothing in the system is changed.
  const chrome = spawn(process.env.CHROME, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`,
    "--ignore-certificate-errors", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
    "--autoplay-policy=no-user-gesture-required", "--no-first-run", "--no-default-browser-check",
    "--disable-extensions", "--disable-sync", "--window-size=1280,900", "about:blank"], { stdio: "ignore" });
  try {
    let port;
    for (let i = 0; i < 100 && !port; i++) {
      await sleep(100);
      const file = join(profile, "DevToolsActivePort");
      if (existsSync(file)) port = readFileSync(file, "utf8").split("\n")[0];
    }
    const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json();
    const page = new Page(target.webSocketDebuggerUrl);
    await page.open();

    const violations = [], errors = [], foreign = [], network = [], headers = new Map();
    page.on(message => {
      const { method, params } = message;
      if (method === "Runtime.exceptionThrown") errors.push(params.exceptionDetails.exception?.description ?? params.exceptionDetails.text);
      if (method === "Runtime.consoleAPICalled" && params.type === "error") errors.push(params.args.map(a => a.value ?? a.description).join(" "));
      if (method === "Log.entryAdded") {
        const { text, source, level } = params.entry;
        if (/Content Security Policy|Refused to/i.test(text)) violations.push(text);
        else if (source === "network" && level === "error") network.push(text);
      }
      if (method === "Network.requestWillBeSent") {
        const url = params.request.url;
        if (!url.startsWith(ORIGIN) && !/^(data|blob|about|chrome|devtools):/.test(url)) foreign.push(url);
      }
      if (method === "Network.responseReceived") headers.set(new URL(params.response.url).pathname, params.response.headers);
    });
    for (const domain of ["Page", "Runtime", "Network", "Log"]) await page.send(`${domain}.enable`);
    await page.send("Page.addScriptToEvaluateOnNewDocument", { source:
      "window.__csp = []; document.addEventListener('securitypolicyviolation', e => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI));" });
    await page.send("Browser.setDownloadBehavior", { behavior: "allow", downloadPath: downloads }).catch(() =>
      page.send("Page.setDownloadBehavior", { behavior: "allow", downloadPath: downloads }));

    // Signed out first: the landing page and its metadata carry the JoySide AI brand (docs/REBRANDING.md).
    await page.go(`${ORIGIN}/`, 1500);
    const landing = await page.evaluate(`({ title: document.title, text: document.body.innerText,
      icon: document.querySelector('link[rel="icon"]')?.getAttribute("href"),
      description: document.querySelector('meta[name="description"]')?.content ?? "" })`);
    check("the landing page presents JoySide AI", landing.title === "JoySide AI" && landing.text.includes("JoySide AI") &&
      !oldBrand(landing.text) && landing.description.startsWith("JoySide AI is an AI companion platform"),
      `${landing.title} | ${landing.description.slice(0, 60)}`);
    const favicon = await page.evaluate(`fetch("/favicon.svg").then(r => r.status + " " + r.headers.get("content-type"))`);
    check("the favicon is the leaf mark, served from this site", landing.icon === "/favicon.svg" && favicon.startsWith("200 image/svg"),
      `${landing.icon} ${favicon}`);

    const token = signIn("browser-user-1");
    await page.send("Network.setCookie", { name: "__Host-saathi_session", value: token, url: `${ORIGIN}/`, secure: true,
      httpOnly: true, sameSite: "Lax", path: "/" });

    // A profile first, through the page itself (same origin, the session cookie, the CSP's connect-src).
    await page.go(`${ORIGIN}/`);
    const profileSaved = await page.evaluate(`fetch("/api/profile", { method: "PUT", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preferred_name: "Browser", age: 30, preferred_language: "english" }) }).then(r => r.status)`);
    check("the page can write through the API with its cookie", profileSaved === 200, String(profileSaved));

    // A chat this browser saved before the rename, under the unchanged key: it must still be there.
    await page.evaluate(`localStorage.setItem("saathi_chats:browser-user-1", JSON.stringify([{ id: "chat-before-rename",
      personaKey: "aarav", updatedAt: Date.now() - 60000, messages: [
        { id: "m1", from: "me", text: "Saved before the new name.", time: Date.now() - 120000 },
        { id: "m2", from: "bot", text: "Still here after the rename.", time: Date.now() - 60000 }] }])); true`);
    await page.go(`${ORIGIN}/home`, 2500);
    const home = await page.evaluate("document.querySelector('#root')?.innerText ?? ''");
    check("a chat saved under the existing browser key still shows after the rename",
      home.includes("Still here after the rename") || home.includes("Saved before the new name"), home.slice(0, 200));

    for (const screen of SCREENS) {
      const before = violations.length + errors.length;
      await page.go(`${ORIGIN}/${screen}`, 2000);
      const text = await page.evaluate("document.querySelector('#root')?.innerText ?? ''");
      const inPage = await page.evaluate("window.__csp.length");
      check(`/${screen} renders with no CSP violation or script error`, text.length > 40 && inPage === 0 &&
        violations.length + errors.length === before, `${text.length} chars, ${inPage} in-page violations, ` +
        [...violations, ...errors].slice(before).join(" | ").slice(0, 300));
      const title = await page.evaluate("document.title");
      check(`/${screen} says JoySide AI, never the old name`, title.endsWith("| JoySide AI") && !oldBrand(text),
        `${title} ${oldBrand(text) || ""}`);
      if (screen === "play-together") {
        const missing = GAMES.filter(name => !text.includes(name));
        check("Play Together lists all eight games", missing.length === 0, `missing: ${missing.join(", ")}`);
      }
    }

    const fonts = await page.evaluate(`document.fonts.ready.then(() => [...document.fonts]
      .filter(f => f.status === "loaded").map(f => f.family.replaceAll('"', "")))`);
    check("DM Sans and Lora load from this site", fonts.includes("DM Sans Variable") && fonts.includes("Lora Variable"),
      JSON.stringify([...new Set(fonts)]));

    const microphone = await page.evaluate(`navigator.mediaDevices.getUserMedia({ audio: true })
      .then(stream => { stream.getTracks().forEach(t => t.stop()); return typeof MediaRecorder === "function" ? "ok" : "no recorder"; })
      .catch(e => e.name)`);
    check("the microphone is allowed for this site (fake device)", microphone === "ok", microphone);

    const audio = await page.evaluate(`(async () => {
      const file = new Audio("/audio/relax/forest.m4a"); file.muted = true; await file.play(); file.pause();
      const blob = await (await fetch("/audio/relax/wind.m4a")).blob();
      const fromBlob = new Audio(URL.createObjectURL(blob)); fromBlob.muted = true; await fromBlob.play(); fromBlob.pause();
      return "ok"; })().catch(e => e.name + ": " + e.message)`);
    check("audio plays from the site and from blob: URLs", audio === "ok", audio);

    const picture = await page.evaluate(`new Promise(resolve => {
      const canvas = document.createElement("canvas"); canvas.width = canvas.height = 8;
      canvas.toBlob(blob => { const img = new Image(); img.onload = () => resolve("ok"); img.onerror = () => resolve("blocked");
        img.src = URL.createObjectURL(blob); }, "image/png"); })`);
    check("pictures show from blob: URLs (group pictures)", picture === "ok", picture);

    await page.evaluate(`(() => { const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob(["[Event \\"Deployment check\\"]\\n1. e4 *\\n"], { type: "application/x-chess-pgn" }));
      a.download = "deployment-check.pgn"; document.body.append(a); a.click(); a.remove(); return true; })()`);
    let downloaded = false;
    for (let i = 0; i < 50 && !downloaded; i++) { await sleep(100); downloaded = readdirSync(downloads).includes("deployment-check.pgn"); }
    check("a blob download (Chess PGN) saves", downloaded);

    const chat = await page.evaluate(`fetch("/api/chat", { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ persona: "aarav", message: "Hello from the browser check.", turn_id: "${randomBytes(12).toString("hex")}",
        remember: true, voice_replies: false }) }).then(r => r.json()).then(body => body.reply ?? JSON.stringify(body))`);
    check("a chat turn from the page gets the scripted reply", chat.includes("scripted reply"), chat.slice(0, 160));

    const before = violations.length + errors.length;
    await page.go(`${ORIGIN}/deletion-status.html`, 1500);
    const statusText = await page.evaluate("document.querySelector('#root')?.innerText ?? ''");
    const statusHeaders = headers.get("/deletion-status.html") ?? {};
    const referrer = statusHeaders["referrer-policy"] ?? statusHeaders["Referrer-Policy"];
    check("the deletion status page says JoySide AI", statusText.includes("JoySide AI") && !oldBrand(statusText) &&
      (await page.evaluate("document.title")) === "Account deletion · JoySide AI");
    check("the deletion status page renders under the CSP", statusText.length > 20 &&
      (await page.evaluate("window.__csp.length")) === 0 && violations.length + errors.length === before,
      [...violations, ...errors].slice(before).join(" | ").slice(0, 300));
    check("the deletion status page is served with no-referrer", referrer === "no-referrer", String(referrer));

    check("no CSP violation anywhere", violations.length === 0, violations.slice(0, 3).join(" | "));
    check("no script error anywhere", errors.length === 0, errors.slice(0, 3).join(" | "));
    check("no request to another site", foreign.length === 0, foreign.slice(0, 5).join(" "));
    if (network.length) console.log(`info  ${network.length} failed resource loads:\n  ${[...new Set(network)].slice(0, 8).join("\n  ")}`);
  } finally {
    chrome.kill("SIGTERM");
    await sleep(500);
    rmSync(profile, { recursive: true, force: true });
    rmSync(downloads, { recursive: true, force: true });
  }
  console.log(failures.length ? `\n${failures.length} browser checks failed` : "\nAll browser checks passed.");
  process.exit(failures.length);
}

main().catch(error => { console.error(error); process.exit(1); });
