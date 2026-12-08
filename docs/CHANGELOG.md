# Development changelog

This is a selective summary of checked-in Git history. Commit IDs refer to the source baseline and its ancestors. The feature labels below reflect the implementation rather than the original commit subject where the two differ.

## Unreleased

- Established a repository audit, standing development rules, system documentation, and a handoff.
- Verified 67 frontend tests, 143 backend tests, and the frontend production build at source baseline `01d282f`.

## 2026-12-08

- Added account profile onboarding, direct chat entry, and the shared responsive workspace (`2a69644`, `4ead4ad`).
- Added personalized Home and browser-local daily mood check-in, then refined individual chat navigation, previews, unread state, message layout, and voice controls (`f2b7b5c`, `e28edb9`).
- Added Play Together and the scripted Ludo match preview (`ad1bab8`, `b0a8c39`).
- Added Voice Lounge for recording and playing voice notes in the existing companion conversation (`0b659d5`).
- Added labelled Group Chats previews, a local Diary editor, and Mood Insights with sample records (`4558455`, `e260093`, `f6c5a1d`).
- Added live saved-detail management in Memory Lane, Relax Together activity previews, and the Settings dashboard with history and appearance controls (`8d99803`, `b00abbe`, `01d282f`).

## 2026-12-07

- Expanded companion prompts and safety/review behavior, improved provider failure handling, and added backward-compatible database startup handling (`aa845e1`, `bfb6436`, `414791e`).
- Added consent-based saved details, companion portraits, and email OTP accounts (`5b4dffa`, `3c0a766`, `e220e0a`).

## 2026-12-06

- Added the application schema, chat route contracts, and initial model integration (`05233de`, `f506f65`, `75e55fd`).
