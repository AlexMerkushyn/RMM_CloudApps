---
name: verify-ui
description: Check a UI or API change in a real browser without touching the running portal — temporary uvicorn on :8010 and vite on :3010, then the matching e2e script. Use after frontend / backend changes you want to see working.
---

# Verify a change in a browser (serviceSupport)

The running services on :8000 / nginx may run old code. Verify against a second server from the same code instead (CLAUDE.md «Commands»).

1. Backend on :8010 (never `pkill -f` — it killed the assistant's own shell once; find the pid with `ss -ltnp | grep :8010` and `kill <pid>`):
   `cd backend && set -a && . ./.env && set +a && setsid nohup venv/bin/uvicorn app.main:app --port 8010 > /tmp/uv8010.log 2>&1 &`
2. Frontend on :3010: `cd frontend && API_TARGET=http://127.0.0.1:8010 setsid nohup npx vite --port 3010 > /tmp/vite3010.log 2>&1 &`
3. A Creator token: `cd backend && PYTHONPATH=. venv/bin/python <scratchpad>/mk_token.py` (select the first active user of the superuser group through `services/user_groups.in_superuser_group()`, then `security.create_user_token(user)`; keep the token in the session scratchpad, not in the repo).
4. Run the e2e that matches the change, one at a time and never together with the backend test suite:
   `cd frontend && E2E_BASE=http://127.0.0.1:3010 E2E_TOKEN=$(cat <token file>) env -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY node e2e/<name>.e2e.cjs`
   (`ls frontend/e2e`; Chrome is `/usr/bin/google-chrome`, override with `E2E_CHROME`).
5. Stop both servers when done. Never press a send / write / purchase button in e2e; Priority must be MOCK; Acronis, ScreenConnect, C-Data and M365 are read-only.
6. Report which checks ran, the PASS / FAIL lines and anything you could not verify.
