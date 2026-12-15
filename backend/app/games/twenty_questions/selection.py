"""Which bank mystery a companion hosts next, so the account rarely meets one twice.

The same rules as Truth or Dare's prompts, and the same code: history comes from the account's own saved
20 Questions matches, each of which keeps the ID of the mystery it used and when (`state["shown"]`), so it
survives logout, restarts and other devices with no table of its own. Unseen mysteries first, then the
least recently used; a category not used in the last two picks when possible.
"""
from app.games.truth_or_dare.selection import choose, exposure

__all__ = ["choose", "exposure"]
