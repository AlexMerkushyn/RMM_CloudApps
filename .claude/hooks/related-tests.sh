#!/usr/bin/env bash
# PostToolUse (Edit|Write|MultiEdit) on backend/app/routers/<x>.py or services/<x>.py: runs tests/test_<x>.py when it exists
# (one file, 90 s cap). Silent when green; the failure output goes back to Claude. Never runs the whole suite.
input=$(cat)
file=$(jq -r '.tool_input.file_path // empty' <<<"$input")
case "$file" in
  */backend/app/routers/*.py|*/backend/app/services/*.py) ;;
  *) exit 0 ;;
esac
stem=$(basename "$file" .py)
[ "$stem" = "__init__" ] && exit 0
root="${CLAUDE_PROJECT_DIR:-$(git -C "$(dirname "$file")" rev-parse --show-toplevel)}"
test="$root/backend/tests/test_${stem}.py"
[ -f "$test" ] || exit 0
cd "$root/backend" || exit 0
out=$(set -a; . ./.env 2>/dev/null; set +a; timeout 90 ./venv/bin/python -m pytest "tests/test_${stem}.py" -q -x 2>&1 | tail -25)
if grep -qE '[0-9]+ passed' <<<"$out" && ! grep -qE '[0-9]+ (failed|error)' <<<"$out"; then
  exit 0
fi
echo "tests/test_${stem}.py after editing $file:" >&2
echo "$out" >&2
exit 2
