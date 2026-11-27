# Playbook — Facebook (facebook.com)

Learned control notes for working on Facebook with Ramalah's control loop.
Karim can read and edit this file; the planner loads it before starting
work on facebook.com.

## What works
- Use Karim's real Chrome profile (CDP) — Facebook is already signed in
  there. Never open a fresh browser for Facebook.
- The composer opens only after the page finishes loading; wait for the
  "What's on your mind?" field to be visible (pre-flight check), then click.
- After clicking Post, the dialog animates for ~1s — wait, then verify the
  post appears in the feed before marking the step done.

## What fails
- Clicking Post twice (double-submit) — the second click lands on the
  already-posted dialog. Verify first, never re-click blindly.
- Typing into the composer before it is focused: the text lands nowhere.
  Click the field, confirm focus, then type field-by-field.

## Safety (never break)
- NOTHING is posted, commented or messaged without Karim's explicit yes
  for that exact text (confirm-before-destructive gate).
- Never like/follow a Page or join a group on Karim's behalf unless he
  asked for that exact one.
- The EZ wholesale offer is NEVER posted in WhatsApp groups (Karim forbade it).

## Timing (learned)
- Feed load: ~2–4s. Composer open: ~1s. Post publish: ~2–3s.
