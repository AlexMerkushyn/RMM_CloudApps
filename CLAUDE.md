# serviceSupport (RMM CloudApps)

MSP service portal: FastAPI + async SQLAlchemy + PostgreSQL + Celery/Redis backend, React 19 + MUI 7 RTL (Hebrew) frontend. (The RMM agent/module was removed; the "RMM CloudApps" name is historical.)

**Read `docs/PROJECT_STATE.md` first** — it is the as-built description (modules, API, RBAC model, known bugs and security issues by priority).

**Every change must be documented for future agents:** in the same turn, update `docs/PROJECT_STATE.md` (fix sections that no longer match the code, move fixed items out of the problem list) and add an entry under `## [Unreleased]` in `CHANGELOG.md`.

## Commands
- Backend: `cd backend && source venv/bin/activate`; `alembic upgrade head`; API docs at `/api/docs`; tests `venv/bin/python -m pytest tests -q` (dev deps: `requirements-dev.txt`).
- Frontend tests: `npm test` (vitest); editor e2e `node e2e/editor.e2e.cjs` against a dev server (see header of that file).
- Frontend: `cd frontend && npm install --legacy-peer-deps`; `npm run dev` (port 3000, proxies to :8000); `npm run build` (nginx serves `frontend/dist`); `npx tsc -p tsconfig.app.json --noEmit`; `npm run lint`.
- This host runs systemd units `servicedesk-api`, `servicedesk-worker`, `servicedesk-beat` from this directory; the owner authorized the agent to restart them (and do other needed sudo actions) itself — ask for the sudo password if it is not in the session; never write it to files. For verification, run a second uvicorn on :8010 from the same code (`set -a; . ./.env; set +a` first).

## Rules
- Work on `beta`; merging/pushing to `main` triggers production deploy — only when the user asks.
- RBAC (docs/PROJECT_STATE.md §4): every endpoint needs `check_permission` / `check_any_permission` / `require_superuser` / router-level `require_module_access` (app/dependencies.py) — there is no middleware; `tests/test_rbac_inventory.py` fails on an unguarded route. Permission keys exist only in the catalog `app/core/permissions.py`; the frontend reads effective levels from `/auth/me` via `checkPermission` and never re-implements the rules. Keep the anti-escalation rules in `routers/users.py` / `routers/rbac.py`: users change only their own password, only Creator (`group.is_superuser`) resets others'. Run `tests/test_rbac_api.py` after touching auth.
- Frontend calls go through `api` / `apiClient` from `src/api/client.ts` (carries the token); never bare `axios` or `window.open` for API URLs.
- Celery: beat schedule only in `app/celery_app.py`; call async code from tasks via `app.tasks.async_runner.run_async`.
- The RMM module was removed on purpose (2026-09-26) — do not reintroduce it.
- Article HTML: store via `app/utils/kb_html.prepare_article_html`, render via `SmartArticleRenderer`, edit only with `RichTextEditor` (TipTap; it calls `prepareHtmlForEditor`). Content CSS: `src/styles/article.css`; editor chrome: `RichTextEditor/editor.css`. A new TipTap node needs: its attributes allowed in `kb_html.py`, styles in `article.css`, a check in `e2e/editor.e2e.cjs`.
- KB import: `app/utils/kb_import.py` (dispatcher, Office/text), `kb_pdf.py` (PDF layout, broken/scanned page modes), `kb_ocr.py` (Tesseract); every behaviour change needs a case in `tests/test_kb_import.py`. Customer documents used as fixtures go to git-ignored `backend/tests/fixtures/private/`.
- Diagrams (docs/PROJECT_STATE.md §5.12): self-hosted draw.io (`scripts/install_drawio.sh` → `vendor/drawio`, overrides in `scripts/drawio/PostConfig.js`) in a sandboxed iframe **without allow-same-origin** — never add it. Shapes live only in `app/utils/diagram_shapes.py`; content saves must send `base_version`; check with `node e2e/diagram.e2e.cjs` and `tests/test_diagrams.py`.
- Domain monitoring (docs/PROJECT_STATE.md §5.7): all network checks live in `app/services/domain_intel/` and must stay async with timeouts (never blocking calls in the API loop; blocking libs via `asyncio.to_thread`). Full scans run only in Celery (`domain_tasks.queue_scan`), tasks are bound to `celery_app`, not `shared_task`. Integrations are optional — a scan must work with none configured; secrets are Fernet-encrypted and never returned. New finding/check → Hebrew text in `findings.py` + a case in `tests/test_domains.py`; UI check `node e2e/domains.e2e.cjs`.
- Feedback (docs/PROJECT_STATE.md §5.13): the red-panda button is in `App.tsx` for every signed-in page; elements that must not appear in its screenshot carry `data-feedback-ignore`. Reports are Creator-only except submitting; uploads stay images-only (Pillow check) and are served only via the API.
- Two-factor (Duo, docs/PROJECT_STATE.md §4): never issue a session token outside `routers/auth.py:issue_session`; a user with `mfa_enabled` gets one only after Duo (or, Creator only and only while Duo is down, the e-mail code). Keep "only Creator turns 2FA off", fail-closed without Redis, and run `tests/test_mfa.py` + `tests/test_rbac_inventory.py` after touching login.
- Portal SSL (docs/PROJECT_STATE.md §5.14): nginx of the portal is written only by the root helper `scripts/tls/servicedesk-nginx` (installed by `scripts/install_tls_helper.sh`; the app calls it via `sudo -n`). Never widen the sudoers rule or let the helper accept paths/free text from the app; a change to its template or `app_locations` must keep `tests/test_tls.py::test_helper_render` passing and must be re-installed on each server (`sudo bash scripts/install_tls_helper.sh`). Private keys never leave `backend/data/tls/store`.
- Deploy order on this host: backend first (migrations + restart services), then `npm run build` — nginx serves `dist` immediately, so a new frontend against the old API can break (happened with KB import).
- Schema changes go through Alembic migrations.
- UI strings in Hebrew.
