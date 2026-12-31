#!/usr/bin/env python3
"""Fix trailing whitespace and extra blank lines at EOF on staged text files.

Skips binary blobs (suffix, NUL, or invalid UTF-8). Updates the git index
(not via git add). Re-runs git diff --cached --check on staged text paths.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_BINARY_SUFFIXES: tuple[bytes, ...] = (
    b".bin",
    b".png",
    b".jpg",
    b".jpeg",
    b".webp",
    b".gif",
    b".glb",
    b".wasm",
    b".so",
    b".dll",
    b".dylib",
    b".exe",
    b".ttf",
    b".otf",
    b".woff",
    b".woff2",
    b".ogg",
    b".mp3",
    b".wav",
    b".flac",
    b".fit",
    b".zip",
    b".gz",
    b".7z",
    b".pdf",
    b".ico",
    b".icns",
    b".pyc",
)


def is_binary(path: bytes, data: bytes) -> bool:
    """True when the path or blob should not be treated as UTF-8 text."""
    lower = path.lower()
    if any(lower.endswith(suffix) for suffix in _BINARY_SUFFIXES):
        return True
    if b"\x00" in data:
        return True
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def fix_whitespace(data: bytes) -> bytes:
    """Strip trailing spaces/tabs per line and trailing empty lines at EOF."""
    if not data:
        return b""
    if b"\x00" in data:
        return data

    use_crlf = b"\r\n" in data
    had_trailing_newline = data.endswith(b"\n")

    lines: list[bytes] = []
    for segment in data.split(b"\n"):
        if segment.endswith(b"\r"):
            segment = segment[:-1]
        lines.append(segment.rstrip(b" \t"))

    while lines and lines[-1] == b"":
        lines.pop()

    if not lines:
        return b""

    sep = b"\r\n" if use_crlf else b"\n"
    body = sep.join(lines)
    if had_trailing_newline:
        return body + sep
    return body


def _self_test() -> None:
    cases: list[tuple[bytes, bytes, str]] = [
        (b"line one\nline two\n\n", b"line one\nline two\n", "extra EOF blank line"),
        (b"hello  \t\n", b"hello\n", "trailing spaces"),
        (b"a\r\nb  \r\n", b"a\r\nb\r\n", "CRLF preserved"),
        (b"no newline", b"no newline", "missing final newline"),
        (b"<<<<<<< ours\n=======\n>>>>>>> theirs\n", b"<<<<<<< ours\n=======\n>>>>>>> theirs\n", "conflict markers kept"),
        (b"", b"", "empty file"),
        (b"\n\n\n", b"", "only blank lines"),
        (b"bin\x00ary", b"bin\x00ary", "binary NUL unchanged"),
    ]
    for raw, want, label in cases:
        got = fix_whitespace(raw)
        assert got == want, f"{label}: {got!r} != {want!r}"

    assert is_binary(b"mesh.bin", b"plain ascii gltf buffer")
    late_nul = b"a" * 8001 + b"\x00"
    assert is_binary(b"note.txt", late_nul)
    assert is_binary(b"note.txt", b"\xff\xfe")
    assert not is_binary(b"readme.md", b"# hello\n")
    assert not is_binary(b"src/lib.rs", b"fn main() {}\n")

    print("self-test ok", file=sys.stderr)


def _run_git(args: list[str], *, input_data: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args],
        input=input_data,
        capture_output=True,
        check=False,
    )


def _staged_paths() -> list[bytes]:
    proc = _run_git(
        ["diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"],
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr.decode("utf-8", errors="replace"))
        sys.exit(proc.returncode)
    if not proc.stdout:
        return []
    return [p for p in proc.stdout.split(b"\0") if p]


def _index_mode(path: bytes) -> str | None:
    proc = _run_git(["ls-files", "-s", "--", path.decode("utf-8")])
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    line = proc.stdout.splitlines()[0]
    return line.split(b" ", 1)[0].decode("ascii")


def _staged_blob(path: bytes) -> bytes | None:
    proc = _run_git(["show", f":{path.decode('utf-8')}"])
    if proc.returncode != 0:
        return None
    return proc.stdout


def _write_index(mode: str, path: bytes, blob: bytes) -> None:
    proc = _run_git(["hash-object", "-w", "--stdin"], input_data=blob)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr.decode("utf-8", errors="replace"))
        sys.exit(proc.returncode)
    obj = proc.stdout.strip().decode("ascii")
    path_str = path.decode("utf-8")
    proc = _run_git(["update-index", "--cacheinfo", f"{mode},{obj},{path_str}"])
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr.decode("utf-8", errors="replace"))
        sys.exit(proc.returncode)


def _sync_worktree(path: bytes, old_staged: bytes, fixed_staged: bytes) -> None:
    file_path = Path(path.decode("utf-8"))
    if not file_path.is_file():
        return
    try:
        worktree = file_path.read_bytes()
    except OSError:
        return
    if worktree == old_staged:
        if worktree != fixed_staged:
            file_path.write_bytes(fixed_staged)
    else:
        fixed_worktree = fix_whitespace(worktree)
        if fixed_worktree != worktree:
            file_path.write_bytes(fixed_worktree)


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--self-test":
        _self_test()
        return 0

    text_paths: list[bytes] = []

    for path in _staged_paths():
        mode = _index_mode(path)
        if mode is None:
            continue
        if mode in ("120000", "160000"):
            continue
        old_staged = _staged_blob(path)
        if old_staged is None:
            continue
        if is_binary(path, old_staged):
            continue
        text_paths.append(path)
        fixed = fix_whitespace(old_staged)
        if fixed != old_staged:
            _write_index(mode, path, fixed)
            _sync_worktree(path, old_staged, fixed)
            print(f"fixed {path.decode('utf-8')}")

    if not text_paths:
        return 0

    path_args = [p.decode("utf-8") for p in text_paths]
    check = _run_git(["diff", "--cached", "--check", "--", *path_args])
    if check.stdout:
        sys.stdout.buffer.write(check.stdout)
    if check.stderr:
        sys.stderr.buffer.write(check.stderr)
    return check.returncode


if __name__ == "__main__":
    sys.exit(main())