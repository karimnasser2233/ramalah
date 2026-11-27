# Playbook — Google Sheets (sheets.google.com)

Learned control notes for working on Google Sheets with Ramalah's control loop.
Karim can read and edit this file; the planner loads it before starting
work on sheets.google.com.

## What works
- Use Karim's real Chrome profile (CDP) — the sheet opens signed in.
- In a sheet, use Ctrl+Home before selecting a range — the view may be
  scrolled somewhere unexpected.
- Fill cell-by-cell: click the cell, confirm it is focused, type, verify
  the value landed, then move on. Never paste a whole block blindly.
- Prices are numbers, not text — verify the cell shows the number, not
  a left-aligned string.

## What fails
- Typing while the sheet is still loading: the first characters are lost.
  Wait for the grid to render (state diff shows the grid), then type.
- Pressing Enter too fast after a value: the edit is not committed.
  One beat after typing, then Enter.

## Safety (never break)
- Never delete a row, tab or sheet without Karim's explicit yes.
- The Easy Solution sheet format is fixed (16 columns) — never add or
  reorder columns.
- Bed = bedrooms only, bath = bathrooms only; nanny/driver/master rooms
  go in the "Rooms note" line, never in the bed/bath cells.

## Timing (learned)
- Sheet open: ~3–5s. Cell edit commit: ~0.5s.
