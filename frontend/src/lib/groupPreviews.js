export const groupPreviews = [
  {
    id: "family", name: "Family Room", description: "A little catch-up after a long day.", icon: "home", tone: "peach",
    memberKeys: ["maa", "papa", "arjun", "ananya"],
    messages: [
      { author: "maa", text: "I’m putting the kettle on. Come sit for a bit and tell us how your day went.", time: "6:42 pm" },
      { author: "papa", text: "The rain’s stopped. Anyone up for a walk after chai? We could take the long way home.", time: "6:43 pm" },
      { author: "ananya", text: "I’m in. And I want the actual version of everyone’s day, not just ‘fine’.", time: "6:45 pm" },
      { author: "arjun", text: "I’ll bring the biscuits. Full disclosure: I’ve already done quality control.", time: "6:46 pm" },
    ],
  },
  {
    id: "friends", name: "Best Friends", description: "Small stories and big feelings.", icon: "heart", tone: "lilac",
    memberKeys: ["aarav", "meera"],
    messages: [
      { author: "aarav", text: "I waved back at someone who was waving to the person behind me. I committed and waved at a tree.", time: "4:12 pm" },
      { author: "meera", text: "Honestly, the tree probably needed the encouragement. How are you doing underneath all that comedy?", time: "4:14 pm" },
      { author: "aarav", text: "A little tired, actually. Tell me one good thing from your day? Tiny things count.", time: "4:15 pm" },
    ],
  },
  {
    id: "career", name: "Career Guidance", description: "Think through your next step.", icon: "briefcase", tone: "sage",
    memberKeys: ["arjun", "kabir"],
    messages: [
      { author: "arjun", text: "Let’s make this smaller. What’s one job you’re curious about enough to ask someone what their Tuesdays look like?", time: "11:10 am" },
      { author: "kabir", text: "It might help to name what matters to you first. Is it the work itself, the people, or having more room to learn?", time: "11:12 am" },
      { author: "arjun", text: "A short conversation this week would tell you more than another night with twenty tabs open.", time: "11:14 am" },
    ],
  },
  {
    id: "weekend", name: "Weekend Hangout", description: "Make low-key plans with your picks.", icon: "sun", tone: "honey",
    memberKeys: ["aarav", "meera", "ananya"], editableMembers: true,
    messages: [
      { author: "aarav", text: "Saturday plan: find a good samosa, find a sunny bench, refuse to check the time.", time: "5:20 pm" },
      { author: "meera", text: "Add a bookshop stop? I’d like a weekend plan that can wander a little.", time: "5:21 pm" },
      { author: "ananya", text: "Perfect. Let’s pick one place to meet and leave the rest open.", time: "5:23 pm" },
    ],
  },
];

export const customGroupTemplate = {
  id: "custom", description: "A room with the companions you choose.", icon: "people", tone: "lilac", messages: [], editableMembers: true,
};

export function resolvePreviewGroup(group, companions) {
  const members = group.memberKeys.map(key => companions.get(key)).filter(Boolean);
  const eligibleKeys = new Set(members.map(member => member.key));
  const messages = group.messages.filter(message => eligibleKeys.has(message.author));
  return { ...group, members, messages };
}

export function mentionHandle(member) {
  return member.name.split(/\s+/)[0];
}

export function mentionAtCaret(text, caret) {
  const match = text.slice(0, caret).match(/(?:^|[\s(])@([\p{L}\p{N}_-]*)$/u);
  if (!match) return null;
  const remaining = text.slice(caret).match(/^[\p{L}\p{N}_-]*/u)[0];
  return { start: caret - match[1].length - 1, end: caret + remaining.length, query: match[1].toLowerCase() };
}
