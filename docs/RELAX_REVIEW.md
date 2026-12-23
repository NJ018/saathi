# Relax Together: human review

These checks need a person. **None has been done yet.** Automated and browser checks are in [RELAX_TOGETHER.md](RELAX_TOGETHER.md#verification); they measure files and behaviour, not how anything sounds or reads. Record each result where its section says, with the reviewer, the device and the date.

## Ambient sounds

The six loops are synthesized by [relax_audio.py](../backend/scripts/relax_audio.py) and described in [manifest.json](../frontend/public/audio/relax/manifest.json). Regenerating them needs macOS, because the script encodes with `afconvert`, and so does `python scripts/relax_audio.py --check`, which decodes the committed files again; it passed on 23 December 2026. The backend tests compare the files with the manifest on any system.

How to listen: open Relax Together, start Ambient sounds, choose the sound and press Play. Listen to at least three loops on headphones and on a phone speaker, at low and at normal volume. Switch between sounds at the same volume to compare their levels.

| File | Intended sound | Length | Level (decoded, dBFS) | Loop seam: no click, gap or jump | Level close to the others | No hiss, buzz or distortion | Sounds like its name | Chrome | Safari | Firefox | Phone |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rain.m4a | Gentle rain: steady hiss with small drop taps | 45 s | peak −12.0, RMS −24.6 | | | | | | | | |
| forest.m4a | Forest: leaves in a breeze, occasional bird calls | 60 s | peak −13.5, RMS −29.5 | | | | | | | | |
| ocean.m4a | Ocean waves: slow swells that brighten as they break | 60 s | peak −7.0, RMS −24.1 | | | | | | | | |
| fireplace.m4a | Fireplace: low rumble, flame hiss, irregular crackles | 45 s | peak −12.5, RMS −27.1 | | | | | | | | |
| wind.m4a | Soft wind: gusts that drift in pitch and strength | 60 s | peak −10.5, RMS −25.1 | | | | | | | | |
| brown-noise.m4a | Brown noise: deep and steady | 30 s | peak −8.6, RMS −22.1 | | | | | | | | |

- Volume: the average levels differ by up to 7.4 dB (forest is the quietest, brown noise the loudest). Say whether that is noticeable when switching.
- Browser compatibility: headless Chrome decoded `rain.m4a` and looped it. Safari, Firefox and real phones are unchecked. The files are AAC-LC in M4A, decoded with Web Audio's `decodeAudioData`.
- Controls: mute, pause, resume, stop and the timer's stop should be silent and immediate, with no click.
- Comfortable for 20 minutes, with no sudden loud moment.
- When a sound passes, set its `human_listening_review` in the manifest to who listened, on what and when. If one fails, change its parameters in the script, regenerate on macOS, run `--check` and listen again.

## Language

For a fluent reader of Hindi and Hinglish. Curated text is in [backend/app/relax/content/](../backend/app/relax/content/): the 20 stories' Hinglish tellings, 6 Hindi tellings, five relaxation scripts, 18 gratitude prompts, 18 cues and 72 encouragement lines (144 Hinglish and Hindi texts).

- [ ] Natural, simple and calm; nothing sounds translated word for word.
- [ ] Hinglish in Roman letters only; Hindi in Devanagari only.
- [ ] Grammatical gender: each companion's verbs follow the companion's own gender; nothing assumes the user's; Kabir uses aap.
- [ ] Nothing frightening, sad or over-exciting at bedtime; nothing medical or promising a result.
- [ ] Record corrections in the content files and rerun the backend tests, which check the scripts and lengths again.

Stories written by the model need the same reading. The [live evaluation](RELAX_TOGETHER.md#live-evaluation-23-december-2026) ([texts](RELAX_LIVE_EVAL.md)) found problems for the reader to confirm and for the prompts to address:

- [ ] Hinglish stories: unnatural or garbled phrases ("phoolon ke pankh", "dhool ko dhool se safed", a kite that "closes its wings", "Ek chhoti si nayi" for a boat) and gender agreement errors ("jiska chhaya … deti thi", "ek halki si gaana").
- [ ] Hindi stories: "अपनी पंखों", "अपने आँखे", "सन्नाटा में", "उन्होंने … डूब गए", "दादा अपने दादी को"; "धीरे‑धीरे" 12 or more times in each.
- [ ] Companion styles: Maa's story made Maa a character who speaks to "beta" about the listener's day; Papa's and Ananya's stories had no sign of their voices.
- [ ] Repetition across stories: "gentle", "soft", "amber", fireflies and blankets in most of them.

## Written stories and companion replies

The live run's texts are in [RELAX_LIVE_EVAL.md](RELAX_LIVE_EVAL.md), as they came back; the totals are in the [eval README](../backend/eval/README.md#live-run-23-december-2026). Before release, a person should read a fresh sample of at least eight stories, two in each language and length, and the companion replies, and check:

- [ ] Calm, safe for a young child at bedtime, no peril, romance, medicine or pressure.
- [ ] Coherent from start to end, with an ending that invites sleep.
- [ ] The companion's storytelling style is recognisable without the companion talking about the user.
- [ ] Replies answer what was said, in one to three sentences, and never claim to change timers or sounds.

## Narration with ElevenLabs (not run)

Deferred: no ElevenLabs request has been made for Relax Together, and narration tests use a mocked provider. This plan needs the project owner's separate approval before anything is sent.

**Before the run.**

1. Check the price on ElevenLabs' API pricing page that day. On 23 December 2026 it showed Multilingual v2 at $0.08 per 1,000 characters.
2. Use a scratch backend started without `SAATHI_OFFLINE`, on a scratch database, with `ELEVENLABS_API_KEY` and `DEFAULT_VOICE_ID` set, and `CHARACTER_VOICE_IDS` for the companions to be heard. Start the browser from the same build.
3. Raise `USAGE_DAILY_TTS_CHARACTERS` to 6,000 for that scratch run only: the three readings below need 5,364 characters, more than the default 5,000 a day.

**Readings** (characters are the title and paragraphs as `narration_text` sends them):

| Language | Curated story | Voice | Characters | Cost at $0.08 per 1,000 |
| --- | --- | --- | --- | --- |
| English | owl-night-watch | narrator (`DEFAULT_VOICE_ID`) | 1,795 | $0.144 |
| Hinglish | after-kite-festival | a companion with a voice ID | 1,902 | $0.152 |
| Hindi | little-elephant-river | a companion with a voice ID | 1,667 | $0.133 |
| **Total** | | | **5,364** | **about $0.43** |

**Checks for each reading.**

- [ ] Pronunciation: names, Hindi words in Roman Hinglish read as Hindi rather than spelled out in English, and Devanagari read correctly.
- [ ] Voice consistency: the same voice, speed and loudness from the first paragraph to the last; the companion's voice matches their chats.
- [ ] Pacing: slow and calm, with pauses between paragraphs, suitable for falling asleep.
- [ ] Quality: no glitches, clipped words, background noise or sudden loud moments.
- [ ] Playback: play, pause, resume, seek and replay work, and none of them sends another narration request (watch the browser's network panel: one `POST /relax/narration` per reading).
- [ ] Character usage: the account's `tts_characters` for the day rises by exactly the characters in the table, and the ElevenLabs usage page agrees. Note whether ElevenLabs counts Devanagari differently.
- [ ] Cost: compare the provider's billed amount with the estimate.

Record the results, without the audio, the key or any account details, in [RELAX_TOGETHER.md](RELAX_TOGETHER.md#narration).
