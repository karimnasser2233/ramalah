# Ramalah — one visual language (orb + dashboard) — Batch G, v3 #45

One product, two screens: the **orb** (the face Karim talks to) and the
**dashboard** (the control panel). Both follow this file. If a change
breaks a rule here, the change is wrong, not the rule.

## Colours

| Token | Value | Use |
|---|---|---|
| `--zaky-cyan` | `#00d4ff` | Primary glow, links, active states, orb core |
| `--zaky-cyan-soft` | `#9beaff` | Orb highlight, hover glow |
| `--zaky-deep` | `#034a63` | Orb shadow, deep panels |
| `--zaky-orange` | `#ff9a3c` | Accent, warnings-that-are-not-errors, gold buttons, VR panels |
| `--zaky-bg` | `#050b12` | Page background (orb + dashboard + VR + PWA) |
| `--zaky-panel` | `#0a2531` | Cards, panels, inputs |
| `--zaky-border` | `#1b4a5e` | Borders, dividers |
| `--zaky-text` | `#eaf8ff` | Primary text |
| `--zaky-muted` | `#7fb6c9` | Secondary text, hints |
| `--zaky-danger` | `#ff8a7a` | Errors, destructive actions |
| `--zaky-ok` | `#4ade80` | Healthy / running (use sparingly — the dot, not a wall of green) |

Dark only. There is no light theme — Ramalah lives in a dark room. Text
on panels must keep ≥ 4.5:1 contrast (`--zaky-text` on `--zaky-panel`
passes; `--zaky-muted` on `--zaky-panel` is for hints only, never for
the one line Karim must read).

## Status dots (dashboard + VR status panel + PWA)

One meaning everywhere — never invent a new colour for a state:

- **green** `#4ade80` — running, verified live by a probe (v3c #139)
- **amber** `#ff9a3c` — degraded, stale heartbeat (> 2 min), quota ≥ 80%
- **red** `#ff8a7a` — down, quota exhausted, failed probe
- **grey** `#5b7280` — unknown / not probed / on-demand with no heartbeat

Nothing is shown green unless a probe said so. "On-demand" is grey
with the words "not running right now", never green.

## Typography

- UI font: `system-ui, sans-serif` everywhere (no webfont downloads —
  the orb works offline).
- Arabic + English on the same line: Arabic first, then English after
  `·` (e.g. `الحالة · Status`). Numbers and codes are always Latin
  digits.
- Headings: 22–26 px, 700. Body: 14–16 px. The one line that matters
  (status detail, error, price) is never smaller than 14 px and never
  `--zaky-muted`.

## Motion

- Orb idle: slow pulse (3 s), cyan glow only. Speaking: glow brightens
  with the voice amplitude. No spinning, no bouncing — calm.
- Buttons: one hover state (border brightens to cyan), no scale tricks.
- VR: 72 fps budget wins over decoration — panels redraw only when
  their data changes.

## Voice

- The orb greets Karim by name only when face recognition matched him
  (`useFaceRecognition`); an unknown face gets a neutral greeting and
  the dashboard locks voice commands (v3 #12).
- Every gesture shows its action on screen for 2 s ("Volume up —
  رفع الصوت") so Karim always knows what just happened (v3 #13).

## Honesty in the UI

- A feature that is not working says why in one line
  ("Laptop unreachable — same Wi-Fi?"), never a spinner forever.
- A scaffold (VR live phone screen, new gestures) is labelled
  "coming / scaffold" in the UI, never presented as working.
- Quota cards show the number AND the lane light (green/amber/red);
  at 100% the card says which provider is capped and where traffic
  went (v3 #42).
