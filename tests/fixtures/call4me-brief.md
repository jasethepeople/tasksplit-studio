# TASK — Build Call4Me (the full app)

Read `SPEC.md` (attached in this package) in full first. It is the owner's spec: market proof, product definition, architecture, guardrails, build order. Where this TASK and the SPEC disagree, the SPEC wins and you flag it in REPORT.md. A separate one-company live-call prototype is being run elsewhere — its results will seed the shortcut book later; you build the complete application around a **simulated phone tree** so every behavior is provable without real calls.

## The product

Call4Me is a web app — no app stores, no AWS, nothing that a platform can switch off. A user picks a company, taps "Get me a human," and the system does the dialing, menu-fighting, AI-agent arguing, and hold vigil. The user's browser rings only when a named human is on the line (WebRTC bridge), or when the system hits a step only the user can do. This is the owner's livelihood product: the ONE app he sells. Everything must be built like it.

## What to build (all of it, staging tree only)

1. **Call orchestration core**
   - Telephony abstraction over Telnyx (config-driven; the carrier is a replaceable pipe — no Telnyx-specific logic leaks into the fighter).
   - The fighter: DTMF menu navigation, speech interaction (local Whisper STT + local Piper TTS behind interfaces, with a deterministic scripted mode for tests), hold-music vs human-voice vs agent-voice detection, escalation playbooks per company from the shortcut book.
   - Disclosure, always, first sentence to any human or agent: it is an automated assistant calling for a customer, with a callback number. No mode exists that disables disclosure.
   - Authentication wall = hard stop + early bridge of the user. The system never asks for, hears, repeats, or stores PINs, passwords, account numbers, or payment details — enforce this in code (a redaction/filter layer on all transcripts and logs), not just in prompts.
   - Caps: per-call vigil cap (2h default, configurable), per-account concurrency limit, honest end-of-call report (what happened, durations, where it stopped). No human reached = the report says so plainly.
2. **Simulated phone-tree harness (your proof environment)**
   - A local PBX test target (Asterisk/FreeSWITCH in a container or an equivalent in-process simulator) that plays several scripted trees: a DTMF tree, a voice-AI-agent tree that resists then yields to the correct escalation, an auth-wall tree, an infinite-hold tree, a tree that hangs up. The fighter must be testable end-to-end against these with zero real calls.
3. **Shortcut book (directory)**
   - Data model per SPEC: company → verified business numbers, menu path, escalation phrases that worked, last-verified date, measured outcomes (human reached? time-to-human?). Claim vs measured, dated, publicly stale-flagged — the Front Door pattern. Seed with clearly-labeled UNVERIFIED starter entries for 25 major support lines (numbers from official company pages only); nothing displays as verified until a measured call verifies it.
   - Every completed call (simulated in your build; live later) writes a measurement back into the book.
4. **Web front + minimal accounts**
   - Mobile-first (390px), the user's flow in SPEC: pick company → department/reason → "Get me a human" → live status (dialing / in tree / on hold / human found) → WebRTC bridge in the browser.
   - Accounts in the Front Door minimal model: username + PIN + recovery code. No email, no real name required, no location history.
   - No trackers, no analytics, no third-party calls from the front end. No recording, ever; transcripts exist only for the live call and are deleted at call end (prove the deletion with a test).
5. **Paywall — BOTH price shapes (owner's ruling, Dec 12, 2026)**
   - **$5 per successful human connect** — no human, no charge (authorize at start, capture only on confirmed human connect; void on failure).
   - **Monthly subscription (~$8.99 anchor)** with a fair-use minute pool, metered on the record.
   - Stripe in TEST MODE only for your build, described everywhere as a software service fee — the words "phone service" and "telemarketing" appear nowhere in product copy, metadata, or code comments. Bitcoin checkout beside the card button (manual-bridge pattern; test/no real funds in your build).
   - Plain pricing page: what it costs, what "successful" means, no trials-with-traps, no hidden anything.
6. **Public truth table**
   - A public page generated from the book's MEASURED lane only: per company, time-to-human, attempts, last measured date. In your build it renders from simulated measurements and is labeled as staging data — the mechanism is what's being proven.

## Hard lines

- Staging only: no live deployment, no DNS, no live Stripe keys, no real outbound calls to real companies. The simulated harness is your only call target.
- User-directed, businesses-only calling is a product invariant, enforced in the directory/number validation — no bulk dialing, no calling private individuals, no marketing anything.
- Caller ID is always an owned number; no spoofing code paths exist.
- Secrets: none in the repo, none in reports. Telnyx credentials are config placeholders in your build.

## Proof required in REPORT.md

- Full test output: fighter vs each simulated tree (DTMF win, AI-agent escalation win, auth-wall stop+bridge, infinite-hold cap+honest report, hangup handling), redaction-layer test (a planted PIN in a simulated transcript never reaches logs/storage), transcript-deletion test, paywall tests (no-capture on failure, capture on success, subscription metering), truth-table renders from measured lane only.
- 390px screenshots: home/directory, in-call status, pricing page, truth table, end-of-call report.
- Architecture note: how the carrier pipe swaps (Telnyx → anything) in config only.
- Guesses, SPEC/TASK disagreements, and cuts — at the TOP of the report.
