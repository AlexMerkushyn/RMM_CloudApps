#!/usr/bin/env bash
# PreToolUse (Read|Edit|Write|MultiEdit): keeps secrets out of the transcript and existing migrations unchanged.
#  - backend/.env* and backend/data/tls/store/** (private keys) are never read or written through the file tools
#    (a shell `. ./.env` for running the app / tests is not affected);
#  - an Alembic migration that is already in git is never edited — schema changes go in a NEW migration (CLAUDE.md).
input=$(cat)
tool=$(jq -r '.tool_name // empty' <<<"$input")
file=$(jq -r '.tool_input.file_path // empty' <<<"$input")
[ -z "$file" ] && exit 0
case "$file" in
  */backend/.env|*/backend/.env.*|*/backend/data/tls/store/*)
    echo "Blocked: $file holds secrets / private keys. Use the environment (set -a; . ./.env) in a shell command, never the file tools." >&2
    exit 2 ;;
esac
case "$tool" in
  Edit|Write|MultiEdit)
    case "$file" in
      */backend/alembic/versions/*.py)
        if git -C "$(dirname "$file")" ls-files --error-unmatch -- "$file" >/dev/null 2>&1; then
          echo "Blocked: $file is an existing (committed) migration. Add a NEW migration instead of editing an applied one." >&2
          exit 2
        fi ;;
    esac ;;
esac
exit 0
