#!/usr/bin/env bash
# PostToolUse (Edit|Write|MultiEdit) on frontend/src: reports the UI tells the owner's audit found (Hallmark, 2026-10-30) in the file
# just changed — emoji used as an icon in JSX / strings, `transition: all`, a plain <button> styled by sx (index.css paints it blue).
# Feedback only for the changed file; the Mail2Priority log keeps its emoji (it colours the log by them).
input=$(cat)
file=$(jq -r '.tool_input.file_path // empty' <<<"$input")
case "$file" in
  */frontend/src/*.tsx|*/frontend/src/*.ts|*/frontend/src/*.css) ;;
  *) exit 0 ;;
esac
case "$file" in */Mail2Priority/*|*/help/*) exit 0 ;; esac
[ -f "$file" ] || exit 0
out=""
if grep -nE 'transition:[[:space:]]*all' "$file" >/dev/null 2>&1; then
  out+="$(grep -nE 'transition:[[:space:]]*all' "$file" | head -3 | sed 's/^/  transition: all — list the properties: /')"$'\n'
fi
case "$file" in
  *.tsx|*.ts)
    emo=$(grep -nP '[\x{1F300}-\x{1FAFF}\x{2705}\x{274C}\x{274E}\x{26A0}\x{2B50}\x{2728}\x{2757}\x{2764}\x{26D4}]' "$file" 2>/dev/null | head -3)
    [ -n "$emo" ] && out+="  emoji in text / icons — use an MUI icon:"$'\n'"$(sed 's/^/    /' <<<"$emo")"$'\n' ;;
esac
[ -z "$out" ] && exit 0
{ echo "UI style notes for $file (owner's audit 2026-10-30):"; printf '%s' "$out"; } >&2
exit 2
