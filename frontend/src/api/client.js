const API = import.meta.env?.VITE_API_URL ?? "http://localhost:8000";

async function handle(res){
  if(!res.ok){
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `request failed (${res.status})`);
  }
  return res.json();
}

export async function  getPersonas() {
  return handle(await fetch(`${API}/personas`));
}

export async function sendText(payload) {
  const res= await fetch(`${API}/chat`,{
    method: "POST",
    headers: {"Content-Type":"application/json"},
    body: JSON.stringify(payload),
  });
  return handle(res);
}

export async function sendVoice(blob, fields){
  const form= new FormData();
  form.append("audio",blob,"note.webm");
  for (const [key,value] of Object.entries(fields)){
    form.append(key, String(value));
  }
  return handle(await fetch(`${API}/chat/voice`,{method: "POST",body: form}));
}
