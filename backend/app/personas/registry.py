from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PROMPT_DIR= Path(__file__).parent/"prompts"

@dataclass(frozen=True)
class Persona:
  key: str
  label: str
  adults_only: bool = False
  voice_id: str= ""
  
PERSONAS={
  "friend": Persona("friend","Friend"),
  "sibling": Persona("sibling","Elder sibling"),
  "parent": Persona("parent","Parent"),
  "counsellor": Persona("counsellor","Counsellor"),
  "partner":Persona("partner","Partner",adults_only=True),
}

def get_persona(key: str)-> Persona:
  if key not in PERSONAS:
    raise KeyError(f"Unknown persona: {key}")
  return PERSONAS[key]

@lru_cache
def load_prompt(name: str)->str:
  return (PROMPT_DIR/ f"{name}.md").read_text(encoding="utf-8")

class _KeepMissing(dict):
  def __missing__(self,key):
    return "{"+key+"}"
  
def render_prompt(name:str, **values) -> str:
  return load_prompt(name).format_map(_KeepMissing(values))
