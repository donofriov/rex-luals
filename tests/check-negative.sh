#!/usr/bin/env bash
# Fails unless lua-language-server reports exactly the `-- expect: CODE` diagnostics in tests/negative/init.lua.
set -euo pipefail

dir="$(cd "$(dirname "$0")/negative" && pwd)"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT

lua-language-server --check "$dir" --checklevel=Hint --check_format=json \
  --check_out_path="$out/check.json" --logpath "$out" >/dev/null 2>&1 || true
[ -s "$out/check.json" ] || { echo "lua-language-server wrote no results"; exit 1; }

jq -r 'to_entries[].value[] | "\(.range.start.line + 1) \(.code)"' "$out/check.json" | sort -u >"$out/got"
grep -n -E -- '-- expect: [a-z-]+$' "$dir/init.lua" | sed -E 's/^([0-9]+):.*-- expect: ([a-z-]+).*/\1 \2/' | sort -u >"$out/want"

if ! diff -u --label expected --label reported "$out/want" "$out/got"; then
  echo "diagnostics differ from the -- expect: markers"
  exit 1
fi
echo "negative checks passed"
