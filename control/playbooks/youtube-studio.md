# Playbook — YouTube Studio (studio.youtube.com)

Learned control notes for working in YouTube Studio with Ramalah's control loop.
Karim can read and edit this file; the planner loads it before starting
work on studio.youtube.com.

## What works
- Use Karim's real Chrome profile (CDP) — Studio is signed into the
  right channel there. Check the channel switcher FIRST: the wrong
  channel is the most common mistake.
- Uploads: the file picker is a system dialog — Ramalah hands it to Karim
  (UAC/system-prompt handoff), never automates around it.
- After upload, wait for processing to finish before touching title,
  description or visibility — the fields are disabled until then.

## What fails
- Clicking "Publish" while the video is still processing: the button is
  disabled and the click does nothing — the loop must verify, not assume.
- The daily upload limit: when Studio refuses an upload, STOP and report
  it. It is a per-day quota that resets — retrying the same upload five
  times in a row does not help.

## Safety (never break)
- NEVER publish a video, change visibility to Public, or delete a video
  without Karim's explicit yes for that exact video.
- Videos over 15 minutes need Intermediate verification on the channel;
  if Studio shows the video blocked, escalate — do not work around it.
- AI disclosure on upload: mark AI-generated content honestly.

## Timing (learned)
- Studio load: ~3–6s. Upload processing: minutes — poll, never busy-wait
  with fixed sleeps; use the learned timing table.
