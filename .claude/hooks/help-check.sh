#!/usr/bin/env bash
# PostToolUse (Edit|Write|MultiEdit): after a «מרכז הידע» article is changed, run the help checker (broken links / anchors,
# header fields — CLAUDE.md). Errors go back to Claude (exit 2); a clean run is silent.
input=$(cat)
file=$(jq -r '.tool_input.file_path // empty' <<<"$input")
case "$file" in
  */frontend/src/help/articles/*.md|*/frontend/src/help/*.ts) ;;
  *) exit 0 ;;
esac
root="${CLAUDE_PROJECT_DIR:-$(git -C "$(dirname "$file")" rev-parse --show-toplevel)}"
out=$(cd "$root/frontend" && node scripts/help-check.mjs 2>&1)
if grep -qE '(^|[^0-9])0 errors' <<<"$out"; then
  exit 0
fi
echo "help-check found problems after editing $file:" >&2
echo "$out" | tail -25 >&2
exit 2
