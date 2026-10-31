---
name: new-migration
description: Create an Alembic migration for serviceSupport on the current head, check the chain and apply it on dev. Use for every schema change (never edit an applied migration).
disable-model-invocation: true
---

# New Alembic migration

Rules (CLAUDE.md): every schema change is a migration; an applied / committed migration is never edited (the `guard.sh` hook blocks it); data repairs go in a migration with a printed count and never send anything to an outside system.

1. Head: `cd backend && set -a && . ./.env && set +a && venv/bin/alembic heads` — it must show ONE head. That is `down_revision`.
2. Name the revision: 12 random lowercase letters+digits in the project's style (e.g. `y3a5c7e9g1i3`), file `backend/alembic/versions/<rev>_<short_name>.py`, docstring explaining why (owner's request / bug and date), `Revises:` line, `upgrade()` and a `downgrade()` that really reverses it (or says why it cannot, like a data repair).
3. Model first: change `backend/app/models/*.py` (the model is the as-built truth: nullable / defaults / indexes / unique constraints), then write the migration to match. A unique constraint on existing data: dedupe in the migration first and print what was dropped.
4. Apply on dev and check: `venv/bin/alembic upgrade head`, `venv/bin/alembic current` (= new head), then `venv/bin/alembic downgrade -1 && venv/bin/alembic upgrade head` when the downgrade is reversible.
5. Run the suites that touch the table (`tests/test_<module>.py`, `tests/test_rbac_inventory.py` for routers) — not together with an e2e.
6. Document in the same turn: `docs/PROJECT_STATE.md` (migrations head and the section), `CHANGELOG.md` `[Unreleased]` (migration id, data effects, after-deploy steps), the module doc.
7. Deploy order on this host: migration + restart of the three systemd units first, then the frontend build.
