import { useEffect } from "react";


function getUserId(){
  let id= localStorage.getItem("saathi_user_id");
  if(!id){
    id = crypto.randomUUID();
    localStorage.setItem("saathi_user_id",id);
  }
  return id;
}