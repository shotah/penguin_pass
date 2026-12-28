# Cutting a release

Two Flatpak builds share one workflow.

A push to `main` that changes the game builds a bundle and updates one
prerelease, tag `latest`, title `Latest build`. The file name is the
Cargo version plus the short commit, for example
`penguin-pass-0.1.0+a1b2c3d-x86_64.flatpak`. A later push replaces that
file. It does not create a `v*` release.

`./x release` is how a version gets a numbered tag. That tag is a
separate release, and it behaves as it did before the prerelease.

```text
./x release [--dry-run|--no-push] {patch|minor|major|X.Y.Z}
```

From `0.1.0`, `patch` is `0.1.1`, `minor` is `0.2.0`, and `major` is
`1.0.0`. An explicit `X.Y.Z` is used as given. It has to be newer than
the version in `Cargo.toml`.

## What the command does

It refuses to start unless all of these are true. Each failure is one
line and a non-zero exit.

- The new version is `patch`, `minor`, `major`, or `X.Y.Z`, and it is
  greater than the current one.
- `git status --porcelain` is empty, except that
  [`RELEASE_NOTES.md`](../RELEASE_NOTES.md) may be modified or
  untracked while you write bullets. Any other dirty path still fails.
- The current branch is `main`.
- The tag `v<new>` does not already exist.
- [`RELEASE_NOTES.md`](../RELEASE_NOTES.md) at the repo root has at
  least one player-facing bullet with text after the `-` or `*`
  marker (a lone `- ` or `* ` line does not count).

Write the bullets in `RELEASE_NOTES.md`, then run `./x release`. The
command stages that file with the version bump before it commits.

If those checks pass and this is not a dry run, it says that lint,
typecheck, and the full test suite take 4+ minutes and waits for an
answer. `y` or `yes` continues. Enter or any other answer cancels.
The version files are still unchanged. `--dry-run` does not ask.

It then sets `version` under `[workspace.package]` in the root
`Cargo.toml` and runs `cargo update --workspace --offline`. That
rewrites the workspace crates in `Cargo.lock` and leaves registry
crates that are already locked. Git dependencies need the toolbox
`penguin-pass-git` volume, filled by an earlier online `./x build`.
Those two files are the version. The
Flatpak metainfo is not edited here. The workflow stamps its
`<release>` from the tag on a numbered release, from the Cargo version
plus the short commit on a push to `main`, or from `Cargo.toml` alone
on a manual run. `godot/project.godot` and `godot/export_presets.cfg` do not
carry a game version. `./x package` reads the same `Cargo.toml` line.

It then runs `./x lint`, `./x typecheck`, and `./x test`. If one
fails, it copies the previous `Cargo.toml` and `Cargo.lock` back and
stops. It has not committed. The same restore and stop happens if
`tools/release-notes.py` cannot build the release notes after the
checks pass. If the process is killed and those files stay bumped, put
them back with:

```bash
git checkout -- Cargo.toml Cargo.lock
```

When the checks pass it prints the release notes, stages
`RELEASE_NOTES.md`, commits `Release v<new>` (version bump plus the
notes file), makes an annotated tag `v<new>` whose message is those
notes (not only `Release v<new>`), and pushes the branch and the tag
to `origin`. It prints each git command before it runs it.

`--dry-run` skips the confirm prompt, requires the same
`RELEASE_NOTES.md`, generates and prints the notes that would be
tagged, prints a **commit draft** from `git log` subjects (for writing
bullets), applies the bump to a temporary copy (the real `Cargo.toml`
and `Cargo.lock` stay as they are), and prints the git commands
without running them.

`--no-push` commits and tags on this machine and prints the push
command. It does not push.

After a tag push, the run is listed at
<https://github.com/shotah/penguin_pass/actions> and the numbered
release at <https://github.com/shotah/penguin_pass/releases>. The
Flatpak, Windows, and macOS tag jobs attach their artifacts to that
release. Each job builds the GitHub Release body from
`tools/release-notes.py` when it creates the release. The Flatpak
job always writes the body again so the Flatpak SHA-256 is included.
Windows and macOS upload onto an existing release and leave the body
alone. The same push of `main` also updates the `latest` prerelease,
because the version bump is not a docs-only change.

## Release notes

Numbered GitHub Releases use player-facing bullets from
[`RELEASE_NOTES.md`](../RELEASE_NOTES.md). Edit that file on `main`
before `./x release`. It holds the What's new list only (markdown
bullets, no Downloads section). After a release, replace the list for
the next version.

`tools/release-notes.py` appends the Downloads section, optional
Flatpak sha256, and a full-changelog link. Pass
`--whats-new-file RELEASE_NOTES.md` for numbered tags (the release
command and tag workflows do this automatically). Without that flag,
What's new falls back to commit subjects since the previous numbered
`v*` tag (merge commits and `Release vX.Y.Z` bumps dropped). That
fallback is what `--dry-run` prints under **commit draft**; it is not
the shipped numbered notes. It does not use GitHub's automatic
pull-request notes.

The numbered body has a What's new section, a Downloads section
(Linux Flatpak, Windows zip, macOS zip ad-hoc signed and not
notarized), an install line and sha256 for the Flatpak when the
workflow knows the hash, and a full-changelog link when a prior
numbered tag exists.

The `latest` prerelease body keeps the commit, date, install line,
and sha256, and adds What's new since the last numbered tag.

Re-running a workflow on a tag uses the workflow file on that tag's
commit. Already-published releases are not rewritten until someone
edits them or a re-run happens on a tag that contains the newer
workflow.

## Every push to main

The workflow also runs on a push to `main`. It skips a push that only
touches `docs/**`, any `*.md` file, or a picture (`png`, `jpg`,
`jpeg`, `gif`, `webp`, `svg`). Several quick pushes share one
concurrency group; the newer push cancels the older build. A `v*` tag
is a different group and is not cancelled by a push to `main`.

The bundle version is the Cargo version, a `+`, and the first seven
characters of the commit. The metainfo `<release>` is stamped with
that same string. The job then moves the git tag `latest` to this
commit with the workflow token (no git command in this checkout) and
updates the prerelease: title `Latest build`, marked prerelease, notes
from `release-notes.py --latest` with the commit, the date, install,
sha256, and What's new since the last numbered tag. The previous
`.flatpak` on that release is removed so only the new file remains.

A manual **Run workflow** on `main` builds an artifact and does not
move `latest`. Only a push does that.

## Run the same tag again

Open the failed run and choose **Re-run all jobs**. That uses the same
tag and the same commit. Do not delete the tag and push it again; a
second `./x release` of that version is refused because the tag
exists.

The **Run workflow** button starts the workflow on a branch. The
numbered release job only runs when the ref is a `v*` tag, so a button
press on `main` builds a bundle and does not attach it to a release
or to `latest`. To dispatch the workflow on the tag itself:

```bash
gh workflow run flatpak.yml --ref v0.1.1
```

That is the same `workflow_dispatch` entry as the button. As the
workflow is written, the release job runs when the ref is a `v*` tag.

## By hand

1. Set `version` under `[workspace.package]` in `Cargo.toml`.
2. `cargo update --workspace --offline` (through `./x`, that is the
   toolbox unless `PP_NATIVE=1`).
3. `./x lint`, `./x typecheck`, `./x test`.
4. Write [`RELEASE_NOTES.md`](../RELEASE_NOTES.md) with player-facing
   bullets. Stage it with the version bump. Commit `Release vX.Y.Z`.
   For the annotated tag, use
   `python3 tools/release-notes.py --tag vX.Y.Z --whats-new-file RELEASE_NOTES.md`
   as the tag message (`git tag -a vX.Y.Z -F notes.md`), or keep a
   short `-m` message. The tag workflows build the GitHub Release body
   from the same generator flags.
5. `git push origin HEAD "vX.Y.Z"`.

## Before the first tag

The workflow file is the setup. The numbered release job and the
`latest` prerelease job each ask for `contents: write` on the
automatic `GITHUB_TOKEN`. They use no secret. Actions has to be
enabled, and the repository has to allow a workflow to take that
write, including creating and moving the `latest` tag. If either job
fails with `Resource not accessible by integration`, the limit is
**Settings → Actions → General → Workflow permissions**. A ruleset
that blocks updating the tag `latest` stops the prerelease job. No
other token, environment, or secret is named in the workflow.
