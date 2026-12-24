#!/usr/bin/env python3
"""Generate GitHub Release markdown from commits since the previous numbered tag."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

RE_TAG = re.compile(r"^v\d+\.\d+\.\d+$")
RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RE_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
RE_COMMIT = re.compile(r"^[0-9a-fA-F]{7,40}$")
RE_RELEASE_SUBJECT = re.compile(r"^Release v[0-9]")
RE_SHA256_LINE = re.compile(r"^sha256: ([0-9a-fA-F]{64})$", re.MULTILINE)
RE_WHATS_NEW_BULLET = re.compile(r"^\s*[-*]\s+\S")
RE_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
REPO_COMPARE = "https://github.com/shotah/penguin_pass/compare"

Commit = tuple[str, str]  # short sha, subject


def default_root() -> Path:
    return Path(__file__).resolve().parent.parent


def tag_version(tag: str) -> str:
    return tag[1:] if tag.startswith("v") else tag


def resolve_tag_end(tag: str, end: str | None) -> str:
    """Numbered mode: commit collection stops at ``end`` (defaults to ``tag``)."""
    return end if end is not None else tag


def log_revision(previous: str | None, end: str) -> tuple[str | None, str | None]:
    """Return (rev_range, lone_rev) arguments for :func:`git_commits`."""
    if previous:
        return f"{previous}..{end}", None
    return None, end


def parse_log_output(text: str) -> list[Commit]:
    """Parse git log --pretty=format:%h%x09%s (newest commit first)."""
    commits: list[Commit] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        short, _, subject = line.partition("\t")
        if not short or not subject:
            continue
        commits.append((short, subject))
    return commits


def filter_commits(commits: list[Commit]) -> list[Commit]:
    """Drop release bumps and merge subjects."""
    out: list[Commit] = []
    for short, subject in commits:
        if RE_RELEASE_SUBJECT.match(subject):
            continue
        if subject.startswith("Merge "):
            continue
        out.append((short, subject))
    return out


def whats_new_lines(commits: list[Commit], *, empty_line: str) -> list[str]:
    if not commits:
        return [f"- {empty_line}"]
    return [f"- {subject} (`{short}`)" for short, subject in commits]


def strip_html_comments(text: str) -> str:
    return RE_HTML_COMMENT.sub("", text)


def whats_new_file_has_bullets(text: str) -> bool:
    return any(RE_WHATS_NEW_BULLET.match(line) for line in text.splitlines())


def prepare_whats_new_body(text: str) -> str:
    """Drop HTML comments; keep bullet lines and other release copy."""
    stripped = strip_html_comments(text)
    lines = [line.rstrip() for line in stripped.splitlines()]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines) + "\n" if lines else ""


def read_whats_new_file(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"whats-new file not found: {path}") from exc
    if not whats_new_file_has_bullets(text):
        raise RuntimeError("whats-new file has no bullet lines")
    body = prepare_whats_new_body(text)
    if not whats_new_file_has_bullets(body):
        raise RuntimeError("whats-new file has no bullet lines")
    return body


def resolve_sha256(
    explicit: str | None,
    existing_body_file: Path | None,
) -> str | None:
    if explicit is not None:
        return explicit
    if existing_body_file is None:
        return None
    try:
        text = existing_body_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"cannot read {existing_body_file}: {exc}") from exc
    match = RE_SHA256_LINE.search(text)
    if match is None:
        return None
    return match.group(1).lower()


def format_numbered_body(
    tag: str,
    previous: str | None,
    commits: list[Commit],
    *,
    flatpak_name: str | None,
    sha256: str | None,
    whats_new_text: str | None = None,
) -> str:
    version = tag_version(tag)
    flatpak = flatpak_name or f"penguin-pass-{version}-x86_64.flatpak"
    lines = ["## What's new", ""]
    if whats_new_text is not None:
        lines.append(whats_new_text.rstrip("\n"))
    else:
        lines.extend(
            whats_new_lines(
                commits,
                empty_line="No commits besides the version bump.",
            )
        )
    lines.extend(["", "## Downloads", ""])
    lines.append(f"Linux Flatpak: `{flatpak}`")
    lines.append(f"Install: `flatpak install --user ./{flatpak}`")
    if sha256 is not None:
        lines.append(f"sha256: {sha256}")
    lines.append("")
    lines.append("Windows: `penguin-pass-windows-x86_64.zip`")
    lines.append(
        "macOS: `penguin-pass-macos-universal.zip` (ad-hoc signed, not notarized)"
    )
    lines.append("")
    if previous:
        lines.append(f"**Full Changelog**: {REPO_COMPARE}/{previous}...{tag}")
    return "\n".join(lines) + "\n"


def format_latest_body(
    commit: str,
    date: str,
    previous: str | None,
    commits: list[Commit],
    *,
    flatpak_name: str,
    sha256: str,
) -> str:
    if previous:
        heading = f"## What's new since {previous}"
        empty_line = f"No commits since {previous}."
    else:
        heading = "## What's new"
        empty_line = "No commits."
    lines = [
        "Latest build of main.",
        "",
        heading,
        "",
    ]
    lines.extend(whats_new_lines(commits, empty_line=empty_line))
    lines.extend(
        [
            "",
            f"Commit: {commit}",
            f"Date: {date}",
            "",
            f"Install: flatpak install --user ./{flatpak_name}",
            "",
            f"sha256: {sha256}",
        ]
    )
    return "\n".join(lines) + "\n"


def _run_git(root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc


def git_previous_tag_before(root: Path, end: str) -> str | None:
    proc = _run_git(
        root,
        ["describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", f"{end}^"],
    )
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def git_latest_numbered_tag_at(root: Path, commit: str) -> str | None:
    proc = _run_git(
        root,
        ["describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", commit],
    )
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def git_commits(root: Path, rev_range: str | None, end: str | None) -> list[Commit]:
    pretty = ["log", "--no-merges", "--pretty=format:%h%x09%s"]
    if rev_range:
        pretty.append(rev_range)
    elif end:
        pretty.append(end)
    proc = _run_git(root, pretty)
    if proc.returncode != 0:
        msg = proc.stderr.strip() or proc.stdout.strip() or "git log failed"
        raise RuntimeError(msg)
    return parse_log_output(proc.stdout)


def collect_commits_for_end(
    root: Path,
    end: str,
    previous: str | None,
) -> list[Commit]:
    rev_range, lone = log_revision(previous, end)
    raw = git_commits(root, rev_range, lone)
    return filter_commits(raw)


def collect_commits_latest(
    root: Path,
    commit: str,
    previous: str | None,
) -> list[Commit]:
    return collect_commits_for_end(root, commit, previous)


def validation_error(args: argparse.Namespace) -> str | None:
    if args.self_test:
        return None

    if args.end is not None and args.tag is None:
        return "release-notes: --end requires --tag"

    if args.sha256 is not None and not RE_SHA256.fullmatch(args.sha256):
        return "release-notes: bad --sha256 (want 64 hex chars)"

    if args.previous is not None and not RE_TAG.fullmatch(args.previous):
        return "release-notes: bad --previous (want vX.Y.Z)"

    if args.tag is not None:
        if not RE_TAG.fullmatch(args.tag):
            return "release-notes: bad --tag (want vX.Y.Z)"
        if args.commit or args.date:
            return "release-notes: --commit and --date are only for --latest"
        return None

    if args.whats_new_file is not None:
        return "release-notes: --whats-new-file is only for --tag"

    if not args.latest:
        return "release-notes: specify --tag, --latest, or --self-test"

    if not args.commit or not RE_COMMIT.fullmatch(args.commit):
        return "release-notes: bad --commit (want hex SHA, 7–40 chars)"
    if not args.date or not RE_DATE.fullmatch(args.date):
        return "release-notes: bad --date (want YYYY-MM-DD)"
    if not args.flatpak_name:
        return "release-notes: --flatpak-name is required for --latest"
    if args.sha256 is None or not RE_SHA256.fullmatch(args.sha256):
        return "release-notes: --sha256 is required for --latest (64 hex chars)"
    return None


def _self_test() -> None:
    assert resolve_tag_end("v2.0.0", None) == "v2.0.0"
    assert resolve_tag_end("v2.0.0", "HEAD") == "HEAD"
    assert log_revision("v1.0.0", "v2.0.0") == ("v1.0.0..v2.0.0", None)
    assert log_revision("v1.0.0", "HEAD") == ("v1.0.0..HEAD", None)
    assert log_revision(None, "HEAD") == (None, "HEAD")

    bad_prev = argparse.Namespace(
        self_test=False,
        tag="v1.0.0",
        latest=False,
        end=None,
        previous="1.0.0",
        sha256=None,
        commit=None,
        date=None,
        flatpak_name=None,
    )
    assert validation_error(bad_prev) == "release-notes: bad --previous (want vX.Y.Z)"

    bad_end = argparse.Namespace(
        self_test=False,
        tag=None,
        latest=False,
        end="HEAD",
        previous=None,
        sha256=None,
        commit=None,
        date=None,
        flatpak_name=None,
    )
    assert validation_error(bad_end) == "release-notes: --end requires --tag"

    sample = [
        ("abc1234", "Add ride HUD tweak"),
        ("def5678", "Release v0.1.26"),
        ("111aaaa", "Merge branch 'main'"),
        ("222bbbb", "fix flatpak path"),
    ]
    filtered = filter_commits(sample)
    assert [c[1] for c in filtered] == [
        "Add ride HUD tweak",
        "fix flatpak path",
    ], filtered

    empty = filter_commits([("aaa", "Release v1.0.0")])
    assert empty == []

    hash_val = "a" * 64
    numbered = format_numbered_body(
        "v1.2.3",
        "v1.2.2",
        filtered,
        flatpak_name=None,
        sha256=hash_val,
    )
    assert "## What's new" in numbered
    assert "`abc1234`" in numbered
    assert "## Downloads" in numbered
    assert "penguin-pass-1.2.3-x86_64.flatpak" in numbered
    assert f"sha256: {hash_val}" in numbered
    assert f"{REPO_COMPARE}/v1.2.2...v1.2.3" in numbered

    no_compare = format_numbered_body(
        "v0.1.0",
        None,
        empty,
        flatpak_name="custom.flatpak",
        sha256=None,
    )
    assert "Full Changelog" not in no_compare
    assert "custom.flatpak" in no_compare
    assert "sha256:" not in no_compare
    assert "No commits besides the version bump." in no_compare

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".md",
            delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(f"sha256: {'b' * 64}\n")
        preserved = resolve_sha256(None, tmp_path)
        assert preserved == "b" * 64
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    assert resolve_sha256(None, None) is None

    latest = format_latest_body(
        "deadbeefcafe",
        "2026-01-15",
        "v1.2.2",
        filtered,
        flatpak_name="penguin-pass-latest.flatpak",
        sha256="c" * 64,
    )
    assert "Latest build of main." in latest
    assert "## What's new since v1.2.2" in latest
    assert "Commit: deadbeefcafe" in latest
    assert "Date: 2026-01-15" in latest
    assert "flatpak install --user ./penguin-pass-latest.flatpak" in latest
    assert f"sha256: {'c' * 64}" in latest

    latest_no_prev = format_latest_body(
        "abc",
        "2026-01-01",
        None,
        [],
        flatpak_name="x.flatpak",
        sha256="d" * 64,
    )
    assert "## What's new\n" in latest_no_prev or "## What's new\n\n" in latest_no_prev
    assert "What's new since" not in latest_no_prev
    assert "No commits." in latest_no_prev

    fixture_body = "- Added a minimap\n- Updated grade handling\n"
    assert whats_new_file_has_bullets(fixture_body)
    assert not whats_new_file_has_bullets("<!-- no bullets -->\n")
    assert not whats_new_file_has_bullets("- \n* \n")
    assert not whats_new_file_has_bullets("")

    commented = "<!-- c -->\n- Added a minimap\n"
    body = prepare_whats_new_body(commented)
    assert "<!--" not in body
    assert "- Added a minimap" in body
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".md",
        delete=False,
    ) as tmp:
        tmp_commented = Path(tmp.name)
        tmp.write(commented)
    try:
        read_comment = read_whats_new_file(tmp_commented)
        assert "<!--" not in read_comment
        assert "Added a minimap" in read_comment
    finally:
        tmp_commented.unlink(missing_ok=True)

    tmp_whats: Path | None = None
    tmp_empty: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".md",
            delete=False,
        ) as tmp:
            tmp_whats = Path(tmp.name)
            tmp.write(fixture_body)
        read_back = read_whats_new_file(tmp_whats)
        assert "Added a minimap" in read_back
        numbered_hand = format_numbered_body(
            "v2.0.0",
            "v1.0.0",
            filtered,
            flatpak_name=None,
            sha256=None,
            whats_new_text=read_back,
        )
        assert "- Added a minimap" in numbered_hand
        assert "`abc1234`" not in numbered_hand

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".md",
            delete=False,
        ) as tmp:
            tmp_empty = Path(tmp.name)
            tmp.write("no bullets here\n")
        failed = False
        try:
            read_whats_new_file(tmp_empty)
        except RuntimeError as exc:
            assert str(exc) == "whats-new file has no bullet lines"
            failed = True
        assert failed

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".md",
            delete=False,
        ) as tmp:
            tmp_template = Path(tmp.name)
            tmp.write(
                "<!-- Player-facing bullets for the next numbered release. -->\n"
            )
        template_failed = False
        try:
            read_whats_new_file(tmp_template)
        except RuntimeError:
            template_failed = True
        finally:
            tmp_template.unlink(missing_ok=True)
        assert template_failed
    finally:
        if tmp_whats is not None:
            tmp_whats.unlink(missing_ok=True)
        if tmp_empty is not None:
            tmp_empty.unlink(missing_ok=True)

    print("release-notes self-test: ok")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=None, help="repo root (default: parent of tools/)")
    p.add_argument("--previous", metavar="PREV", default=None, help="previous numbered tag")
    p.add_argument("--end", metavar="REV", default=None, help="rev for git log (numbered mode; default: tag)")
    p.add_argument("--flatpak-name", metavar="NAME", default=None)
    p.add_argument("--sha256", metavar="HASH", default=None)
    p.add_argument("--existing-body-file", metavar="FILE", type=Path, default=None)
    p.add_argument(
        "--whats-new-file",
        metavar="FILE",
        type=Path,
        default=None,
        help="numbered release: What's new bullets from FILE instead of commits",
    )

    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tag", metavar="TAG", help="numbered release tag vX.Y.Z")
    mode.add_argument("--latest", action="store_true", help="latest prerelease notes")
    mode.add_argument("--self-test", action="store_true", help="run built-in checks")

    p.add_argument("--commit", metavar="SHA", default=None)
    p.add_argument("--date", metavar="YYYY-MM-DD", default=None)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2

    if args.self_test:
        try:
            _self_test()
        except AssertionError as exc:
            print(f"release-notes self-test: failed: {exc}", file=sys.stderr)
            return 1
        return 0

    err = validation_error(args)
    if err is not None:
        print(err, file=sys.stderr)
        return 2

    root = args.root if args.root is not None else default_root()

    try:
        sha256 = resolve_sha256(args.sha256, args.existing_body_file)
    except RuntimeError as exc:
        print(f"release-notes: {exc}", file=sys.stderr)
        return 1

    try:
        if args.tag:
            whats_new_text: str | None = None
            if args.whats_new_file is not None:
                whats_new_text = read_whats_new_file(args.whats_new_file)

            end = resolve_tag_end(args.tag, args.end)
            previous = args.previous
            if previous is None:
                previous = git_previous_tag_before(root, end)
            if whats_new_text is not None:
                commits: list[Commit] = []
            else:
                commits = collect_commits_for_end(root, end, previous)
            body = format_numbered_body(
                args.tag,
                previous,
                commits,
                flatpak_name=args.flatpak_name,
                sha256=sha256,
                whats_new_text=whats_new_text,
            )
        else:
            previous = args.previous
            if previous is None:
                previous = git_latest_numbered_tag_at(root, args.commit)
            commits = collect_commits_latest(root, args.commit, previous)
            body = format_latest_body(
                args.commit,
                args.date,
                previous,
                commits,
                flatpak_name=args.flatpak_name,
                sha256=args.sha256,
            )
    except RuntimeError as exc:
        print(f"release-notes: {exc}", file=sys.stderr)
        return 1

    sys.stdout.write(body)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())