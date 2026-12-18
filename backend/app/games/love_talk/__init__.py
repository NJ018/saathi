"""Love Talk: the user and their partner companion choose between two answers to a romantic scenario, then
talk it over. The scenarios are checked by bank.py, the rules are in rules.py, and the partner's choices and
lines come from app.services.love_talk."""
from app.games.love_talk.engine import LoveTalk

__all__ = ["LoveTalk"]
