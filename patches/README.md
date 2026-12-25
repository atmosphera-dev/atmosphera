# Upstream Patches

Patch files for cherry-picking upstream (Noctalia Shell) fixes into Atmosphera.

## Workflow

### 1. Generate patches for new upstream commits

```bash
./Scripts/dev/get-patches-from-commits.sh
```

This finds all commits on `upstream/main` not yet on the `upstream` branch,
exports them as `.patch` files, and asks if you want to fast-forward your local
`upstream` branch. It never pushes.

Each run writes a new directory here, named after the local time. `export.txt` in it
lists the commits and their files; it is written last, so a directory without it is
an export that failed. An empty commit is listed there without a file, because it
has nothing to apply. If a commit can't be exported, nothing is fast-forwarded.

You can also generate patches for specific commits:

```bash
./Scripts/dev/get-patches-from-commits.sh <commit1> <commit2> <commit3>
./Scripts/dev/get-patches-from-commits.sh <from>..<to>
```

> **NOTE:** Patches are numbered oldest → newest in the order you pass them. Merge
> commits have no patch: a range leaves them out, and naming one is an error.

### 2. Pull a specific commit (e.g. from v5-dev)

```bash
curl -Lo patches/<name>.patch https://github.com/noctalia-dev/noctalia-shell/commit/<hash>.patch
```

Saves the patch directly into `patches/`, ready to apply with step 3.

### 3. Apply a patch

```bash
./Scripts/dev/apply-patch.sh patches/<directory>/<patch-file>.patch
```

This shows a summary, asks for confirmation, applies via `git am`, then offers
to delete the patch file once it is committed.

- Uncommitted changes to tracked files are stashed first and put back afterwards,
  staged ones as staged. The stash entry stays as a copy, and the script prints its
  commit. When you don't need it, find its number with
  `git stash list --format='%gd %H'` and drop that one: `git stash drop 'stash@{N}'`.
  A plain `git stash drop` takes the newest entry, which may be another one.
- If your changes conflict with the patch, the script fails and prints the entry that
  holds them.
- With `--reject`, whatever fits is applied without a commit. That is never reported
  as success: the script fails, keeps the patch file and lists the rejected hunks.
- It doesn't start while another `git am`, rebase, merge, cherry-pick or revert is
  in progress, and it doesn't touch that operation.

## Notes

- Patch files and export directories are gitignored at the repo root.
- After applying and pushing, publish the `upstream` branch with the command the export
  printed: `git push origin <commit>:refs/heads/upstream`. It names the exported commit,
  because `upstream/main` may have moved since. If `upstream` is checked out, fast-forward
  it there first, also to that commit: `git merge --ff-only <commit>`.
- You can also manually edit a patch file before applying if the automatic
  `--reject` fallback leaves unresolved hunks.
