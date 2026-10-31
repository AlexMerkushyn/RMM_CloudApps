---
name: new-module
description: Checklist for adding a module / integration to serviceSupport (switch in the modules hub, status, permissions, route, nav, tests, docs, help). Use when the owner asks for a new module.
disable-model-invocation: true
---

# New module checklist (docs/MODULES_HUB.md, CLAUDE.md «Modules hub»)

**Backend**
1. Model(s) + migration (`/new-migration`), router `backend/app/routers/<module>.py`, registered in `main.py`; router-level `require_module_access` or per-route `check_permission` — `tests/test_rbac_inventory.py` fails on an unguarded route.
2. Permission key(s) in the catalog `app/core/permissions.py` (label in Hebrew, `module` so a switched-off module really stops, `_LEGACY_SOURCES` if it replaces an old key); never invent a key anywhere else.
3. Hub: `ModuleSettings` field + `TOGGLE_KEYS` (`routers/system.py`), `services/module_status.COMPUTE` / `MODULE_KEYS` (status from our DB / Redis only — no external call).
4. Background work only in Celery (beat schedule only in `app/celery_app.py`, tasks bound to `celery_app`, async code through `app.tasks.async_runner.run_async`, tasks check `module_enabled`). Outside systems: read-only unless the owner decided otherwise; secrets Fernet-encrypted and never returned; mail only through the system SMTP (`system_mail.USAGE`).
5. Audit entries for writes (`log_audit_event`), no secret values in audit / logs.

**Frontend**
6. `types/<module>.ts`, API methods in `api/client.ts` (never bare axios), page in `pages/`, route in `App.tsx` (RequireAuth + module flag), nav in `components/Header.tsx` (or the user menu when the owner says so), `SettingsContext` flag, card + wizard / settings tabs in `components/Modules/catalog.tsx` (never a settings tab inside the module page; the page header gets only `ModuleSettingsLink`).
7. Page root `<Box sx={{ p: { xs: 1.5, md: 3 } }}>` full width; UI strings in Hebrew; MUI icons, no emoji; `sx` written LTR-style (the RTL plugin flips it).

**Tests and docs (same turn)**
8. `tests/test_<module>.py` (fakes for outside systems), `tests/test_modules_hub.py` KEYS, an e2e `frontend/e2e/<module>.e2e.cjs` (never presses send / write buttons).
9. `docs/<MODULE>.md`, `docs/PROJECT_STATE.md` (section + routes table), `CHANGELOG.md` `[Unreleased]`, a rule bullet in `CLAUDE.md`, `docs/MODULES_HUB.md`, and «מרכז הידע» articles (`/help-article`) incl. `admin/modules.md` and the permissions reference.
10. Run `docs-sync-checker` and `rbac-reviewer` before committing.
