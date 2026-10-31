---
name: release
description: Prepare and publish a serviceSupport release to main (version bump, Hebrew release notes, help articles, changelog, tests, merge, tag). Use only when the owner says «залей в main» / asks for a release.
disable-model-invocation: true
---

# Release of serviceSupport to `main`

Only when the owner asks («залей в main»). Merging / pushing to `main` triggers the production deploy. Reply to the owner in Russian; UI texts in Hebrew. Work from a clean `beta` (commit or report anything unrelated, e.g. `rrr.md.txt` is not ours).

## 1. Understand what ships
1. `git log main..beta --oneline` and the `## [Unreleased]` part of `CHANGELOG.md`.
2. Decide the version (minor for features, patch for fixes) from the last tag (`git tag --sort=-v:refname | head -3`).
3. List the new Alembic migrations (`git diff main..beta --stat -- backend/alembic/versions`) — they go into the CHANGELOG section and the report.

## 2. «מרכז הידע» FIRST (owner rule 2026-10-30)
Go through every `[Unreleased]` entry: a new feature → a new article, a changed screen / setting / permission → edit the article (exact UI labels in «», `routes` / `permissions` / `modules` in the header; permission names are the catalog labels from `backend/app/core/permissions.py`). `cd frontend && node scripts/help-check.mjs` must report 0 errors. Name the touched articles in the final report.

## 3. Version files (all of them)
- `backend/app/version.py`
- `frontend/package.json` and the first 2 occurrences in `frontend/package-lock.json`
- `frontend/src/version.ts`
- `README.md` line 1
- `docs/PROJECT_STATE.md`: line 3, «Последний выпуск», the tags list
- `CHANGELOG.md`: turn `[Unreleased]` into `## [<version>] — <date>` with the migrations and after-deploy steps (a new empty `[Unreleased]` above it). If `scripts/tls/` changed: say «on the server run install_tls_helper.sh».

## 4. Release notes in Hebrew (required)
Write `backend/app/release_notes/<version>.json` in polished Hebrew (the `release-notes-writer` subagent drafts it from the CHANGELOG; read and correct its result) — title, summary, highlights, features / improvements / fixes / security, non-technical notes for admins. Copy the structure of the previous file in that folder. `tests/test_release_mail.py` fails without it. Keep the dev server's auto-send of the release mail off.

## 4b. Review before verifying
Run the `docs-sync-checker` subagent on `git diff main..beta`, `rbac-reviewer` when routers / permissions changed, `migration-reviewer` for new migrations and `external-writes-auditor` for integration changes; fix what they find.

## 5. Verify
- `cd backend && source venv/bin/activate && set -a && . ./.env && set +a && python -m pytest tests -q` (about 2.5 minutes — run it in the background; the known failure `tests/test_admin.py::test_company_slug_parent_and_delete` is excluded while dev has `open_ticket` off). Do not run e2e at the same time.
- `cd frontend && npx tsc -b && npm run build`.
- The e2e of the areas that changed (`env -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY node e2e/<name>.e2e.cjs`; never one that sends mail or writes to Acronis / C-Data / ScreenConnect / M365).

## 6. Merge and tag
1. Commit the release changes on `beta` and push `beta`.
2. `git checkout main && git merge --no-ff beta -m "Release <version>"`, `git tag v<version>`, `git push origin main --tags`, back to `beta`.
3. Deploy order on this host: backend first (migrations + restart of `servicedesk-api`, `-worker`, `-beat`; ask for the sudo password if the session does not have it, never write it down), then `npm run build`.

## 7. Report (Russian)
Version, migrations, touched help articles, test results, what the owner must do after the deploy (permissions, settings, the release mail).
