# New Year website management

Admin → НГ-заявки → Управление розыгрышем. All controls are restricted to full admins in private chats.

- /nycount 32: 1–99 prizes; /nyend 01.01.2027 00:00: Magnitogorsk time. Both are locked after the current deadline/draw.
- /nyname 2 Мишка с подписью (or /nyname 2 gifts Название, categories gifts/stars/drinks).
- Send a Telegram photo with caption /nyphoto 2; /nyresetphoto 2 restores default art.
- Excel export, manual exclusion with confirmation, reroll history, synthetic test draw and reroll (no writes).
- Milestone notifications for 100/500/1000 active entries use GIVEAWAY_NOTIFY_CHAT_ID or the only configured admin.
- Public status delivers the current catalog and deadline. Site polls every ten seconds.
- New registration requires a single-use browser-bound challenge, minimum age, honeypot and limits per browser/username/global. No IP stored. Browser cookies can be reset and usernames are not proof of identity; manual verification of subscription still required.
- Existing applications remain intact. Deleted usernames cannot register again. Prizes and entrants cannot be edited after close; real rerolls remain available.
- Telegram preview uses a public JPEG at /giveaway-preview.jpg; third-party caches may delay updates.
- No changes to VPN, payment or post-removal routes.

- Test on website: open Тест итогов in the bot, enable/disable demo results or reroll demo place 1. Synthetic data is stored separately and clearly labelled; expires in 30 minutes or at the real deadline. Real registrations and draw are untouched. Public status returns test_preview separately from real winners. Demo controls are available before the real draw.
