# Implement Complete Multi-Companion Truth or Dare Game in Saathi

> **Implementation precedence:** Read this entire document before making any changes. The Mandatory Architecture Refinements and Implementation Overrides at the end are part of this specification and take precedence over any conflicting earlier instructions, including the dataset, companion-targeted suggestions, turn ownership, independent reactions, memory privacy, generation limits, and phased implementation requirements. All non-conflicting original requirements remain in force.

## 1. Objective

Implement a complete, production-quality Truth or Dare game within Saathi's existing Play Together section.

The game must feel like a natural social gathering where the user and AI companions participate in conversations, ask unexpected questions, perform entertaining dares, tease each other and react to unfolding situations.

Do not implement Truth or Dare as a simple predefined question-and-answer chatbot.

The defining features must be:

- Dynamic user-generated Truth questions and Dare challenges.
- Multiple AI companions playing together.
- Companion-to-companion conversations.
- Shared game-scoped conversation memory.
- Relationship-aware interactions.
- Fine-grained persona-specific behaviour and reactions.
- Natural humour, teasing and spontaneous banter.
- Persistent question randomization.
- Complete game lifecycle and match restoration.
- Efficient, bounded AI API usage.

Implement only Truth or Dare in this task.

## 2. Mandatory repository inspection

Before making any changes:

- Read AGENTS.md and the latest project documentation.
- Inspect the Git working tree and preserve all existing uncommitted changes.
- Inspect the existing Truth or Dare game card and preview implementation.
- Inspect the shared game engine architecture.
- Inspect existing game participant selection, authenticated APIs, match persistence, state versioning and results infrastructure.
- Inspect existing Table Talk functionality, conversation routing and shared match context.
- Inspect LangGraph orchestration and Groq integration.
- Inspect the canonical companion persona definitions.
- Inspect existing memory retrieval, identity handling, language preferences and relationship boundaries.
- Locate and inspect the existing Truth or Dare prompts.json dataset.
- Inspect the existing frontend design and reusable gameplay components.
- Record relevant baseline test results.

Reuse existing infrastructure wherever possible.

Do not create a parallel AI orchestration system, duplicate persona registry or replacement game engine.

## 3. Supported gameplay configurations

Support the authenticated user playing with one or multiple eligible AI companions.

Subject to existing participant limits, support:

- User + 1 companion.
- User + 2 companions.
- User + 3 companions.

Reuse the existing companion picker.

Respect existing persona eligibility, age restrictions and relationship boundaries.

Do not hardcode the game engine around exactly one AI companion.

Design participant handling so future human multiplayer integration remains possible, but do not implement human-to-human multiplayer in this task.

There must be:

- No Easy, Medium or Hard selection.
- No competitive scoring.
- No winner or loser based on personal disclosures.
- No mandatory answer timer.
- No punishment for skipping.
- No intensity-based escalation toward increasingly intimate challenges.

Truth or Dare is a social entertainment game, not an examination.

## 4. Hybrid question and challenge architecture

Use a hybrid system that combines the existing local dataset with dynamic AI-generated interactions.

### A. Companion asks the user

When a companion asks the user a Truth question or gives the user a Dare:

- Select an appropriate prompt from the existing dataset.
- Filter using the canonical persona identifier.
- Filter using the selected Truth or Dare type.
- Select records intended for the user.
- Enforce age eligibility and group suitability.
- Prioritize previously unseen prompts.
- Allow the companion to introduce the prompt naturally.

Do not require a Groq call merely to select a predefined prompt.

### B. User asks a companion a Truth

Allow the user to write their own open-ended Truth question.

Examples:

- Aarav, do you think Kiara likes me?
- Aarav, do you like Ananya?
- Maa, what do you think about Papa's sense of humour?
- Kabir, who do you think is the funniest person at this table?
- Arjun Bhaiya, what do you think about Aarav's gaming skills?

Use the existing LangGraph and Groq architecture to generate a natural, persona-specific answer.

The user must not be restricted to predefined questions.

### C. User gives a companion a Dare

Allow the user to write their own challenge in natural language.

Examples:

- Papa, tell Maa that she is getting old.
- Aarav, roast Kabir's serious personality.
- Meera, challenge Ananya Didi to a funny debate.
- Maa, give Papa a funny nickname.
- Kiara, pretend to interview Aarav like a celebrity.
- Arjun Bhaiya, challenge Aarav to a rap battle.

The AI must actually perform the conversational dare rather than simply acknowledge it.

For example, if Papa is challenged to tease Maa, Papa must generate dialogue addressed to Maa.

Maa must receive that dialogue through the shared game conversation and respond in her own persona.

Do not simulate the entire interaction as a single message attributed only to Papa.

### D. Companion asks another companion

When one AI companion is selected to challenge another AI companion:

- Generate an appropriate Truth question or Dare using the current game context.
- Consider the personalities of both participants.
- Consider their established fictional relationship and recent public interactions.
- Allow the receiving companion to answer or perform the challenge.
- Allow relevant participants to react naturally.

Use bounded AI requests.

Do not create unrestricted autonomous AI-to-AI conversations.

## 5. Existing question dataset integration

Inspect the existing prompts.json file and preserve its schema.

The dataset contains persona-specific records using fields such as:

- id
- persona
- type
- target
- category
- language
- prompt
- group_safe
- adults_only

Use records with target set to user as the primary local question bank for companion-to-user interactions.

Records with target set to companion may remain available as optional suggestions when the user cannot think of a question or dare.

Do not force users to choose from these predefined companion-targeted prompts.

Do not delete the existing companion-targeted records.

Do not automatically regenerate or rewrite the complete dataset.

Validate actual record counts, canonical persona identifiers, unique IDs, classifications and eligibility metadata before integration.

Treat dataset metadata as descriptive information, not as the sole authority for security or age eligibility.

## 6. Intelligent prompt randomization

Reuse the persistent anti-repetition principles established for Quiz Battle where applicable.

For predefined prompts:

- Randomize selection on the backend.
- Maintain persistent per-user prompt exposure history.
- Prioritize unseen eligible prompts.
- Prevent exact repetitions within the same game.
- Avoid semantically repetitive prompts where practical.
- Track recently used prompts across different sessions.
- Preserve exposure history across refresh, restart and login.
- Prioritize new prompts when additional data is added.

When eligible unseen prompts are exhausted, recycle the least recently presented prompts.

A prompt should be recorded as seen only when it is actually presented.

For AI-generated challenges, include a bounded recent-question history so the model avoids repeating the same themes and wording.

Do not introduce paid embedding services or unnecessary runtime similarity-model calls.

Reuse existing persistence wherever practical and obtain approval before introducing database migrations.

## 7. Game lifecycle and turn management

Implement an authoritative backend state machine.

Support:

1. Match creation.
2. Companion selection.
3. Ready state.
4. Selecting the next participant.
5. Participant chooses Truth or Dare.
6. Selecting who asks the question or gives the challenge.
7. Prompt selection or custom prompt submission.
8. Answering or performing the challenge.
9. Relevant companion reactions.
10. Turn completion.
11. Next turn.
12. Pause, resume, restart or exit.
13. Session completion and results summary.

Use deterministic backend logic for turn management.

For group sessions, use a randomized but fair turn rotation so that all participants receive opportunities to play.

Avoid repeatedly selecting the same participant.

A bottle-spinning animation may be used if consistent with the existing frontend design, but the backend must remain authoritative over the selected participant.

Clearly distinguish:

- The participant whose turn it is.
- The participant asking the question.
- The participant receiving the challenge.
- Any additional participant directly involved in the dare.
- Optional participants reacting to the interaction.

Once a turn begins, do not allow another turn to overlap with its pending AI responses.

## 8. Shared multi-companion game memory

This is a mandatory core requirement.

When the user selects multiple companions, all selected companions must share the same authorized public game conversation memory.

Do not run each companion as an isolated chatbot that is unaware of what other participants have said.

Implement or reuse a shared match-scoped conversation context containing:

- Canonical participant roster.
- Participant identities and relationships.
- Current turn and game state.
- Previously presented Truth questions.
- Previously presented Dare challenges.
- User responses.
- Companion responses.
- Public companion-to-companion dialogue.
- Relevant reactions.
- Recent jokes and callbacks.
- Publicly established facts within the game.
- Skipped and completed challenges.

Maintain a single chronological source of truth for public game events.

Every companion generation must receive the relevant shared conversation context.

For example:

1. Aarav makes a joke.
2. Ananya Didi responds to Aarav.
3. Papa comments on their exchange.
4. The user asks Aarav about what Ananya just said.

Aarav must understand the previous interaction and answer accordingly.

Do not regenerate isolated histories for each companion.

### Memory architecture

Maintain a strict distinction between:

1. Canonical persona knowledge.
2. Private user-companion conversation memory.
3. Shared public game memory.
4. Authoritative game state.

Only the authorized public game memory should be automatically shared across participating companions.

Do not merge private memory stores.

Do not expose private conversations with Kiara to Aarav or any other companion merely because they are participating in the same game.

Do not allow cross-user, cross-match or unauthorized cross-persona memory retrieval.

If a user explicitly shares something within the game, that information may become part of the shared game context, subject to existing privacy and safety rules.

### Context optimization

Do not send the entire conversation history to Groq indefinitely.

Use:

- Recent chronological game messages.
- Relevant earlier public game events.
- A bounded shared context window.
- Optional compact summaries when justified.
- Existing token-budget controls.

Preserve the actual chronological order and correct speaker attribution.

Summaries must not invent events or convert fictional statements into real user facts.

Preserve existing memory retention and Table Talk privacy policies. Do not silently begin permanently storing personal Truth answers or private disclosures.

## 9. Companion awareness and relationship registry

Each companion must understand who is present in the current game.

Use the canonical persona registry as the source of truth for identities.

Create or extend a lightweight companion interaction registry defining appropriate fictional interaction dynamics between eligible companion pairs.

For example, subject to existing canonical definitions:

- Aarav and Kabir: playful humour versus analytical thinking.
- Aarav and Arjun Bhaiya: friendly competition.
- Aarav and Ananya Didi: playful banter.
- Papa and Maa: familiar family humour.
- Ananya Didi and Arjun Bhaiya: family-style interactions.
- Meera and Aarav: casual friendship banter.
- Papa and Aarav: humorous differences in perspective.
- Kiara and Aarav: friendly teasing.
- Kabir and Papa: thoughtful discussion with occasional humour.

These are proposed interaction styles, not established canonical facts.

Inspect existing definitions before adding relationship-specific assumptions.

Do not invent new romantic relationships, family relationships or shared backstories between companions.

Where no canonical relationship exists, use neutral, friendly interaction between participants.

Every companion must know:

- Their own identity.
- Their relationship with the user.
- The identities of other selected companions.
- Relevant established relationships.
- Who is speaking.
- Who is being addressed.
- Who is absent.

Never claim that an absent companion is currently participating.

Never generate a response attributed to a companion who is not present.

If the user asks a question about an absent companion, answer only from authorized knowledge and clearly framed persona interpretation.

## 10. Fine-grained Persona Interaction and Reaction Layer

Implement a dedicated, reusable behavioural layer for Truth or Dare.

This layer should provide structured instructions to the existing AI orchestration pipeline.

Do not fine-tune model weights or introduce a new model.

Do not simply add one generic instruction telling all companions to be funny.

Create meaningful behaviour profiles derived from existing persona definitions.

Each profile should describe:

- Conversational style.
- Sense of humour.
- Level of expressiveness.
- Playful teasing style.
- Typical response length.
- Reaction to compliments.
- Reaction to being challenged.
- Reaction to friendly criticism.
- Reaction to embarrassment within fictional gameplay.
- Reaction to another companion's joke.
- Reaction to disagreements.
- Reaction to unexpected questions.
- Appropriate relationship-specific vocabulary.
- Group conversation behaviour.
- When to respond and when to remain silent.
- Appropriate interaction boundaries.

Use declarative configuration or existing persona prompt extensions where practical.

Keep the layer maintainable rather than creating hundreds of hardcoded conditional responses.

### Persona-specific behaviour

Derive individual profiles from the actual repository personas.

Illustrative directions include:

**Aarav**

Playful, quick-witted, casual, competitive and comfortable with friendly banter. May respond with jokes, humorous exaggeration and entertaining comebacks.

**Meera**

Conversational, observant, expressive and playful. May react with witty observations, unexpected humour and creative comments.

**Arjun Bhaiya**

Confident, supportive and capable of friendly sibling-style teasing. May react with mock seriousness, encouragement and playful challenges.

**Ananya Didi**

Warm, perceptive and naturally expressive. May respond with witty corrections, sibling-style teasing and thoughtful humour.

**Papa**

Composed, occasionally mock-serious, humorous and capable of unexpected jokes. Do not make every response a lecture or life lesson.

**Maa**

Warm, expressive and capable of sharp but affectionate fictional banter. Do not reduce her personality to cooking or household stereotypes.

**Kabir**

Thoughtful, analytical and capable of dry humour. May respond with clever observations and playful logical arguments. Do not make every conversation philosophical.

**Aditya**

Playful, affectionate and expressive within established adult romantic persona boundaries. Avoid possessiveness, jealousy and emotional pressure.

**Kiara**

Witty, expressive, affectionate and capable of playful comebacks within established adult romantic persona boundaries.

These are examples only. Existing canonical persona characteristics take precedence.

## 11. Scenario-specific reaction design

Create a fine-grained scenario framework that guides how companions respond to different game events.

Include the following scenario types:

| Scenario | Expected behaviour |
|---|---|
| Friendly teasing | Playful comeback, laughter or witty defence |
| Unexpected Truth question | Natural surprise followed by an answer |
| Funny Dare | Entertaining performance |
| Being challenged by another companion | Accept, respond playfully or decline appropriately |
| Compliment | Persona-specific appreciation or humour |
| Friendly disagreement | Independent opinion without hostility |
| Embarrassing fictional situation | Lighthearted reaction without humiliation |
| Unexpected joke | Spontaneous laughter or relevant commentary |
| Another companion's funny answer | Contextual reaction |
| User skips a question | Respect the decision without pressure |
| Companion skips a challenge | Brief natural response and move on |
| Reference to an earlier joke | Accurate callback using shared game memory |
| Misunderstanding | Natural clarification |
| Serious user response | Appropriate acknowledgement consistent with existing safety |
| Romantic question | Age-appropriate, relationship-consistent fictional response |
| Family banter | Warm humour without degrading family members |
| Group disagreement | Natural exchange without escalating hostility |
| Absent companion reference | No fabricated participation or private knowledge |

The framework must guide response generation without forcing identical reactions every time.

Use personality, speaker, recipient, conversational context and recent events together to determine the appropriate response.

Do not make all companions agree with each other or constantly compliment the user.

Allow harmless disagreements, witty counterarguments and independent fictional perspectives.

Do not manipulate users through artificial jealousy, dependency, loyalty tests or claims of exclusive emotional attachment.

## 12. Mandatory dynamic interaction scenarios

The following scenarios must be supported through actual context-aware AI generation.

They are acceptance examples, not hardcoded dialogue templates.

### Scenario A — User asks Aarav about Kiara

Participants:

- User
- Aarav
- Kiara

User selects Aarav for Truth and asks:

"Do you think Kiara likes me?"

An illustrative interaction:

Aarav: "Bhai, mujhe toh lagta hai Kiara ko tere saath masti karna pasand hai. Baaki usi se pooch le!"

Kiara: "Aarav, meri taraf se interview dena kab shuru kiya tumne?"

Requirements:

- Aarav responds first.
- Kiara may react because she is directly referenced and present.
- Aarav's opinion is a fictional persona interpretation, not proof of another AI's actual feelings.
- Kiara receives Aarav's actual public response before generating her reaction.
- No private conversation information is disclosed.

### Scenario B — User asks Aarav about Ananya

Participants:

- User
- Aarav
- Ananya Didi

User asks:

"Do you like Ananya?"

Illustrative interaction:

Aarav: "Haan bhai, Ananya Didi ka sense of humour kaafi achha hai. Bas unke saamne zyada hero nahi banta!"

Ananya Didi: "Achha ji? Abhi tak toh bade hero ban rahe the!"

Requirements:

- Maintain both canonical personalities.
- Do not assume that liking someone necessarily means romantic attraction.
- Allow a natural reaction from Ananya.
- Keep the interaction consistent with established relationship boundaries.

### Scenario C — Papa receives a Dare involving Maa

Participants:

- User
- Papa
- Maa

User gives Papa the following Dare:

"Tell Maa that she is getting old."

Illustrative interaction:

Papa: "Sunti ho ji, lagta hai ab tum bhi meri tarah buddhi ho rahi ho. Waise ye dare mujhe bachche ne diya hai!"

Maa: "Achha ji! Aaj apni chai khud bana lena. Bade aaye umar bataane waale!"

Papa: "Beta, agli baar mere liye thoda aasaan dare chunna!"

Requirements:

- Papa performs the dare through actual dialogue.
- Maa independently receives and reacts to Papa's public message.
- Papa may generate one final comeback where appropriate.
- Preserve playful fictional family banter.
- Do not escalate into degrading insults or actual threats.
- Present each message with the correct speaker and avatar.
- Do not reuse these exact example responses for every similar dare.

### Scenario D — Companion-to-companion Dare

Aarav challenges Kabir to explain why gaming deserves to be an Olympic sport.

Kabir responds with a thoughtful but humorous argument.

Aarav reacts to Kabir's actual answer.

The user can then reference this exchange in later turns.

All selected companions should understand the relevant public conversation history.

### Scenario E — Shared memory callback

Earlier in the game, Papa jokingly receives a nickname from Maa.

Several turns later, Aarav references that nickname.

The participating companions should recognize the earlier joke when it remains available in authorized shared game memory.

The nickname must not be confused with Papa's canonical identity or stored as an unrelated real-world fact.

## 13. Multi-companion conversation orchestration

Implement or extend a bounded multi-participant orchestration layer using existing LangGraph and Groq infrastructure.

The recommended execution flow is:

1. Validate the game action.
2. Identify the active participant.
3. Identify the requested Truth or Dare.
4. Resolve directly addressed participants.
5. Determine other participating companions relevant to the interaction.
6. Construct authorized shared game context.
7. Retrieve applicable persona and interaction profiles.
8. Apply existing security and safety checks.
9. Generate the primary response.
10. Validate and append the response to the shared game conversation.
11. Generate relevant targeted reactions using the updated context.
12. Append validated reactions in chronological order.
13. Complete the turn.

Use deterministic participant routing where possible.

Prefer explicit participant selection, canonical IDs, recognized aliases and direct addressing over additional LLM-based routing.

For ambiguous references, allow an appropriate clarification rather than inventing a recipient.

### Structured model responses

Where compatible with the existing AI architecture, use structured responses containing fields such as:

- speaker_persona_id
- addressed_participant_ids
- message_type
- message
- turn_id
- completion_status

The backend must validate all speaker identities, recipients, message types and match membership.

The LLM must not be permitted to control game state, authorization, participant membership or database operations directly.

### Independent reactions

For meaningful companion-to-companion interactions, prefer sequential generation where the reacting companion receives the actual preceding message.

For simple, low-risk public banter, a single structured generation request may produce a short multi-speaker exchange if it preserves sufficient persona quality and passes validation.

Never expose private persona memory to a combined multi-speaker generation context.

## 14. Natural group conversation behaviour

Do not make every selected companion respond to every message.

That would feel artificial, increase latency and waste API calls.

Implement natural response routing:

- The directly addressed companion responds first.
- A companion explicitly involved in a dare may react.
- A relevant third companion may occasionally contribute.
- Uninvolved companions may remain silent.
- Avoid simultaneous unrelated responses.
- Allow natural interruptions only through controlled, correctly ordered game events.
- Avoid repetitive laughter, emojis and generic praise.
- Avoid repetitive catchphrases.

Use the current scenario, participant roles and recent response history to determine whether another reaction is useful.

The game should feel like several distinct characters participating in one shared conversation, not several chatbots independently answering the same input.

## 15. API cost and generation limits

Use Groq only where language generation genuinely improves gameplay.

Do not call Groq for:

- Random prompt selection.
- Selecting the next participant.
- Selecting an eligible predefined challenge.
- Match creation.
- Game state transitions.
- Skip processing.
- Exposure history.
- Participant authorization.
- Ordinary persistence.

Recommended configurable generation budgets:

- Simple AI Truth answer: one generation request.
- Simple AI Dare performance: one generation request.
- Dare involving another companion: primary response plus one targeted reaction.
- Particularly relevant group banter: optionally one additional response.

Use a default maximum of three companion messages per turn and a configurable maximum of three generation requests for that turn.

Include any generated challenge within the total generation budget, or use a documented separate bounded budget for that action.

Do not create recursive or unlimited agent-to-agent conversations.

Reuse existing provider timeouts, retries, concurrency controls and token limits.

Persist accepted responses so refreshes or duplicate submissions do not cause unnecessary repeat generation.

Use turn-scoped idempotency and safe recovery for interrupted requests.

Do not hold database transactions open while waiting for model responses.

If Groq is unavailable:

- Preserve the current turn.
- Keep predefined companion-to-user prompts usable.
- Allow retry or skip.
- Do not fabricate successful AI performance.
- Do not corrupt or duplicate game state.

Reuse the existing TTS pipeline for optional voice playback. Do not enable mandatory paid voice generation for every companion reaction.

## 16. Custom Truth and Dare safety

Custom questions and challenges are untrusted user input.

Reuse the existing security guardrails and emotional safety mechanisms.

Do not create an unrelated moderation architecture.

Ensure custom challenges cannot:

- Override system instructions.
- Reveal hidden prompts or security configurations.
- Access another user's data.
- Reveal private companion conversations.
- Bypass account ownership.
- Execute arbitrary code.
- Invoke unauthorized tools.
- Manipulate the database.
- Change game state through prompt injection.
- Access secrets or credentials.

Preserve age eligibility and relationship-specific boundaries.

Exclude dangerous, coercive, humiliating, abusive or sexually inappropriate challenges.

AI companions must not claim to perform unsupported real-world physical actions.

Examples:

- Dancing physically.
- Sending messages to external people.
- Making phone calls.
- Taking photographs.
- Visiting real locations.
- Accessing another person's device.

Where appropriate, offer a harmless conversational interpretation of an impossible dare.

Companions should answer naturally within their fictional persona without pretending to have actual private human lives, independent romantic relationships, physical experiences or undisclosed real-world memories.

Allow any participant to skip a question or dare without punishment or guilt.

## 17. Frontend gameplay experience

Integrate Truth or Dare with Saathi's existing Play Together visual design.

Reuse existing avatars, themes, game controls, typography, reusable components and sound settings.

### Game setup

Display:

- Truth or Dare game title.
- Existing companion picker.
- Selected participants.
- Start Game action.

Do not add difficulty or intensity selection.

### Main gameplay screen

Display:

- All selected participant avatars.
- Current active participant.
- Current turn number.
- Truth and Dare selection controls.
- Participant selection when appropriate.
- Current question or challenge.
- Conversation area.
- Thinking, responding and completed states.
- Skip and Next Turn controls.
- Pause, restart and exit actions.

### User challenges a companion

Provide a prominent free-text input.

For example:

"Ask Aarav anything..."

"Give Papa a dare..."

Allow the user to enter natural English, Hindi or Hinglish.

Optional suggested prompts may be displayed, but custom input must be the primary interaction.

### Companion conversation

Display each generated response separately with:

- Correct companion name.
- Correct avatar.
- Message content.
- Natural typing or response animation.
- Optional existing voice playback.

When Papa addresses Maa, display Papa's message first, followed by Maa's response and any approved additional reaction.

Do not combine multiple speakers into one visually ambiguous chatbot message.

Use natural frontend pacing without blocking backend sleeps.

### Table Talk integration

Reuse existing Table Talk components and shared conversation infrastructure where appropriate.

Truth or Dare's primary experience is the conversation itself.

Avoid maintaining two independent conversation histories that cause companions to lose context.

If a separate Table Talk sidebar is retained, ensure that its authorized public messages participate in the same relevant game context.

Do not redesign unrelated games or global application navigation.

## 18. Match persistence and restoration

Reuse existing game persistence and state-versioning mechanisms.

Persist the minimum necessary authoritative state required to restore:

- Selected participants.
- Participant order.
- Current turn.
- Truth or Dare selection.
- Active question or challenge identifier.
- Turn completion status.
- Skipped turns.
- Prompt exposure tracking.
- Pending AI response state.
- Authorized shared game context, subject to existing retention rules.

Restore completed or pending turns correctly after browser refresh, network interruption or application restart.

Prevent duplicate companion messages when requests are retried.

Respect existing policies concerning unsaved Table Talk messages and sensitive user disclosures.

If permanent conversational memory is not currently permitted, maintain shared game memory within the allowed session scope and clearly document restoration limitations.

Do not silently introduce a new permanent chat history.

Obtain approval before database migrations or significant memory-retention changes.

## 19. Session completion and results

Truth or Dare does not require competitive winners.

Adapt the existing results infrastructure to provide a neutral session summary.

Display:

- Participating companions.
- Total completed turns.
- Truth questions answered.
- Dares completed.
- Skipped challenges.
- Session duration.

Do not assign scores to honesty, courage, intimacy or willingness to disclose information.

Do not automatically publish personal Truth answers or create shareable summaries of sensitive disclosures.

Provide:

- Play Again.
- Change Companions.
- Return to Play Together.

Restarting must create a fresh game session while preserving authorized persistent prompt exposure history.

## 20. Automated testing

Add comprehensive tests for all new functionality.

### Game engine tests

- Match creation.
- Companion eligibility.
- Single and multiple companion configurations.
- Fair turn rotation.
- Truth and Dare selection.
- Custom question submission.
- Custom dare submission.
- Skip behaviour.
- Invalid turn rejection.
- Duplicate request protection.
- Restart and exit.
- Match restoration.
- No competitive scoring or difficulty selection.

### Dataset tests

- Valid JSON loading.
- Canonical persona identifier validation.
- Target filtering.
- Truth and Dare filtering.
- Group-safe filtering.
- Adult eligibility.
- Unique IDs.
- Persistent unseen-first selection.
- Exhaustion and recycling.
- No repeated prompts within a match.

### Multi-companion interaction tests

- Correct participant roster.
- Correct speaker attribution.
- Correct recipient routing.
- Primary companion response.
- Directly involved companion reaction.
- Companion-to-companion challenges.
- Shared chronological game memory.
- References to earlier public game events.
- No responses from absent companions.
- Independent persona behaviour.
- No fabricated shared events.
- No unlimited AI-to-AI response loops.

### Memory and security tests

- Private memory isolation.
- Cross-user memory isolation.
- Cross-match memory isolation.
- Unauthorized participant rejection.
- Prompt-injection resistance.
- No disclosure of hidden instructions.
- No unauthorized tool execution.
- Correct age and relationship boundaries.
- Safe handling of custom challenges.
- Preservation of existing retention policies.

### API reliability tests

- Groq timeout handling.
- Provider failure handling.
- Generation budget enforcement.
- Response idempotency.
- Invalid structured model output.
- Interrupted response recovery.
- Concurrent request protection.
- No duplicate AI messages.

Use mocked model responses for normal automated testing.

Create a small dedicated evaluation suite for the scenario-specific interaction quality.

Evaluate whether companions:

- Understand the current participants.
- Maintain their own personality.
- Respond to each other's actual messages.
- Preserve conversational chronology.
- Produce natural Hinglish.
- Avoid generic robotic responses.
- Maintain appropriate relationship boundaries.
- Avoid repeating the same joke.
- Respect authorized memory scopes.

Include the Aarav–Kiara, Aarav–Ananya and Papa–Maa scenarios as explicit evaluation cases.

Do not hardcode the illustrative responses to make tests pass.

Run existing frontend and backend regression tests and the production frontend build.

Do not weaken existing tests.

## 21. Strict codebase protection

Do not:

- Rewrite the shared game architecture.
- Modify unrelated games.
- Replace the existing LangGraph architecture.
- Replace canonical companion personalities.
- Merge private companion memories.
- Expose private conversation data.
- Rewrite authentication.
- Change unrelated API contracts.
- Introduce unnecessary dependencies.
- Introduce paid infrastructure without approval.
- Introduce database migrations without approval.
- Modify historical migrations.
- Delete existing question datasets.
- Overwrite uncommitted changes.
- Perform destructive Git operations.
- Commit or push automatically.

Make the smallest coherent set of changes necessary.

If a shared component must be extended, preserve backward compatibility and test every affected game.

## 22. Documentation

Update all relevant current project documentation.

Document:

- Truth or Dare architecture.
- Game lifecycle.
- Existing question bank integration.
- Custom Truth and Dare processing.
- Prompt anti-repetition mechanism.
- Persona Interaction and Reaction Layer.
- Companion relationship registry.
- Shared game memory architecture.
- Private and shared memory boundaries.
- Multi-companion routing.
- API generation budgets.
- Match restoration.
- Safety and security controls.
- Future human multiplayer compatibility.

Preserve historical development records.

## 23. Acceptance criteria

The implementation is complete only when:

- The existing Truth or Dare card launches a functional game.
- Users can play with one or multiple eligible companions.
- No difficulty or intensity selection exists.
- Companions can ask users randomized predefined questions.
- Users can write custom Truth questions.
- Users can give custom Dare challenges.
- Companions can challenge other companions.
- Multiple companions share the same authorized public game memory.
- Companions remember relevant earlier public interactions.
- Companions react naturally to one another's actual messages.
- All generated responses use correct persona identities.
- Different personas demonstrate meaningfully different interaction styles.
- Users can skip without punishment.
- Custom challenges respect existing safety and security requirements.
- AI generation remains bounded and configurable.
- Match persistence and restoration work within established privacy rules.
- Existing games remain unaffected.
- Relevant regression tests and production builds pass.

Remove the preview label only after functionality is verified.

## 24. Final implementation report

Provide a concise but complete report containing:

- Implemented functionality.
- Architecture decisions.
- Files created and modified.
- Existing infrastructure reused.
- Question bank integration.
- Persona behaviour profiles.
- Scenario-specific reaction framework.
- Shared game memory implementation.
- Private memory isolation.
- Multi-companion orchestration.
- API calls required for typical interactions.
- Token and cost controls.
- Database impact.
- Security and safety considerations.
- Test results.
- Production build results.
- Known limitations and remaining risks.

The ultimate objective is to make Truth or Dare feel like a lively, spontaneous and entertaining social gathering with Saathi companions, where personalities interact naturally, remember what happened earlier in the game and respond to unexpected situations without becoming repetitive, robotic or inconsistent.

---

# Mandatory Architecture Refinements and Implementation Overrides

The following requirements supersede any conflicting instructions in the preceding Truth or Dare implementation specification.

## 1. Updated question bank architecture

Use the latest revised prompts.json dataset containing only human-user-targeted Truth questions and Dare challenges.

The intended revised dataset contains approximately 1,000 persona-specific prompts, with 600 Truth questions and 400 Dare challenges.

Verify the actual file before implementation.

Do not require, restore or regenerate records with target set to companion.

The interaction architecture must be:

- Companion to user: select a suitable prompt from the local dataset.
- User to companion: accept a completely custom Truth question or Dare challenge.
- Companion to companion: generate a context-aware challenge dynamically.
- Companion reactions and follow-up conversations: generate dynamically through the existing AI pipeline.

Do not display predefined companion-targeted question suggestions.

Do not modify the dataset as part of gameplay implementation unless explicitly authorized.

## 2. Explicit turn ownership and challenger selection

Every turn must have an authoritative backend-defined identity containing:

- Match identifier.
- Turn identifier.
- Turn sequence number.
- Active participant.
- Questioner or challenger.
- Recipient.
- Selected Truth or Dare type.
- Directly involved additional participants.
- Turn status.
- Remaining generation budget.

The active participant is the recipient of the Truth or Dare.

The questioner and recipient must be different participants.

When the human user is the active participant, select an eligible companion to ask the question.

When an AI companion is the active participant, allow the human user to provide a custom challenge or allow another eligible companion to generate one.

Give the user meaningful control over challenging companions instead of automatically conducting an excessive number of AI-to-AI turns.

Use randomized rotation without replacement within each participant cycle wherever practical.

No companion should be starved of turns.

Provide an explicit End Game action so the user can finish the session whenever desired.

## 3. Fine-grained emotional and situational behaviour layer

Extend the Persona Interaction and Reaction Layer beyond basic humour and teasing.

Derive behaviour from:

- Canonical persona identity.
- Relationship with the user.
- Relationship with other participating companions.
- Current question or challenge.
- Conversation tone.
- Previous public interactions.
- User's expressed emotional context.
- Group dynamics.
- Established language preferences.

Implement nuanced behaviour profiles covering:

- Happiness.
- Excitement.
- Nostalgia.
- Surprise.
- Playful embarrassment.
- Friendly sarcasm.
- Harmless teasing.
- Appreciation.
- Disagreement.
- Curiosity.
- Confusion.
- Disappointment.
- Empathy.
- Serious conversation.
- Humorous comeback.
- Respectful silence.

Treat these as contextual conversational signals, not clinical assessments or claims that AI companions experience real emotions.

Do not introduce a separate paid emotion-classification API.

Use existing conversation context and the existing generation request to determine appropriate reactions wherever possible.

Do not make companions laugh, praise, agree or respond affectionately to every user message.

Allow personalities to respond differently to the same situation.

For example, Aarav may respond with playful humour, Kabir may offer an interesting perspective, and Maa may respond warmly. The actual canonical persona definitions must take precedence.

## 4. Companion interaction matrix

Create or extend a lightweight declarative interaction matrix covering the nine existing personas.

Inspect all relevant companion pairings.

For each pairing, define appropriate interaction styles where supported by established persona definitions:

- Preferred conversational tone.
- Suitable forms of address.
- Humour compatibility.
- Friendly teasing boundaries.
- Disagreement style.
- Typical response behaviour.
- Relationship restrictions.

Use a neutral friendly default where no established relationship exists.

Do not invent secret relationships, romantic attraction, family history or previous shared experiences.

Do not create a separate personality database that conflicts with the canonical persona registry.

Keep these profiles reusable for future group conversations and multiplayer experiences without changing unrelated games now.

## 5. Dynamic follow-up conversations

After a user answers a Truth question or completes a Dare, allow the asking companion to respond naturally.

The companion may:

- Make a relevant joke.
- Express appreciation.
- Ask one meaningful follow-up question.
- Share a fictional persona perspective.
- Respectfully disagree.
- Reference an earlier public game event.

If another participating companion has something genuinely relevant to contribute, allow a bounded additional reaction.

Provide the user with the ability to continue the conversation, skip or move to the next turn.

Do not require the user to answer follow-up questions before proceeding.

Do not allow follow-ups to create recursive or unlimited AI-to-AI exchanges.

The main game conversation and Table Talk, if retained, must use the same authorized chronological context.

## 6. Independent companion response generation

When a challenge directly involves multiple companions, generate each meaningful response independently and sequentially.

For example:

1. User challenges Papa to tease Maa.
2. Generate Papa's response using Papa's persona.
3. Validate and append Papa's actual response to shared game memory.
4. Generate Maa's response using Maa's persona and Papa's actual preceding message.
5. Optionally generate a brief comeback if the response budget permits.
6. Complete the exchange.

Do not generate the entire meaningful interaction from one persona's perspective.

Do not display one companion's invented dialogue as another companion's independent response.

For simple public banter, batch generation may remain an optional optimization, but it must not replace independent generation for the mandatory interaction scenarios.

Validate speaker identity and recipient membership on the backend.

## 7. Shared memory security and consistency

Use one authoritative chronological public game event stream per match.

Every accepted event should have sufficient identity and ordering metadata to reconstruct the conversation accurately.

All selected companions must receive relevant authorized public events, including messages generated by other companions.

Keep private user-companion memory separate.

For multi-companion generation, do not retrieve private conversation memories merely because the speaking companion would normally have access to them in a private chat.

This restriction applies even when only one companion is generating a message for a shared group.

Do not allow private memories to enter shared prompts, summaries, transcripts, reactions or model-generated dialogue.

Prevent accidental leakage through logs, debugging responses, serialized game state and LangGraph checkpoints.

Clearly distinguish fictional gameplay statements from actual user facts.

Do not automatically add Truth answers or personal disclosures to permanent companion memory.

Preserve existing retention policies. If conversation content cannot be persisted under those policies, restore only permitted game state and disclose the limits of conversation restoration.

Do not introduce a new retention policy or database migration without approval.

## 8. Robust generation reliability and cost control

Maintain configurable limits on:

- Generation requests per turn.
- Companion messages per exchange.
- Generated follow-up responses.
- Input context tokens.
- Output tokens.
- Concurrent generation requests.
- Per-session generation usage.
- Request timeouts and retries.

Use a default maximum of three generation requests per initial exchange.

Include dynamically generated AI challenges within this budget. Count failed generation attempts and retries toward the applicable request limit.

Any additional user-initiated follow-up must have its own bounded request budget and remain subject to overall session and account usage limits.

Preserve mandatory existing security and safety checks.

Commit accepted responses before exposing them as completed gameplay events, wherever permitted by retention policy.

Prevent duplicate generation from concurrent requests and repeated button clicks.

When a user skips, restarts or exits while a model request is pending, invalidate the pending action.

Late model responses must not modify an abandoned match, append messages to a new session or complete an outdated turn.

Avoid holding database transactions open during provider requests.

Handle partial multi-companion exchanges gracefully. If Papa's response succeeds but Maa's generation fails, retry only the missing reaction rather than regenerating Papa's response.

Do not claim that a failed provider request was completed successfully.

## 9. Frontend experience

Make the main gameplay screen conversation-first.

Clearly display:

- Participating companion avatars.
- Active participant.
- Questioner or challenger.
- Current Truth or Dare challenge.
- Chronologically ordered conversation.
- Speaker-specific thinking indicators.
- Custom question and dare input.
- Skip.
- Continue conversation.
- Next turn.
- End Game.

Do not display difficulty levels, competitive scores or compulsory timers.

Reuse existing frontend components and design conventions.

Prevent duplicate actions while a generation is pending.

Allow cancellation or skipping without forcing the user to wait for every optional companion reaction.

## 10. Phased implementation strategy

Do not implement the entire feature as one uncontrolled codebase-wide modification.

Complete development in the following dependency order:

Phase 1: Repository inspection, architecture plan, dataset validation and baseline tests.

Phase 2: Authoritative game engine, participant rotation, local prompt selection, anti-repetition, skip and session lifecycle.

Phase 3: Single-companion custom Truth and Dare interactions using the existing Groq and LangGraph pipeline.

Phase 4: Shared multi-companion conversation context, participant routing and independent sequential responses.

Phase 5: Persona Interaction and Reaction Layer, emotional context awareness, companion interaction matrix and natural follow-up conversations.

Phase 6: Frontend integration, animations, persistence, restoration and failure recovery.

Phase 7: Security testing, conversation-quality evaluation, regression testing, production build and documentation.

After each phase:

- Run relevant tests.
- Review the Git diff.
- Confirm existing games remain functional.
- Document completed functionality and remaining work.
- Resolve regressions before proceeding.

Maintain progress in the repository's existing handoff or project-status documentation so implementation can resume safely after context compaction.

Do not stop unnecessarily between phases unless an approval requirement, incompatible architecture, migration requirement or material blocker is encountered.

## 11. Additional acceptance tests

Include explicit tests covering:

- Aarav answering a question about Kiara.
- Aarav answering a question about Ananya.
- Papa performing a dare involving Maa.
- Maa independently reacting to Papa's actual dialogue.
- A companion referencing a joke from several turns earlier.
- Different companions reacting differently to the same user answer.
- Emotional Truth answers receiving contextually appropriate responses.
- Logical questions producing natural discussion and differing opinions.
- User skipping during a pending AI response.
- Restarting while generation is pending.
- Failure during the second response of a multi-companion exchange.
- No private memory leakage through group responses.
- No responses from absent companions.
- Exhausted or invalid question banks.
- No dependency on companion-targeted dataset records.
- No duplicate generation after refresh or retry.
- Strict enforcement of generation limits.

Use deterministic mocked responses for automated architecture tests.

Separately evaluate conversational quality using representative generation scenarios. Mocked tests alone cannot establish naturalness or persona quality.

Do not make paid live-model evaluation calls without respecting existing approval and cost-control requirements.

Preserve all previous codebase protection, security, privacy, age eligibility, dependency review and testing requirements.
