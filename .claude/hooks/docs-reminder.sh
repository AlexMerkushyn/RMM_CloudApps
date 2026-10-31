#!/usr/bin/env bash
# Stop: the owner's rule — every change is documented in the same turn. If code changed (uncommitted) and CHANGELOG.md did not,
# remind once (never loops: stop_hook_active).
input=$(cat)
[ "$(jq -r '.stop_hook_active // false' <<<"$input")" = "true" ] && exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" 2>/dev/null || exit 0
changed=$(git status --porcelain 2>/dev/null | grep -v 'rrr.md.txt' | awk '{print $2}')
[ -z "$changed" ] && exit 0
code=$(grep -E '^(backend/app|backend/alembic|frontend/src)/' <<<"$changed" | grep -vE '^frontend/src/help/' | head -1)
[ -z "$code" ] && exit 0
if ! grep -qx 'CHANGELOG.md' <<<"$changed"; then
  echo "Code changed ($code …) but CHANGELOG.md has no entry under [Unreleased]. Document it (CHANGELOG, docs/PROJECT_STATE.md, the module doc, the «מרכז הידע» article, CLAUDE.md rule) or tell the owner why not." >&2
  exit 2
fi
exit 0
