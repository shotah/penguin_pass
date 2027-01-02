#!/usr/bin/env python3
"""Rewrite staged Rust with rustfmt and update the git index.

Formats the staged blob so a partial commit does not pick up unstaged
hunks. Syncs the worktree the same way as tools/fix-staged-whitespace.py.
Then runs ./x fmt so an unformatted file still fails the commit.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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


def _is_rust(path: bytes) -> bool:
    return path.lower().endswith(b".rs")


def _temp_path(file_path: Path) -> Path:
    return file_path.with_name(f".{file_path.stem}.lefthook-fmt.rs")


def _rustfmt(paths: list[Path]) -> None:
    if not paths:
        return
    rels = [str(path.relative_to(ROOT)) for path in paths]
    proc = subprocess.run(
        [str(ROOT / "x"), "fmt", "fix", "--", *rels],
        cwd=ROOT,
        check=False,
    )
    if proc.returncode != 0:
        sys.exit(proc.returncode)


def _fmt_check() -> int:
    proc = subprocess.run([str(ROOT / "x"), "fmt"], cwd=ROOT, check=False)
    return proc.returncode


def main() -> int:
    work: list[tuple[bytes, str, bytes, Path, bytes | None]] = []

    for path in _staged_paths():
        if not _is_rust(path):
            continue
        mode = _index_mode(path)
        if mode is None or mode in ("120000", "160000"):
            continue
        staged = _staged_blob(path)
        if staged is None:
            continue
        file_path = ROOT / path.decode("utf-8")
        try:
            worktree = file_path.read_bytes() if file_path.is_file() else None
        except OSError:
            worktree = None
        work.append((path, mode, staged, file_path, worktree))

    temps: list[Path] = []
    try:
        to_format: list[Path] = []
        for _path, _mode, staged, file_path, worktree in work:
            if worktree is not None:
                to_format.append(file_path)
            if worktree != staged:
                temp = _temp_path(file_path)
                temp.write_bytes(staged)
                temps.append(temp)
                to_format.append(temp)
        _rustfmt(to_format)

        for path, mode, staged, file_path, worktree in work:
            if worktree == staged:
                formatted = file_path.read_bytes()
            else:
                formatted = _temp_path(file_path).read_bytes()
            if formatted != staged:
                _write_index(mode, path, formatted)
                print(f"fixed {path.decode('utf-8')}")
    finally:
        for temp in temps:
            try:
                temp.unlink()
            except OSError:
                pass

    return _fmt_check()


if __name__ == "__main__":
    sys.exit(main())
