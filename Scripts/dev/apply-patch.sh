#!/usr/bin/env -S bash
set -euo pipefail

# Interactively review and apply an upstream patch
#
# Usage: apply-patch.sh [-y] [-r] [-d] <patch-file>
#
# Options:
#   -y    Skip confirmation prompt (auto-yes, auto-stash)
#   -r    Auto-yes to --reject fallback when git am fails
#   -d    Delete patch file after it was committed
#
# Steps:
#   1. Shows patch summary
#   2. Asks to apply (unless -y)
#   3. Stashes any uncommitted changes (unless declined)
#   4. Applies with git am (preserves author + message)
#   5. If am fails, offers --reject (auto-yes if -r)
#   6. Puts the stashed changes back; the stash entry stays as a copy
#   7. Asks to delete the patch file (unless -d)
#
# Exits 0 only when the patch was committed and your changes are back, or when you
# skipped it. Otherwise the patch file is kept, and so is the stash entry.

AUTO_APPLY=false
AUTO_REJECT=false
AUTO_DELETE=false
SCRATCH=""  # Private directory of this run, below the worktree's Git directory.
STASH=""    # Commit of this run's stash entry, until the changes are back.

usage() { echo "Usage: $0 [-y] [-r] [-d] <patch-file>" >&2; exit 1; }
fail() { echo "❌ $*" >&2; exit 1; }

# No answer, for example without a terminal, is the default answer.
ask() {
  local prompt="$1" default="$2" REPLY=""
  read -r -p "$prompt" || echo ""
  [[ "${REPLY:-$default}" =~ ^[Yy]$ ]]
}

# Prints the Git operation the worktree is in the middle of, if any.
pending_operation() {
  local name path
  for name in rebase-apply rebase-merge MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD; do
    path="$(git rev-parse --git-path "$name")" || return 1
    if [ -e "$path" ]; then
      printf '%s\n' "$name"
      return
    fi
  done
}

# Stops before anything is touched. Another operation's state is never cleaned up here.
require_no_operation() {
  local name
  name="$(pending_operation)" || fail "Could not read the repository's state."
  [ -z "$name" ] || fail "Another Git operation is in progress ($name). Finish or abort it first; nothing was changed."
}

# Whether tracked files differ from HEAD. A Git error is not an answer.
has_changes() {
  local status=0
  git diff --quiet HEAD -- || status=$?
  if [ "$status" -eq 0 ]; then git diff --cached --quiet HEAD -- || status=$?; fi
  [ "$status" -le 1 ] || fail "Could not compare the worktree with HEAD. Nothing was changed."
  [ "$status" -eq 1 ]
}

# Sets STASH only once the entry is known to be this run's own.
stash_changes() {
  local marker entry
  marker="apply-patch: ${SCRATCH##*.}"
  echo "📦 Stashing uncommitted changes..."
  git stash push --quiet -m "$marker" || fail "Could not stash your changes. The patch was not applied."
  entry="$(git rev-parse --verify --quiet refs/stash)" || fail "Git made no stash entry. The patch was not applied."
  [[ "$(git show -s --format=%s "$entry")" == *"$marker" ]] \
    || fail "The newest stash entry isn't this run's. Look for '$marker' in 'git stash list'. The patch was not applied."
  STASH="$entry"
  if has_changes; then fail "Some changes could not be stashed. The patch was not applied."; fi
}

explain_stash() {
  echo "   Your changes are safe in stash entry $STASH." >&2
  echo "   Bring them back with: git stash apply --index $STASH" >&2
}

# Puts the stashed changes back once. They go by commit, so an entry somebody else
# added meanwhile isn't taken instead, and the entry stays in the stash list.
restore_changes() {
  [ -n "$STASH" ] || return 0
  local entry="$STASH" name
  name="$(pending_operation)" || name="unknown"
  if [ -n "$name" ]; then
    echo "⚠️  A Git operation is unfinished ($name), so your changes were not put back." >&2
    echo "   Settle it first; for this patch that is: git am --abort" >&2
    explain_stash
    STASH=""
    return 1
  fi
  if ! git stash apply --quiet --index "$entry"; then
    echo "⚠️  Your changes conflict with the patch and could not be put back completely." >&2
    explain_stash
    STASH=""
    return 1
  fi
  STASH=""
  echo "📦 Restored your uncommitted changes. A copy stays in the stash: $entry"
}

# Last step of every exit, also a failed or interrupted one.
finish() {
  local status=$?
  trap - EXIT
  restore_changes || status=1
  if [ -n "$SCRATCH" ]; then
    if [ "$status" -ne 0 ] && ! cmp -s -- "$SCRATCH/patch" "$PATCH_FILE"; then
      echo "   The patch file has changed since the start. The one that was used: $SCRATCH/patch" >&2
    else
      rm -rf -- "$SCRATCH"
    fi
  fi
  exit "$status"
}

# Commits the whole mailbox, or undoes all of it and returns 1.
commit_patch() {
  local start status=0
  start="$(git rev-parse --verify HEAD)" || fail "Could not read HEAD. The patch was not applied."
  git am "$SCRATCH/patch" 2>&1 || status=$?
  if [ "$status" -eq 0 ]; then
    [ "$(git rev-parse --verify HEAD)" != "$start" ] || fail "git am reported success without a commit."
    return 0
  fi
  if [ -e "$(git rev-parse --git-path rebase-apply)" ]; then
    git am --abort || fail "git am failed and could not be aborted. See 'git status'; the patch file is kept."
  fi
  [ "$(git rev-parse --verify HEAD)" = "$start" ] && [ -z "$(pending_operation)" ] \
    || fail "git am failed and HEAD is not back at $start. The patch file is kept."
  return 1
}

show_problem_files() {
  local problems
  problems="$(git apply --check "$SCRATCH/patch" 2>&1 | grep '^error:' | head -3 | sed 's/^error: /  • /' || true)"
  if [ -n "$problems" ]; then
    printf 'Problem files:\n%s\n\n' "$problems"
  fi
}

# Every untracked .rej file with its change time, so that one an earlier patch left
# isn't blamed on this run, and one that is written again is.
list_rejects() {
  git ls-files -z --others -- '*.rej' | xargs -0 -r stat --printf='%z %i %n\0' -- | LC_ALL=C sort -z
}

# Applies what fits, without a commit. Returns the status of git apply.
apply_with_rejects() {
  local status=0 file
  local -a rejects=()
  list_rejects > "$SCRATCH/rejects-before" || fail "Could not list the .rej files. Nothing was applied."
  git apply --reject "$SCRATCH/patch" || status=$?
  list_rejects > "$SCRATCH/rejects-after" || fail "Could not list the .rej files. The patch may be partly applied."
  mapfile -d '' -t rejects < <(LC_ALL=C comm -z -13 "$SCRATCH/rejects-before" "$SCRATCH/rejects-after")
  if [ "${#rejects[@]}" -gt 0 ]; then
    echo ""
    echo "Rejected hunks (resolve manually):"
    # Each record is "date time zone inode name".
    for file in "${rejects[@]}"; do echo "  • ${file#* * * * }"; done
  fi
  return "$status"
}

show_patch() {
  echo ""
  echo "╔══════════════════════════════════════╗"
  echo "║        Upstream Patch Review         ║"
  echo "╚══════════════════════════════════════╝"
  echo ""

  echo "Subject: $(head -1 "$SCRATCH/patch" | sed 's/^From //' || true)"
  grep -m1 "^Date:" "$SCRATCH/patch" || true
  grep -m1 "^From:" "$SCRATCH/patch" || true
  echo ""

  echo "Files changed:"
  git apply --stat "$SCRATCH/patch" 2>/dev/null || echo "  (could not parse)"
  echo ""

  echo "Full diff:"
  cat "$SCRATCH/patch"
  echo ""
}

# Only the file that was applied is deleted, not one that took its place since.
delete_patch() {
  $AUTO_DELETE || ask "Delete patch file? [y/N] " n || return 0
  cmp -s -- "$SCRATCH/patch" "$PATCH_FILE" \
    || { echo "⚠️  The patch file has changed since it was applied; it is kept." >&2; return 0; }
  rm -- "$PATCH_FILE"
  echo "✅ Patch file deleted."
}

main() {
  local opt git_dir
  while getopts ":dry" opt; do
    case $opt in
      d) AUTO_DELETE=true ;;
      r) AUTO_REJECT=true ;;
      y) AUTO_APPLY=true ;;
      *) usage ;;
    esac
  done
  shift $((OPTIND-1))
  [ $# -eq 1 ] && [ -n "$1" ] || usage
  [ -f "$1" ] || fail "Patch file not found: $1"
  PATCH_FILE="$(realpath -s -- "$1")"

  # git apply ignores files outside the current directory, so work from the top.
  cd "$(git rev-parse --show-toplevel)"
  git_dir="$(git rev-parse --absolute-git-dir)"
  require_no_operation

  trap finish EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM HUP
  # Stashing can change or remove a tracked patch file, so apply a copy.
  SCRATCH="$(mktemp -d "$git_dir/apply-patch.XXXXXXXX")"
  cp -- "$PATCH_FILE" "$SCRATCH/patch"

  show_patch
  if ! $AUTO_APPLY && ! ask "Apply this patch? [y/N] " n; then
    echo "Skipped."
    exit 0
  fi

  if has_changes; then
    if ! $AUTO_APPLY; then
      echo ""
      ask "Uncommitted changes detected. Stash them? [Y/n] " y \
        || fail "Aborting — cannot apply with uncommitted changes."
    fi
    stash_changes
  fi

  echo ""
  echo "Applying..."
  if commit_patch; then
    restore_changes || fail "The patch was committed, but your changes are not back. The patch file is kept."
    echo ""
    echo "✅ Patch applied successfully."
    delete_patch
    exit 0
  fi

  echo ""
  echo "⚠️  git am failed; its message is above. Nothing was committed."
  echo ""
  show_problem_files
  $AUTO_REJECT || ask "Apply with --reject? [y/N] " n || fail "Patch not applied. The patch file is kept."

  echo ""
  echo "Applying with --reject..."
  if apply_with_rejects; then
    echo ""
    echo "⚠️  Patch applied to your files, but not committed."
  else
    echo ""
    echo "⚠️  Patch not applied completely. What did not apply is listed above; 'git status' shows what did."
  fi
  echo "   The patch file is kept. To finish: resolve any .rej files, 'git add' the patched files and commit."
  exit 1
}

main "$@"
