# Ramalah product identity + download page (#159)

## Files

- `index.html` — Arabic + English landing/download page for the EXE,
  linking to GitHub Releases (installer + portable ZIP), with the
  unsigned-first-release SmartScreen note stated plainly.
- `logo.svg` — simple orb mark (blue orb on dark rounded square).
  There is no `logo.ico` yet — generate it from this SVG on Windows
  (or any icon tool) before the Inno Setup build; `ramalah.iss` references
  `website/logo.ico` and `ramalah.spec` falls back to no icon when it is absent.

## Hosting (free, same pattern as the EASY pages)

- **Vercel Drop:** drag this folder onto vercel.com/new (free Hobby).
- **GitHub Pages:** push to a repo, enable Pages on the folder.
- No keys, no tracking, no analytics on this page.

## Before publishing

Confirm the repo name is `karimnasser2233/ramalah` (working name — confirm
with Karim), and set the real current version. The updater's
`updater/config.json` owner/repo must match.
