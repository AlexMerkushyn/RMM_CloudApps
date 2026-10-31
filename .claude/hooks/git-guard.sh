#!/usr/bin/env bash
# PreToolUse (Bash): `main` is production (a push deploys) and history rewrites are irreversible (CLAUDE.md).
#  - deny: force push, reset --hard, clean -fd, branch -D main
#  - ask : anything that moves main (push to main / --tags, checkout|switch main, merge on main) — only for the owner's «залей в main»
input=$(cat)
cmd=$(jq -r '.tool_input.command // empty' <<<"$input")
[ -z "$cmd" ] && exit 0
# drop heredoc bodies (text that is only written, never run) before looking for git commands
cmd=$(awk 'BEGIN{t=""} { if (t!="") { if ($0==t) t=""; next } if (match($0, /<<-?[ ]*[\x27"]?[A-Za-z_][A-Za-z_0-9]*[\x27"]?/)) { m=substr($0,RSTART,RLENGTH); gsub(/<<-?[ ]*[\x27"]?|[\x27"]?$/,"",m); t=m } print }' <<<"$cmd")
# only look at what is typed as a git command, not at heredoc bodies / quoted text
if grep -qE '(^|[;&|[:space:]])git[[:space:]]+(push[^;&|]*(--force|-f([[:space:]]|$)|--force-with-lease)|reset[[:space:]]+--hard|clean[[:space:]]+-[a-z]*f|branch[[:space:]]+-D[[:space:]]+main)' <<<"$cmd"; then
  echo "Blocked: force push / reset --hard / clean -f / deleting main are irreversible. Ask the owner." >&2
  exit 2
fi
if grep -qE '(^|[;&|[:space:]])git[[:space:]]+(push[^;&|]*([[:space:]]main([[:space:]]|$)|--tags|--all|--mirror)|(checkout|switch)[[:space:]]+main([[:space:]]|$)|merge[^;&|]*[[:space:]]beta)' <<<"$cmd"; then
  jq -n '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"ask",permissionDecisionReason:"This moves main (production deploy). Only on the owner'"'"'s «залей в main»."}}'
  exit 0
fi
exit 0
