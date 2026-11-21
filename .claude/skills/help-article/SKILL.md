---
name: help-article
description: Write or update a «מרכז הידע» (help portal) article in Hebrew with the right header and exact UI labels, then run help-check. Use when a screen, setting, permission or behaviour changes.
---

# «מרכז הידע» article (frontend/src/help/README.md)

Files: `frontend/src/help/articles/<category>/<slug>.md` (categories: start, employees, portfolio, admin, users, knowledge, domains, firewall, acronis, microsoft, cdata, screenconnect, bots, faq; the old `tickets` category went with «פתיחת קריאה», 2026-11-20).

1. Find the existing article first (`grep -rl "<UI label>" frontend/src/help/articles`) — update instead of duplicating.
2. Header (YAML): `title`, `summary` (what the reader gets, one sentence), `order`, `tags` (Hebrew + English + permission keys), `routes` (portal paths the article explains), `permissions` (keys), `modules` (module keys), optional `link`. Missing or wrong fields fail `help-check`.
3. Body in Hebrew, short sections: what it is → who can (permissions with the catalog labels from `backend/app/core/permissions.py`, not paraphrases) → steps → rules / limits → «ראו גם» with links `/help/<category>/<slug>#anchor`.
4. Every UI label in «» must exist in the code — `grep` the Hebrew string in `frontend/src` before writing it. Mention what the portal does NOT do for outside systems (read-only rules).
5. `> [!NOTE]` / `> [!WARNING]` blocks for caveats; tables for permissions.
6. Run `cd frontend && node scripts/help-check.mjs` (0 errors; the `help-check.sh` hook also runs it after each edit), then `npm run build` if the owner needs to see it.
7. A new article is linked from its category overview or a related article, and mentioned in the CHANGELOG entry.
