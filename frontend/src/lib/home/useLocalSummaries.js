// This device's scrapbook and journal, read for Home and never written: an unreadable value is reported, not
// replaced, and nothing is uploaded. Read again when Home opens, when another tab changes either key, and when
// the tab comes back into view. Saved diary entries only; drafts live under their own key and aren't read.
import { useEffect, useState } from "react";
import { journalKey, readJournal } from "../journal/local.js";
import { readScrapbook, scrapbookKey } from "../scrapbook/store.js";

function read(accountId) {
  const scrapbook = readScrapbook(accountId);
  const journal = readJournal(accountId);
  return {
    scrapbook: { status: scrapbook.status, records: scrapbook.records },
    journal: { status: journal.status, entries: journal.entries },
  };
}

export default function useLocalSummaries(accountId) {
  const [state, setState] = useState(() => read(accountId));
  useEffect(() => {
    const keys = new Set([scrapbookKey(accountId), journalKey(accountId)]);
    const again = () => setState(read(accountId));
    const stored = event => { if (event.key === null || keys.has(event.key)) again(); };
    const shown = () => { if (document.visibilityState !== "hidden") again(); };
    again();
    window.addEventListener("storage", stored);
    window.addEventListener("focus", shown);
    document.addEventListener("visibilitychange", shown);
    return () => {
      window.removeEventListener("storage", stored);
      window.removeEventListener("focus", shown);
      document.removeEventListener("visibilitychange", shown);
    };
  }, [accountId]);
  return state;
}
