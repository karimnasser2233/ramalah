# Ramalah — Facebook Pages channel: setup README (DRAFT-ONLY)

> **Honest caveat first:** this channel drafts replies; it does not
> post anything on its own. Posting needs a Meta app that passed
> **App Review** + **Business Verification** — a paperwork project,
> not a code problem. Until that passes, it works on Pages owned by
> the app's own team, which covers Karim's own Pages (EZ, EZ
> Clothing, Easy Fashion) from day one.

## What it does

- Watches the Pages' posts for new comments, drafts a reply to each
  from `channels/facebook_knowledge.md` (Egyptian dialect; prices
  are NEVER posted publicly — price questions are routed to
  Messenger), and queues the drafts in `channels/facebook_queue.json`.
- Drafts Messenger replies the same way (v3 #24).
- Scans comments for buying intent ("بكام؟", "عايز أطلب",
  "المقاسات", "التوصيل") as a leads radar for the Morning Brief
  (v3 #26).
- Queues cross-post drafts for Karim's approval (v3 #27) — local
  queue, approval gate, no auto-publish.
- Karim approves each draft on Telegram (or the dashboard); only
  then does `send_approved_reply()` / `publish_approved_post()` run.
  An unapproved draft can never be sent — the send functions refuse.

## Permissions needed (Meta app)

| Permission | What for |
|---|---|
| `pages_read_engagement` | read posts/comments |
| `pages_read_user_content` | read other people's comments |
| `pages_manage_engagement` | reply / hide / delete comments |
| `pages_manage_metadata` | webhooks |
| `pages_messaging` | Messenger replies |
| `pages_manage_posts` | publishing scheduled posts |

Each needs **App Review** (written use case + screencast of the
feature working end-to-end) and **Business Verification** for
Advanced Access. Budget days of paperwork, not money.

## Facebook's own rules (binding, not worked around)

- A Page cannot message a customer first.
- Free-form Messenger replies live inside 24 hours of the
  customer's last message.
- One private reply per comment, within 7 days of the comment.
- ~750 private replies/hour per Page.

## Setup (Karim, once)

1. developers.facebook.com → create an app → add products
   "Facebook Login" + "Messenger" + "WhatsApp" (WhatsApp is the
   separate `channels/whatsapp.py` channel).
2. Add the Pages (EZ, EZ Clothing, Easy Fashion) to the app; get a
   Page access token per Page (long-lived). Paste it as
   `FACEBOOK_PAGE_ACCESS_TOKEN` in the dashboard Keys section, and
   the Page ID as `FACEBOOK_PAGE_ID`.
3. Run the draft scan: `python channels/facebook_pages.py
   --draft-comments` — drafts land in `facebook_queue.json`.
4. Approve on Telegram; only approved drafts can be sent.
5. App Review + Business Verification: submit the use case +
   screencast when ready to let the app act on Pages beyond Karim's
   own team. Until then, everything above already works on his Pages.

## Files

- `channels/facebook_pages.py` — the channel (draft-only).
- `channels/facebook_knowledge.md` — prices, sizes by weight,
  shipping, COD rules (Egyptian dialect). Edit this to change what
  Ramalah says; the code never invents a price.
- `channels/facebook_queue.json` — local draft queue (created on
  first use; drafts only, no credentials).
