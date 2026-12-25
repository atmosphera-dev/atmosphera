#!/usr/bin/env -S bash
set -euo pipefail

# Export upstream commits as patch files and sync the local upstream branch.
#
# Usage: get-patches-from-commits.sh [<commit>|<range>...]
#
# Default (no args): exports the commits on upstream/main that the upstream
#   branch doesn't have, then offers to fast-forward the upstream branch.
# With explicit commits: exports only those commits (by hash or range).
#
# Each run writes one new directory below patches/. Its export.txt is written last,
# so a directory without one is an export that failed. Nothing is ever pushed.

LOCAL_REF=refs/heads/upstream
REMOTE_REF=refs/remotes/upstream/main
COMMITS=()     # Full IDs, in export order.
EXPORT_DIR=""

fail() { echo "❌ $*" >&2; exit 1; }

# Prints the full ID of a commit. The name must not be read as an option.
commit_id() { git rev-parse --verify --quiet --end-of-options "$1^{commit}"; }

# Whether $1 is $2 or an ancestor of it. A Git error is not an answer.
is_ancestor() {
  local status=0
  git merge-base --is-ancestor "$1" "$2" || status=$?
  [ "$status" -le 1 ] || fail "Could not compare $1 with $2."
  return "$status"
}

# Adds the commits of a range, oldest first. Merges have no patch of their own.
add_range() {
  local listed
  listed="$(git rev-list --reverse --no-merges --end-of-options "$1" --)" || fail "Not a commit range: $1. Nothing was exported."
  if [ -n "$listed" ]; then
    mapfile -t -O "${#COMMITS[@]}" COMMITS <<< "$listed"
  fi
}

# Settles every argument before the first file is written.
select_commits() {
  local argument commit parents before
  for argument in "$@"; do
    if [[ "$argument" == *".."* ]]; then
      before="${#COMMITS[@]}"
      add_range "$argument"
      [ "${#COMMITS[@]}" -gt "$before" ] || fail "The range $argument has no commits to export. Nothing was exported."
      continue
    fi
    commit="$(commit_id "$argument")" || fail "Not a commit: $argument. Nothing was exported."
    parents="$(git show -s --format=%P "$commit")" || fail "Could not read $commit. Nothing was exported."
    # git format-patch would export the commit before a merge in its place.
    [[ "$parents" != *" "* ]] || fail "$argument is a merge and has no patch. Name its commits or a range. Nothing was exported."
    COMMITS+=("$commit")
  done
}

# export_commit NUMBER COMMIT: writes one patch and prints its path.
export_commit() {
  local file
  file="$(git -c log.showRoot=true format-patch -1 --always --no-cover-letter --suffix=.patch \
    --start-number="$1" -o "$EXPORT_DIR" "$2")" || return 1
  # One existing file, and of this commit.
  [ -s "$file" ] && [ "$(head -n 1 -- "$file" | cut -d ' ' -f 2)" = "$2" ] || return 1
  printf '%s\n' "$file"
}

# Exports COMMITS into a new directory and lists the files.
export_commits() {
  local root patches number=0 commit file files listing=""
  root="$(git rev-parse --show-toplevel)"
  patches="$root/patches"
  mkdir -p -- "$patches"
  EXPORT_DIR="$(mktemp -d -- "$patches/$(date +%Y-%m-%d_%H%M%S).XXXXXX")"
  for commit in "${COMMITS[@]}"; do
    number=$((number + 1))
    file="$(export_commit "$number" "$commit")" \
      || fail "Could not export $commit. $((number - 1)) of ${#COMMITS[@]} patches are in $EXPORT_DIR; the export is incomplete."
    printf -v listing '%s%s  %s\n' "$listing" "$commit" "${file##*/}"
  done
  files="$(find "$EXPORT_DIR" -type f -name '*.patch' -printf x)"
  [ "${#files}" -eq "${#COMMITS[@]}" ] || fail "Expected ${#COMMITS[@]} patches in $EXPORT_DIR, found ${#files}; the export is incomplete."
  printf '%s' "$listing" > "$EXPORT_DIR/export.txt"
  echo ""
  echo "Patches created, oldest first:"
  printf '%s' "$listing" | sed 's/^/  /'
  echo ""
  echo "Patches in: $EXPORT_DIR"
  echo "Apply with: ./Scripts/dev/apply-patch.sh <patch-file>"
}

show_in_sync() {
  echo "✅ upstream branch is already in sync with upstream/main."
  echo ""
  echo "Last 10 commits on upstream/main:"
  git log --date=format-local:"%Y-%m-%d %H:%M:%S" --format="%h %ad %s" -10 "$REMOTE_REF" --
  echo ""
  echo "To cherry-pick specific commits:"
  echo "  ./Scripts/dev/get-patches-from-commits.sh <commit1> <commit2>"
}

# fast_forward OLD NEW: moves the local upstream branch, only from OLD and only to
# the commits that were exported.
fast_forward() {
  local old="$1" new="$2" worktrees
  [ "$(commit_id "$REMOTE_REF")" = "$new" ] || fail "upstream/main has moved since the export. Run this again; the upstream branch is unchanged."
  is_ancestor "$old" "$new" || fail "upstream/main no longer contains the upstream branch, which is unchanged."
  worktrees="$(git worktree list --porcelain)" || fail "Could not list the worktrees. The upstream branch is unchanged."
  # Moving a checked-out branch would make its worktree look like it reverts the new commits.
  if grep -Fxq "branch $LOCAL_REF" <<< "$worktrees"; then
    fail "The upstream branch is checked out in a worktree. Update it there with: git merge --ff-only upstream/main"
  fi
  git update-ref -m "get-patches-from-commits: fast-forward" "$LOCAL_REF" "$new" "$old" \
    || fail "The upstream branch has changed since the export and was left alone."
  [ "$(commit_id "$LOCAL_REF")" = "$new" ] || fail "The upstream branch is not at $new after the update."
  echo "✅ Local upstream branch updated to $new."
  echo "To publish it: git push origin upstream"
}

export_new_commits() {
  local old new REPLY=""
  old="$(commit_id "$LOCAL_REF")" || fail "There is no local upstream branch. Create it with: git branch upstream <last ported commit>"
  new="$(commit_id "$REMOTE_REF")" || fail "There is no upstream/main. Add the upstream remote and fetch it first."
  if [ "$old" = "$new" ]; then
    show_in_sync
    return
  fi
  add_range "$old..$new"
  if [ "${#COMMITS[@]}" -gt 0 ]; then
    echo "New commits on upstream/main not yet on upstream branch:"
    git log --no-walk=unsorted --oneline "${COMMITS[@]}" --
    export_commits
  else
    echo "upstream/main has no new commits to export."
  fi
  echo ""
  if ! is_ancestor "$old" "$new"; then
    echo "⚠️  The upstream branch has commits that upstream/main doesn't have, so it can't be fast-forwarded."
    return
  fi
  read -r -p "Fast-forward local upstream branch from ${old:0:12} to ${new:0:12}? [y/N] " || echo ""
  if [[ "$REPLY" =~ ^[Yy]$ ]]; then
    fast_forward "$old" "$new"
  else
    echo "The upstream branch is unchanged."
  fi
}

main() {
  git rev-parse --show-toplevel >/dev/null
  if [ $# -gt 0 ]; then
    select_commits "$@"
    export_commits
  else
    export_new_commits
  fi
}

main "$@"
