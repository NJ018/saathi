import { use, useState } from "react";
import PersonaPicker from "./components/PersonaPicker";
import ChatWindow from "./components/ChatWindow";


function getUserId(){
  let id= localStorage.getItem("saathi_user_id");
  if(!id){
    id = crypto.randomUUID();
    localStorage.setItem("saathi_user_id",id);
  }
  return id;
}

export default function App(){
  const [userId]= useState(getUserId);
  const [chosen, setChosen]= useState(null);

  if(!chosen){
    return <PersonaPicker onPick={setChosen} />;
  }

  return (
    <ChatWindow
      userId={userId}
      persona={chosen.persona}
      isAdult={chosen.isAdult}
      onBack={() => setChosen(null)}
    />

  );
}