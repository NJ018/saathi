"""Which bank question comes next, so the account rarely sees one twice.

The same rules as Truth or Dare's prompts, and the same code: history comes from the account's own saved
Would You Rather matches, each of which keeps the IDs of the questions it showed and when
(`state["shown"]`), so it survives logout, restarts and other devices with no table of its own. A
question counts once it has been shown. Never one already shown in this match; unseen ones first, then
the least recently shown; a category not used in the last two picks when possible; and wording close to a
question just shown passed over.
"""
from app.games.truth_or_dare.selection import choose, exposure

__all__ = ["choose", "exposure"]
