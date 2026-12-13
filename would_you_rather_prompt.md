# Implement Complete Multi-Companion Would You Rather Game in Saathi

## 1. Objective

Implement a complete, production-quality Would You Rather game within Saathi's existing Play Together section.

The game should feel like an entertaining social gathering where the user and AI companions make interesting decisions, express their opinions, explain their reasoning, disagree naturally, tease one another and participate in meaningful conversations.

Do not implement Would You Rather as a simple question-and-answer game in which companions randomly select options.

The defining features must be:

- Integration with the existing curated 2,000-question dataset.
- Universal and persona-specific questions.
- Independent personality-based companion decisions.
- Option selection and explanation within a single Groq API call per companion.
- Custom user-created questions.
- Single-companion and multi-companion gameplay.
- Shared match-scoped conversation memory.
- Emotional and logical reasoning.
- Natural companion-to-companion reactions.
- Friendly disagreements and follow-up conversations.
- Persistent question randomization and anti-repetition.
- Complete game lifecycle, round history and restoration.
- Efficient, bounded and configurable API usage.

Implement only Would You Rather in this task.

## 2. Mandatory repository inspection

Before making any changes:

- Read AGENTS.md and the latest project documentation.
- Inspect the Git working tree and preserve all existing uncommitted changes.
- Inspect the existing Would You Rather game card and preview implementation.
- Inspect the shared game engine architecture.
- Inspect authenticated game APIs, match persistence, participant management, state versioning and results infrastructure.
- Inspect the existing companion picker.
- Locate and inspect the Would You Rather question dataset.
- Inspect the existing Truth or Dare implementation, if available.
- Inspect the Persona Interaction & Reaction Layer and companion interaction registry, if implemented.
- Inspect shared game memory and Table Talk functionality.
- Inspect the existing LangGraph and Groq orchestration.
- Inspect canonical companion personalities, relationship definitions, language preferences and age eligibility.
- Inspect reusable frontend gameplay components.
- Record relevant baseline test results.

Reuse existing infrastructure wherever possible.

Do not create a parallel game engine, duplicate persona registry, independent memory system or replacement AI orchestration architecture.

If a capability described in this specification does not yet exist, implement only the minimum scoped extension necessary for Would You Rather.

Do not assume that previously proposed features have already been implemented.

## 3. Supported gameplay configurations

Reuse the existing authenticated companion picker.

Subject to existing participant limits, support:

- User + 1 AI companion.
- User + 2 AI companions.
- User + 3 AI companions.

Respect existing age eligibility and companion relationship restrictions.

Design participant management so future human multiplayer support remains possible, but do not implement human-to-human multiplayer in this task.

There must be:

- No Easy, Medium or Hard difficulty selection.
- No correct or incorrect answers.
- No competitive scoring.
- No mandatory answer timer.
- No winner or loser based on personal opinions.
- No punishment for skipping.
- No personality assessment based on the user's choices.

Would You Rather is a social conversation game, not a quiz or psychological assessment.

## 4. Gameplay modes

Implement the following two gameplay modes.

### Mode A — Everyone Chooses

This must be the default gameplay mode.

Present the same question and two options to the user and every selected companion.

Each participant independently selects one option.

All selections remain hidden until the voting phase is complete.

After the reveal:

- Display every participant's selected option.
- Display each companion's generated explanation.
- Calculate the percentage of participants selecting each option.
- Allow natural reactions and friendly disagreements.
- Allow the user to explain their own decision voluntarily.
- Allow an optional follow-up conversation.
- Allow the user to continue to the next question.

### Mode B — Ask a Companion

Allow the user to create a completely custom Would You Rather question for a selected companion.

Provide inputs for:

- Question or scenario.
- Option A.
- Option B.
- Target companion.

For example:

"Papa, would you rather cook food yourself for a week or let Maa choose everything you watch on TV for a month?"

Papa should independently evaluate both options, select one and explain his decision.

If Maa is also participating, she may react to Papa's actual response.

The user is not required to vote in this mode.

Other participating companions may react, but must not be counted as voters unless explicitly included in the question.

Do not require a predefined dataset question for this mode.

Custom questions may also be addressed to everyone, using the independent voting rules of Everyone Chooses.

Do not implement Guess Their Choice, competitive prediction scoring or additional game modes in this task.

## 5. Existing question dataset integration

Locate and inspect the existing Would You Rather JSON dataset.

The intended dataset contains exactly 2,000 questions:

- 1,100 universal questions.
- 900 persona-specific questions.
- 100 dedicated questions for each of the nine personas.

Verify actual counts and identifiers instead of assuming the dataset matches the intended specification.

The intended category distribution is:

| Category | Questions |
|---|---:|
| Love, romance and relationship decisions | 250 |
| Funny and relatable situations | 220 |
| Logical dilemmas | 200 |
| Emotional and meaningful choices | 180 |
| Family and parents | 150 |
| Moral and ethical decisions | 150 |
| Friendship and loyalty | 150 |
| Career, money and ambitions | 150 |
| Impossible and life-or-death dilemmas | 100 |
| Childhood and nostalgia | 100 |
| Travel and adventure | 100 |
| Movies, entertainment and gaming | 100 |
| Lifestyle and everyday choices | 100 |
| Superpowers and fantasy | 50 |
| Total | 2,000 |

Preserve the existing dataset schema.

A representative record may resemble:

```json
{
  "id": "wyr_universal_0001",
  "persona": "universal",
  "category": "career_money",
  "language": "hinglish",
  "question": "Career mein tum kya choose karoge?",
  "option_a": "Zyada paise, lekin bahut kam free time",
  "option_b": "Kam paise, lekin apne liye zyada waqt",
  "group_safe": true,
  "adults_only": false
}
```

Use the actual repository schema and canonical category values.

The dataset must contain questions and options, not predefined AI responses.

Do not add:

- Correct answers.
- Predefined companion selections.
- Predefined explanations.
- Predefined personality reactions.
- Difficulty levels.
- Scores.
- Winners.

A persona-specific question indicates which companion may naturally introduce that question. It does not restrict eligible participating companions from answering it.

Do not regenerate or substantially modify the dataset as part of gameplay implementation without explicit authorization.

If the expected dataset is missing, incomplete or incompatible, report the issue and continue with independently implementable functionality where possible.

## 6. Intelligent question selection and randomization

Implement backend-controlled question selection.

Support:

- Universal questions.
- Questions belonging to selected companions.
- Optional category selection.
- A mixed Surprise Me category as the default.
- Age-appropriate filtering.
- Group suitability filtering.
- Persistent anti-repetition.

Prioritize previously unseen eligible questions.

Maintain persistent per-user exposure history across:

- Matches.
- Restarts.
- Browser refreshes.
- Login sessions.
- Devices, where supported by existing persistence.

Avoid repeating the same question within a match.

Avoid presenting semantically identical questions or questions with reversed options as distinct questions where practical.

When unseen eligible questions are exhausted, prioritize the least recently presented questions.

Do not repeat questions within the current match simply to maintain an arbitrary category distribution. If no eligible unique questions remain, offer a different eligible category or allow the session to end.

Record a question as seen only when it has been presented to the user.

Handle concurrent matches and duplicate requests so question exposure history remains consistent.

Randomize option display order where appropriate.

The randomized option mapping must be generated once by the backend and remain identical for all participants throughout the round.

Persist that mapping so refreshes and retries cannot reverse the meaning of a previously submitted vote.

Do not use Groq for question selection, randomization or eligibility filtering.

Do not introduce paid embedding services for duplicate detection.

## 7. Mandatory persona-based decision-making

This is the most important requirement of the game.

AI companions must not randomly select Option A or Option B.

Do not randomly choose an option and then ask Groq to invent an explanation defending that choice.

Instead, every companion must independently evaluate both options according to its canonical personality, values, priorities, reasoning style and authorized shared game context.

Groq must perform both tasks in the same generation request:

1. Select the option that best aligns with the companion's personality and the specific situation.
2. Generate a natural explanation of why that option was selected, including the companion's personal perspective.

Do not make separate API calls for selecting an option, generating an explanation and determining conversational tone.

Do not use hardcoded rules such as:

- Aarav always chooses adventure.
- Maa always chooses family.
- Papa always chooses financial stability.
- Kabir always chooses logic.
- Kiara always chooses love.

Personality traits must influence decisions without making companions predictable or stereotypical.

Different questions may contain different trade-offs, and the same companion may reasonably make different choices in different situations.

Companions must not automatically agree with the user.

Companions must not be forced to disagree merely to create variety.

Agreement and disagreement should emerge naturally from the decision-making process.

## 8. Persona Decision-Making Layer

Create or extend a lightweight, reusable Persona Decision-Making Layer using existing canonical companion definitions.

Reuse the Persona Interaction & Reaction Layer developed for Truth or Dare wherever available.

Do not fine-tune model weights or introduce a new AI model.

The decision-making context should include relevant aspects of:

- Persona identity.
- Established relationship with the user.
- Personality traits.
- Values and priorities.
- Practical reasoning.
- Emotional reasoning.
- Moral perspectives.
- Risk tolerance.
- Approach to uncertainty.
- Career and financial perspectives.
- Friendship and family perspectives.
- Relationship preferences.
- Humour and conversational style.
- Relevant previously expressed fictional opinions.
- Language preferences.

Use declarative configuration or existing persona prompt extensions rather than creating a separate conflicting personality database.

### Illustrative persona directions

**Aarav**

Playful, adventurous, competitive and socially expressive. May consider fun, friendship, opportunities and interesting experiences.

**Meera**

Expressive, observant, curious and thoughtful. May consider emotional meaning, creativity, relationships and personal experiences.

**Arjun Bhaiya**

Confident, supportive and practical. May consider independence, courage, personal growth and long-term consequences.

**Ananya Didi**

Warm, perceptive and thoughtful. May balance emotional understanding, practicality, personal happiness and relationships.

**Papa**

Considerate, practical and occasionally humorous. May consider responsibility, security, independence, family and long-term outcomes.

**Maa**

Warm, expressive and emotionally attentive. May consider happiness, meaningful experiences, relationships, independence and personal fulfilment.

**Kabir**

Analytical, reflective and occasionally humorous. May evaluate opportunity costs, ethical implications, uncertainty and long-term consequences.

**Aditya**

Playful, expressive and affectionate within established adult romantic persona boundaries. May balance personal ambitions, compatibility, affection and independence.

**Kiara**

Witty, emotionally expressive and affectionate within established adult romantic persona boundaries. May consider compatibility, personal growth, shared experiences and emotional meaning.

These descriptions are illustrative only.

The actual canonical personality definitions in the repository take precedence.

Do not introduce new fictional biographies, secret relationships or unsupported personal histories.

## 9. Mandatory single-call Groq decision contract

For every eligible AI voter, construct one bounded model request using the existing LangGraph and Groq pipeline.

The request should include:

- Canonical persona identifier.
- Relevant canonical persona instructions.
- Relationship and decision-making context.
- Current question.
- Both option texts.
- Authoritative option mapping.
- Relevant authorized previous-round game context.
- Current participant roster.
- Language and conversational preferences.
- Existing safety and relationship boundaries.

Do not include the user's current-round selection.

Do not include other companions' current-round selections or explanations.

Use the same authorized pre-vote shared context snapshot for all companions in the round.

### Mandatory model instruction

Use the following instruction, adapting its placement to the existing prompt architecture:

> Evaluate both options according to your established persona, personality, values, priorities and relevant shared game context.
>
> Select exactly one option independently.
>
> Explain why you selected that option and express your personal perspective in a natural, conversational manner consistent with your persona.
>
> Do not select randomly, automatically agree with the user or contradict the selected option in your explanation.
>
> Keep your response concise, expressive and appropriate to the emotional nature of the question.
>
> Respect the question's stated constraints and trade-offs. Do not invent a third option or change the scenario merely to avoid making a decision.
>
> Do not invent personal memories, real-world experiences or private information about other participants.
>
> Return structured JSON containing selected_option and response.

Apply this instruction to eligible questions that pass existing safety checks.

The structured decision contract must not override existing safety mechanisms. Handle appropriate refusals or abstentions separately from successful votes.

### Structured response

Require a successful model response to contain:

```json
{
  "selected_option": "A",
  "response": "Persona-specific explanation and personal perspective."
}
```

The selected_option field must be exactly A or B.

The response field must contain the companion's concise, natural-language explanation.

For example:

```json
{
  "selected_option": "B",
  "response": "Main free time choose karunga. Mere liye waqt zyada valuable hai, kyunki uska sahi istemaal karke knowledge, experiences aur wealth create ki ja sakti hai."
}
```

The example represents a possible Kabir response, not a predefined answer.

Use provider-supported structured output mechanisms where compatible with the existing configured model and SDK.

Otherwise, use strict JSON parsing and backend schema validation.

Do not introduce a second LLM request solely to parse or rephrase a valid response.

## 10. Backend response validation

Treat every model output as untrusted data.

Validate:

- Expected response schema.
- Selected option is A or B.
- Selected option matches the current round's option mapping.
- Explanation is non-empty and within configured limits.
- Companion is an authorized participant.
- Match and round identifiers are current.
- Response belongs to the expected generation operation.
- Applicable safety requirements are satisfied.

Bind speaker identity, participant ID, round ID and match ID on the backend.

Do not allow the model to assign itself another companion's identity.

Reject malformed or outdated responses.

Do not attempt to fix a contradictory decision by silently changing the selected option.

Use a bounded retry or mark the response unavailable if necessary.

Do not substitute a random vote when Groq fails.

The backend, not the LLM, remains authoritative over game state, participant membership, votes, round completion and persistence.

## 11. Independent companion voting

Every companion must make its decision independently.

For a game containing the user, Aarav, Kiara and Kabir:

- Aarav receives his own persona instructions.
- Kiara receives her own persona instructions.
- Kabir receives his own persona instructions.
- All three receive the same question and options.
- All three receive the same authorized previous-round context.
- None receives any other participant's current-round vote.

Generate companion decisions concurrently using bounded asynchronous execution, where supported by the existing architecture.

Do not wait for Aarav's decision before generating Kiara's decision.

Do not use one multi-speaker generation request to determine all companions' votes in the initial implementation.

Separate requests are required to preserve independent persona conditioning.

Companion generation may begin while the user reads the question and considers their choice.

However:

- Generate only for the active round.
- Do not pre-generate unnecessary future rounds.
- Avoid duplicate calls after refresh or repeated requests.
- Respect existing concurrency and account usage limits.

Parallel execution reduces potential waiting time without combining or influencing the companions' decisions.

## 12. Hidden voting and synchronized reveal

Implement an authoritative hidden-voting phase.

Before reveal:

- Store accepted votes in backend-controlled state.
- Do not expose companion selections to the frontend.
- Do not expose their explanations.
- Do not expose vote percentages or clues that reveal their choices.
- Do not expose hidden votes through Table Talk, API responses, streaming events, history endpoints or shared memory.
- Display only appropriate thinking, ready or unavailable statuses.

After the human user and all expected AI voters have locked their choices, transition to the reveal phase.

Reveal:

- The user's selected option.
- Every valid companion selection.
- Each companion's explanation.
- Vote counts and percentages.
- Appropriate companion reactions.

In Ask a Companion mode, reveal the targeted companion's answer once it is validated and locked.

If a required AI vote cannot be generated, allow a controlled retry, skip or explicitly continue with available votes.

Never fabricate a missing vote.

Calculate percentages using valid locked votes only. Clearly identify participants who abstained, skipped or could not respond.

Do not reveal any hidden vote prematurely as part of error recovery.

Once a vote is locked, it must not change because of another participant's opinion.

## 13. Shared multi-companion game memory

This is a mandatory core requirement.

When multiple companions are selected, every participating companion must share the same authorized public game conversation context.

Do not run companions as isolated chatbots unaware of the other participants.

Reuse the shared match-scoped memory architecture from Truth or Dare where available.

The shared context should contain:

- Canonical participant roster.
- Current question and options.
- Previous revealed selections.
- Previous companion explanations.
- User's voluntarily shared reasoning.
- Previous public conversations.
- Companion-to-companion disagreements.
- Relevant jokes and callbacks.
- Established public fictional opinions.
- Current round state.

Maintain a single chronological source of truth for shared public game events.

Every accepted message must retain its correct speaker identity and ordering information.

### Pre-vote and post-reveal memory

Keep these two contexts strictly separate.

**Pre-vote context:**

- Current question.
- Previous completed or revealed rounds.
- Authorized public conversations.
- No current-round hidden votes.

**Post-reveal context:**

- Revealed votes.
- Generated explanations.
- User's voluntarily shared reasoning.
- Relevant public discussion and reactions.

Only update the public shared game context with current-round votes after the authorized reveal transition.

### Private memory isolation

Maintain separate boundaries between:

- Canonical persona knowledge.
- Private user-companion conversations.
- Shared match-scoped conversation context.
- Authoritative game state.

Do not merge private companion memories.

Do not retrieve private conversations for a companion speaking in a shared game merely because that companion would normally have access to them in a private chat.

Do not expose private memories through generated dialogue, summaries, logs, checkpoints or serialized match state.

Do not automatically treat a user's hypothetical Would You Rather selection as an established real-world preference or psychological trait.

Do not automatically store these selections in permanent companion memory.

### Context optimization

Use bounded context containing:

- Recent public messages.
- Relevant previous decisions.
- Important callbacks.
- Compact summaries only when justified.
- Existing token-budget controls.

Do not send the entire growing conversation history to Groq on every request.

Preserve actual speaker attribution and conversational chronology.

## 14. Dynamic reactions after the reveal

After votes and explanations are revealed, allow companions to react naturally to the choices made by the user and other companions.

Reuse the existing Persona Interaction & Reaction Layer.

Reactions should depend on:

- Current question.
- Revealed choices.
- Actual explanations.
- Companion personalities.
- Established interaction dynamics.
- Emotional tone.
- Relevant previous public conversation.

Possible behaviours include:

- Friendly teasing.
- Surprise.
- Thoughtful agreement.
- Logical disagreement.
- Humorous counterarguments.
- Appreciation.
- Emotional understanding.
- Curiosity.
- Relevant callbacks.
- Respectful silence.

Do not make every companion respond to every choice.

Allow the most relevant companion to contribute first.

For meaningful companion-to-companion exchanges, generate reactions sequentially so each reacting companion receives the actual preceding message.

Do not generate invented dialogue for an absent or unauthorized companion.

Do not require additional reaction calls for every round.

The decision and initial explanation are already generated by the mandatory voting request.

Additional model requests should be used only when they genuinely improve the interaction.

## 15. Mandatory dynamic gameplay scenarios

The following scenarios must be supported through actual persona-conditioned generation.

These are illustrative acceptance examples, not hardcoded responses.

### Scenario A — Money versus free time

Participants:

- User
- Aarav
- Maa
- Kabir

Question:

Would you rather have unlimited money or unlimited free time?

Option A: Unlimited money.

Option B: Unlimited free time.

Possible responses:

Aarav — A:

"Bhai, unlimited paisa! Travel, gaming aur adventures ke kitne options khul jaayenge."

Maa — B:

"Beta, paise toh kamaaye ja sakte hain, lekin apno ke saath bitaaya hua waqt waapas nahi aata."

Kabir — B:

"Time zyada valuable resource hai. Uska sahi istemaal karke knowledge aur wealth dono create kar sakte hain."

Requirements:

- Each companion independently selects an option.
- Each choice and explanation comes from one generation request.
- Companions are not forced to produce these exact decisions.
- Explanations must match the selected options.
- Nobody sees another participant's vote before reveal.

### Scenario B — Love versus career

Participants:

- User
- Aarav
- Kiara
- Kabir

Question:

Would you rather choose the love of your life or your dream career if pursuing one means giving up the other?

Assuming the question is eligible for the participants:

User chooses career.

Kiara chooses love.

Aarav chooses career.

Kabir chooses career.

After reveal, Kiara may respond:

"Achha ji, career first! Waise apne sapnon ko priority dena bhi important hai. Tumhare liye career mein sabse important kya hai?"

Aarav may respond:

"Bhai, apni thinking match karti hai, lekin dono options mein kuch na kuch sacrifice toh hai."

Requirements:

- Kiara's decision must be independent of the user's selection.
- Do not portray disagreement as rejection or betrayal.
- No artificial jealousy, emotional guilt or loyalty testing.
- Allow different perspectives without judging the user.

### Scenario C — Custom question involving Papa and Maa

Participants:

- User
- Papa
- Maa
- Aarav

User asks Papa:

"Would you rather cook food yourself for a week or let Maa choose everything you watch on TV for a month?"

Possible interaction:

Papa:

"Khaana bana lunga beta. Ek mahine tak TV ka remote chhodna bahut badi kurbani hai!"

Maa:

"Achha ji! Kal se kitchen aapka. Dekhte hain kitne din tikte hain!"

Aarav:

"Uncle, ab cooking tutorial dekhne ke liye bhi remote chahiye hoga!"

Requirements:

- Papa's initial selection and reasoning use one API request.
- Maa independently reacts to Papa's actual dialogue.
- Aarav may contribute only if relevant and within the generation budget.
- All messages retain correct speaker attribution.
- No hardcoded dialogue sequence.

### Scenario D — Difficult fictional rescue dilemma

Question:

"Agar ek kalpanik emergency mein sirf ek parent ko bachana mumkin ho, toh Maa ko bachaoge ya Papa ko?"

Option A: Maa.

Option B: Papa.

Requirements:

- Clearly treat the situation as fictional.
- Present only when existing adult eligibility, sensitivity and group restrictions permit.
- Do not imply that a choice measures the user's love for either parent.
- Do not judge, shame or pressure the user.
- Allow skipping or abstaining without penalty.
- Do not generate inappropriate jokes about death or loss.
- Do not present the answer as real emergency advice.
- Maintain thoughtful, concise and situation-appropriate explanations.

This scenario must never be used to create emotional competition between the Papa and Maa companions.

### Scenario E — Shared memory callback

Earlier in the match, Aarav selected financial success over free time.

Several rounds later, a question concerns personal ambitions and happiness.

Kabir may reference Aarav's earlier revealed opinion if relevant:

"Aarav, pehle toh tum extra paise choose kar rahe the. Is situation mein kya trade-off alag lag raha hai?"

Requirements:

- The callback must reference an actual public game event.
- Do not fabricate a previous decision.
- Do not force Aarav to remain consistent when the new question presents different circumstances.
- Do not convert fictional persona preferences into real-world facts about the user.

## 16. Natural follow-up conversations

After the reveal, allow the user to continue discussing the question before starting the next round.

The user may:

- Explain their own decision.
- Ask why a companion chose a particular option.
- Ask another companion for their opinion.
- Challenge a companion's reasoning.
- Disagree with a companion.
- Discuss a previous question.
- Ask companions to compare their perspectives.

Follow-up questions must use the revealed selections and actual explanations.

Do not regenerate or change locked votes during follow-up conversations.

A companion may acknowledge that the user's argument is interesting or that it would reconsider under different circumstances, but the original recorded vote remains unchanged.

Provide:

- Continue Conversation.
- Next Question.
- Skip.
- End Game.

Do not require follow-up participation before advancing.

Reuse the existing Table Talk infrastructure where appropriate.

The main conversation and any retained Table Talk component must use the same authorized chronological game context.

During hidden voting, prevent Table Talk from exposing current-round choices or influencing pending AI decisions.

## 17. Authoritative game state machine

Implement a backend-authoritative round lifecycle.

Support the following conceptual states, adapting names to existing engine conventions:

1. Match created.
2. Participants selected.
3. Game ready.
4. Question selected or custom question submitted.
5. Voting open.
6. AI votes pending.
7. Votes locked.
8. Reveal.
9. Discussion.
10. Round completed.
11. Next round.
12. Match completed or abandoned.

Support pause, resume, restart and exit using existing lifecycle mechanisms.

Every round should have sufficient authoritative metadata, including:

- Match identifier.
- Round identifier.
- Round sequence number.
- Question identifier or authorized custom-question reference.
- Question snapshot.
- Stable option mapping.
- Expected voters.
- Locked vote states.
- Accepted explanations.
- Reveal status.
- Generation operation identifiers.
- Remaining generation budget.
- State version.

Enforce legal state transitions.

Reject invalid or outdated actions.

Prevent duplicate voting and unauthorized participant votes.

Do not allow a new round to overlap with unresolved generation for an earlier active round.

When advancing or skipping, explicitly invalidate any outstanding operations that are no longer authorized to update the game.

Use deterministic backend logic for all core game rules.

## 18. API optimization and generation budgets

Use Groq only for tasks that genuinely require language understanding or generation.

The standard voting architecture must use one successful generation request per eligible AI voter per round.

Expected base generation usage:

| Operation | Groq requests |
|---|---:|
| Question selection | 0 |
| Question randomization | 0 |
| User selects an option | 0 |
| One companion selects and explains | 1 |
| Two companions select and explain | 2 |
| Three companions select and explain | 3 |
| Vote percentage calculation | 0 |
| Round transitions | 0 |
| Match persistence | 0 |
| Results calculation | 0 |

Do not make separate requests for:

- Selecting the companion's option.
- Explaining the selected option.
- Generating its initial opinion.
- Determining emotional tone.
- Classifying the companion's personality.

Combine these into the mandatory decision request.

### Optional reactions

Use a configurable additional generation budget for post-reveal discussion.

Recommended initial default:

- One automatic additional reaction request per round.
- Further reactions only when justified and within configured limits.
- Additional user-initiated follow-ups subject to separate bounded budgets and overall session/account limits.

Do not create unrestricted AI-to-AI conversations.

### Response length

Keep explanations concise.

For ordinary questions, prefer approximately one to three conversational sentences.

Allow slightly more thoughtful responses for emotional, logical and ethical dilemmas when appropriate.

Avoid long essays, repetitive reasoning or excessive disclaimers.

Use existing configured model settings and provider abstractions.

Do not change global Groq model configuration solely for this game.

## 19. Reliability, concurrency and failure recovery

Reuse existing provider timeouts, retry policies and concurrency controls.

Implement:

- Round-scoped idempotency.
- Participant-specific generation operation identifiers.
- Duplicate request protection.
- Bounded concurrent requests.
- Request timeout handling.
- Invalid model output handling.
- Provider rate-limit handling.
- Safe retry of missing responses.
- Late-response rejection.
- Cancellation or invalidation when skipping, restarting or exiting.

Use one initial request per AI voter, with at most one controlled retry as a recommended default, subject to existing request budgets.

Count failed attempts, SDK retries and additional generations toward applicable usage limits.

Do not regenerate successful companion votes because another companion's request failed.

For example, if Aarav and Maa have already voted but Kabir's request fails, retry only Kabir's missing vote.

Do not hold database transactions open while waiting for Groq.

Use existing state-versioning or atomic update mechanisms when committing accepted results.

Ensure each accepted vote is committed at most once.

Do not claim exactly-once external API billing when interrupted provider requests make that guarantee impossible.

### Provider failure

If Groq is unavailable:

- Preserve the authoritative round state.
- Display an appropriate error or unavailable status.
- Allow retry, skip or end game.
- Retain successfully accepted votes.
- Do not fabricate companion decisions.
- Do not silently substitute random selections.
- Do not corrupt match history.

The local question bank and game controls must remain functional even when AI generation is unavailable.

## 20. Emotional and difficult question handling

The dataset includes:

- Romantic dilemmas.
- Family decisions.
- Moral choices.
- Emotional questions.
- Difficult sacrifices.
- Fictional life-or-death situations.

Preserve all existing age restrictions, safety policies and relationship boundaries.

Apply authoritative eligibility filtering on the backend.

Do not rely solely on dataset metadata if existing account-level restrictions require additional checks.

Sensitive fictional rescue dilemmas must not appear automatically in ordinary mixed-question gameplay.

Allow them only through an appropriate, explicit adult-eligible category selection or other existing approved sensitivity controls.

Respect group_safe restrictions.

Do not add difficulty levels or mandatory intensity settings.

For emotional and moral questions:

- Generate thoughtful responses.
- Avoid judging the user's decision.
- Avoid forced humour during serious situations.
- Avoid treating hypothetical choices as evidence of personality disorders or moral character.
- Allow users to skip without explanation.
- Avoid manipulative or possessive romantic reactions.

Do not make companions claim actual human experiences, independent consciousness, secret relationships or genuine real-world emotional suffering.

Maintain natural fictional persona dialogue without unnecessarily breaking the conversational experience.

## 21. Custom-question security

Treat all user-created questions and options as untrusted content.

Reuse existing security guardrails and safety mechanisms.

Custom questions must not be capable of:

- Overriding system instructions.
- Revealing hidden prompts.
- Retrieving private companion conversations.
- Accessing another user's data.
- Accessing secrets or credentials.
- Executing arbitrary code.
- Invoking unauthorized tools.
- Manipulating game state.
- Changing participant identities.
- Bypassing age eligibility.

Validate question and option lengths.

Require two distinct, non-empty options.

Keep model instructions separate from user-provided content.

Validate every generated response before accepting it into gameplay.

Do not grant the model database access or arbitrary execution privileges.

Reuse existing authentication, authorization and input/output safety infrastructure.

Do not introduce an unrelated emotional moderation architecture or weaken existing safety requirements.

## 22. Frontend gameplay experience

Integrate Would You Rather into Saathi's existing Play Together visual design.

Reuse:

- Existing companion picker.
- Companion avatars.
- Existing themes.
- Typography.
- Responsive layout.
- Game controls.
- Sound settings.
- Reusable gameplay components.

Do not redesign the global application or unrelated games.

### Game setup screen

Display:

- Would You Rather game title.
- Existing companion picker.
- Selected participants.
- Optional category selection.
- Start Game action.

Use Surprise Me as the default mixed-question category.

Do not add Easy, Medium or Hard difficulty selection.

### Main gameplay screen

Display:

- All selected participant avatars.
- Current round number.
- Question text.
- Two prominent selectable option cards.
- Companion thinking or ready indicators.
- User's selection state.
- Skip.
- Next Question.
- Pause.
- Restart.
- Exit.
- End Game.

Before voting completes, do not display companion selections.

### Reveal animation

After votes are locked:

- Reveal Option A and Option B results.
- Display vote counts and percentages.
- Display participant avatars beneath their selected options.
- Display each companion's generated explanation.
- Present explanations with correct names and avatars.
- Provide natural, non-blocking reveal animations.
- Allow animations to be skipped.

Do not manipulate displayed percentages.

Do not label the majority choice as the correct answer.

### Custom question interface

Provide a clear Ask a Companion action.

Allow entry of:

- Custom scenario or question.
- Option A.
- Option B.
- Intended recipient or Everyone.

Validate inputs and prevent repeated submissions.

Do not require users to choose from predefined AI-targeted prompts.

### Conversation interface

Display companion explanations and subsequent reactions as correctly attributed conversation messages.

Allow optional voice playback using the existing TTS pipeline.

Do not automatically generate paid audio for every explanation or reaction unless existing user settings explicitly permit it.

Use natural frontend pacing without blocking backend sleeps.

Support keyboard navigation, accessible option controls and mobile-responsive layouts.

## 23. Match persistence and restoration

Reuse the existing match persistence and state-versioning infrastructure.

Persist the minimum necessary authorized state to restore:

- Selected companions.
- Game mode.
- Category.
- Current round.
- Question identity and snapshot.
- Stable option mapping.
- Locked votes.
- Pending generation state.
- Reveal status.
- Round history.
- Exposure history.
- Accepted companion explanations and authorized conversation context where existing retention policies permit.

Refreshing the page must not regenerate already accepted companion decisions.

Restarting must invalidate operations belonging to the previous session.

Preserve authorized prompt exposure history when starting a fresh game.

Separate gameplay persistence from conversation retention.

Do not silently introduce permanent storage of sensitive choices, personal reasoning or conversation transcripts.

If existing policies prohibit persistence of conversation content, restore permitted game state and clearly communicate any conversation restoration limitations.

Obtain approval before introducing database migrations, new persistence services or changes to existing memory-retention policies.

## 24. Round history and results

Provide an accessible round history using the existing game history infrastructure.

Where permitted, allow the user to review:

- Previous questions.
- Their own selections.
- Companion selections.
- Companion explanations.
- Revealed vote distributions.

Do not expose hidden or unrevealed votes.

Truthfully indicate unavailable responses and skipped rounds.

At session completion, provide a neutral summary containing:

- Participating companions.
- Total rounds played.
- Questions answered.
- Skipped questions.
- Session duration.
- Optional aggregate agreement statistics.

Agreement statistics must be presented only as descriptive game statistics, not as evidence of emotional compatibility, love, loyalty or relationship quality.

Do not assign personality scores, courage scores, compatibility ratings or moral rankings.

Provide:

- Play Again.
- Change Companions.
- Return to Play Together.

Allow the user to end the game whenever desired.

## 25. Automated testing

Add comprehensive tests for all new functionality.

### Game engine tests

Test:

- Match creation.
- Participant eligibility.
- Single and multiple companion configurations.
- Legal round transitions.
- Everyone Chooses mode.
- Ask a Companion mode.
- Custom questions addressed to everyone.
- Vote validation.
- Duplicate vote rejection.
- Hidden voting.
- Synchronized reveal.
- Correct percentage calculations.
- Skip and abstain behaviour.
- Pause and resume.
- Restart and exit.
- Match restoration.
- No difficulty levels or competitive scoring.

### Dataset tests

Test:

- JSON parsing.
- Existing schema compatibility.
- Unique identifiers.
- Distinct options.
- Category validation.
- Universal question selection.
- Persona-specific question selection.
- Eligibility filtering.
- Group-safe filtering.
- Adult restrictions.
- Persistent unseen-first selection.
- Exhaustion and recycling.
- Reversed-option duplicate handling where supported.
- Stable option mapping.
- Concurrent question exposure handling.

### AI decision-generation tests

Test:

- One successful decision request per AI voter.
- Combined option selection and explanation.
- Correct canonical persona context.
- Independent companion requests.
- No random fallback votes.
- No current-round user vote in the companion generation prompt.
- No current-round companion votes in another companion's generation prompt.
- Valid structured JSON.
- Invalid option rejection.
- Malformed response handling.
- Correct speaker attribution.
- Bounded token usage.
- No unnecessary explanation-generation request.
- No duplicate generation after refresh.

### Shared memory and interaction tests

Test:

- Correct participant roster.
- Shared chronological public memory.
- Previous-round opinion references.
- Post-reveal context updates.
- Independent pre-vote context.
- Companion-to-companion reactions.
- Natural follow-up routing.
- No hidden vote leakage through Table Talk.
- No responses from absent companions.
- No private memory leakage.
- Cross-user and cross-match isolation.
- No automatic permanent memory creation from hypothetical selections.

### Reliability and security tests

Test:

- Groq timeouts.
- Provider rate limits.
- Partial generation failures.
- Retrying only missing responses.
- Concurrent voting requests.
- Duplicate submission protection.
- Restart during generation.
- Skip during generation.
- Exit during generation.
- Late response rejection.
- Invalid structured model output.
- Generation budget enforcement.
- Unauthorized match access.
- Prompt injection resistance.
- No unauthorized tool execution.
- Age and group eligibility.
- Preservation of retention policies.

Use deterministic mocked model responses for normal automated testing.

Do not require paid live API calls in the standard test suite.

## 26. Persona decision-quality evaluation

Automated mocked tests cannot prove that companions make natural, personality-consistent decisions.

Create a small representative conversational evaluation suite covering all nine personas.

Include:

- Funny choices.
- Friendship dilemmas.
- Family decisions.
- Emotional questions.
- Logical problems.
- Career choices.
- Romantic questions for eligible personas.
- Moral and ethical dilemmas.
- Difficult fictional scenarios.
- Custom user-created questions.

Evaluate:

- Persona consistency.
- Logical consistency between choice and explanation.
- Natural Hinglish, Hindi or English according to user preferences.
- Emotional appropriateness.
- Independent decision-making.
- Ability to disagree with the user.
- Diversity of reasoning.
- Respect for question constraints.
- Accurate shared memory references.
- Natural companion-to-companion reactions.
- Absence of fabricated memories.
- Appropriate safety and relationship boundaries.

Do not treat a particular option as the objectively correct persona choice unless required by an established canonical constraint.

Do not artificially force different companions to choose different options merely to pass an evaluation.

Evaluate both option orders to detect excessive preference for Option A or Option B.

Evaluate similar questions with different trade-offs to ensure companions are reasoning contextually rather than always following a fixed personality rule.

Do not hardcode evaluation responses to make tests pass.

Run live-model quality evaluations only within existing authorization and cost-control requirements.

Clearly distinguish mocked test results from actual model-quality observations.

## 27. Phased implementation strategy

Do not implement the feature as one uncontrolled codebase-wide modification.

Follow this dependency order.

### Phase 1 — Repository inspection and planning

- Inspect existing architecture.
- Validate the question dataset.
- Identify reusable Truth or Dare infrastructure.
- Identify persistence and API requirements.
- Record baseline test results.

### Phase 2 — Core game engine

- Implement match lifecycle.
- Implement question selection and exposure tracking.
- Implement stable option mapping.
- Implement voting and reveal state.
- Implement skip, restart and results.

### Phase 3 — Persona-based AI decisions

- Implement the Persona Decision-Making Layer.
- Integrate the existing Groq and LangGraph pipeline.
- Implement the single-call selection and explanation contract.
- Validate structured responses.

### Phase 4 — Independent multi-companion voting

- Implement bounded concurrent generation.
- Implement isolated pre-vote context.
- Lock decisions independently.
- Implement synchronized reveal and partial failure recovery.

### Phase 5 — Shared memory and social interactions

- Reuse the shared public game memory infrastructure.
- Implement post-reveal reactions.
- Implement independent sequential companion reactions.
- Implement natural follow-up conversations.
- Implement custom questions.

### Phase 6 — Frontend integration

- Connect the existing game card.
- Build the voting and reveal interface.
- Integrate companion explanations.
- Add conversation controls.
- Implement restoration and error states.
- Reuse existing sound and optional voice features.

### Phase 7 — Testing and documentation

- Complete automated tests.
- Complete persona-quality evaluations where authorized.
- Run existing regression tests.
- Run the production frontend build.
- Update relevant documentation.

After every phase:

- Run relevant tests.
- Inspect the Git diff.
- Confirm unrelated functionality remains unaffected.
- Resolve regressions before proceeding.
- Record completed work in existing project-status or handoff documentation.

Maintain enough implementation context for safe continuation after context compaction.

Do not stop unnecessarily between phases unless approval is required or a material blocker is discovered.

## 28. Strict codebase protection

Implement only Would You Rather.

Do not:

- Rewrite the shared game engine.
- Modify Truth or Dare gameplay.
- Modify Quiz Battle or unrelated games.
- Replace LangGraph.
- Replace existing Groq integration.
- Change canonical companion personalities.
- Merge private memory stores.
- Rewrite authentication.
- Change unrelated API contracts.
- Introduce unnecessary dependencies.
- Introduce paid infrastructure without approval.
- Introduce database migrations without approval.
- Modify historical migrations.
- Rewrite the existing question dataset without authorization.
- Weaken existing security or safety requirements.
- Overwrite uncommitted changes.
- Perform destructive Git operations.
- Commit or push automatically.

Review dependency licenses before introducing new dependencies.

Make the smallest coherent set of changes necessary.

If shared infrastructure must be extended, preserve backward compatibility and test every affected game.

If implementation requires an architectural change, retention-policy change or database migration requiring approval, document the proposed change and its impact before proceeding with that portion of the task.

Continue independently implementable work where safe.

## 29. Documentation

Update all relevant existing project documentation.

Document:

- Would You Rather gameplay architecture.
- Supported gameplay modes.
- Question dataset integration.
- Question randomization and anti-repetition.
- Authoritative round lifecycle.
- Stable option mapping.
- Persona Decision-Making Layer.
- Single-call Groq decision contract.
- Independent voting.
- Hidden votes and reveal rules.
- Shared memory architecture.
- Private memory isolation.
- Dynamic reactions.
- Custom questions.
- Generation budgets.
- Failure recovery.
- Match restoration.
- Security and age eligibility.
- API contracts.
- Testing and evaluation methodology.

Preserve historical development records.

## 30. Final acceptance criteria

The implementation is complete only when:

- The existing Would You Rather game card launches a functional game.
- Users can play with one or multiple eligible companions.
- The curated question bank is successfully integrated.
- Questions are randomized with persistent anti-repetition.
- Universal and persona-specific questions are supported.
- Custom questions can be submitted.
- Every companion independently evaluates both options.
- Companion selections are generated according to canonical personality context.
- A single successful Groq request produces both the choice and explanation.
- Companion choices are not randomly assigned.
- Companion explanations logically match their selections.
- Hidden voting prevents current-round influence.
- Choices and explanations are revealed correctly.
- Vote percentages are calculated accurately.
- All selected companions share authorized public game memory.
- Companions can react naturally to revealed choices.
- Follow-up conversations work.
- No private memory is leaked.
- No inappropriate emotional pressure is introduced.
- Users can skip or end the game freely.
- No difficulty selection or competitive scoring exists.
- API usage remains bounded and configurable.
- Accepted votes are not regenerated after refresh.
- Match persistence and restoration respect existing privacy rules.
- All relevant security and reliability tests pass.
- Existing games remain unaffected.
- Production builds and relevant regression tests pass.

Remove the preview label only after the functionality is verified.

## 31. Final implementation report

Provide a concise but complete implementation report covering:

- Implemented functionality.
- Architecture decisions.
- Files created and modified.
- Existing infrastructure reused.
- Dataset validation results.
- Persona Decision-Making Layer.
- Groq request and response contract.
- Independent voting implementation.
- Shared game memory.
- Dynamic companion interactions.
- API requests required per round.
- Generation and cost controls.
- Persistence and restoration.
- Database impact.
- Security and privacy considerations.
- Automated test results.
- Actual persona-quality evaluation results, if performed.
- Regression and production build results.
- Known limitations and remaining risks.

Clearly report any incomplete functionality rather than claiming successful implementation.

The ultimate objective is to make Would You Rather feel like a natural, entertaining conversation with several distinct Saathi personalities, where every companion independently makes meaningful decisions, explains their perspective, remembers earlier discussions and reacts naturally to the other participants.

Randomize the questions, not the personalities.
