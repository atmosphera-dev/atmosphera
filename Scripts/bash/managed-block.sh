# Shared handling of the marked block setup scripts own inside a user's config.

# Refuse a file in which a block starts but never ends: everything after the
# begin marker is then the user's text as far as anyone can tell. Read-only.
managed_block_check() {
  local file="$1" begin="$2" end="$3" line
  [ -f "$file" ] || return 0
  line=$(MARK_BEGIN="$begin" MARK_END="$end" awk '
    index($0, ENVIRON["MARK_BEGIN"]) { if (open) exit; open = NR; next }
    index($0, ENVIRON["MARK_END"]) { open = 0 }
    END { if (open) print open }' "$file") || return 1
  [ -n "$line" ] || return 0
  {
    echo "${file}:${line}: this Atmosphera block has no end marker; nothing was changed."
    echo "Remove the leftover block, or add this line after it, then run setup again:"
    echo "  ${end}"
  } >&2
  return 1
}

# Remove every complete block. The user's other lines are left as they are.
managed_block_strip() {
  local file="$1" begin="$2" end="$3"
  [ -f "$file" ] || return 0
  managed_block_check "$file" "$begin" "$end" || return 1
  if grep -qF -- "$begin" "$file"; then
    sed -i "\|${begin}|,\|${end}|d" "$file"
    echo "Refreshed source line in: ${file}"
  fi
}
