import { useEffect, useState } from "react";
import { getPersonas } from "../api/client.js";

export default function PersonaPicker({onPick}){
  const [personas, setPersonas]= useState([]);
  const [isAdult, setIsAdult]= useState(false);
  const [error, setError]= useState("");

  useEffect(()=> {
    getPersonas().then(setPersonas).catch((e)=> setError(e.message));
  },[]);

  return (
    <div className="picker">
      <h1>Who do you want to talk to?</h1>
      <p className="muted">Everyone here is an AI. If you're not safe right now, call Tele-MANAS at 14416.</p>

      {error && <p className="error">{error}</p>}

      <div className="persona-grid">
        {personas.map((p) => {
          const locked = p.adults_only && !isAdult;
          return(
            <button
            key={p.key}
            disabled={locked}
            onClick={() => onPick({persona: p, isAdult})}
            >
              {p.label}
              {p.adults_only && <span className="tag">18+</span>}

            </button>
          );
        })}
      </div>
      
      
      <label className="muted">
        <input type="checkbox" checked={isAdult} onChange={(e) => setIsAdult(e.target.checked)} />
        I am 18 or older
      </label>

    </div>
  )
}
