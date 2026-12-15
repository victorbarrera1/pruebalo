"""The few git operations pruebalo needs: diffs, file contents and throwaway worktrees."""

from __future__ import annotations

import contextlib
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path


class GitError(RuntimeError):
    pass


def git(*args: str, cwd: Path | str = ".") -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise GitError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout


def repo_root(path: Path | str = ".") -> Path:
    return Path(git("rev-parse", "--show-toplevel", cwd=path).strip())


def resolve(rev: str, cwd: Path | str = ".") -> str:
    """Full commit hash of a revision; raises GitError if it does not exist."""
    return git("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", cwd=cwd).strip()


def default_base(cwd: Path | str = ".") -> str:
    """Best guess for the branch a change will be merged into."""
    for candidate in ("origin/HEAD", "origin/main", "origin/master", "main", "master"):
        with contextlib.suppress(GitError):
            resolve(candidate, cwd)
            return candidate
    return "HEAD~1"


def merge_base(base: str, head: str, cwd: Path | str = ".") -> str:
    return git("merge-base", base, head, cwd=cwd).strip()


def diff(base: str, head: str, cwd: Path | str = ".", context: int = 3) -> str:
    return git("diff", f"-U{context}", "--no-color", base, head, "--", cwd=cwd)


def changed_files(base: str, head: str, cwd: Path | str = ".") -> list[str]:
    out = git("diff", "--name-only", "--diff-filter=ACMR", base, head, cwd=cwd)
    return [line for line in out.splitlines() if line]


def show(rev: str, path: str, cwd: Path | str = ".") -> str | None:
    """Contents of a file at a revision, or None if it does not exist there."""
    try:
        return git("show", f"{rev}:{path}", cwd=cwd)
    except GitError:
        return None


@contextlib.contextmanager
def worktree(rev: str, cwd: Path | str = ".") -> Iterator[Path]:
    """Check a revision out into a temporary directory and remove it afterwards."""
    tmp = Path(tempfile.mkdtemp(prefix="pruebalo-"))
    path = tmp / "tree"
    git("worktree", "add", "--detach", "--force", str(path), rev, cwd=cwd)
    try:
        yield path
    finally:
        with contextlib.suppress(GitError):
            git("worktree", "remove", "--force", str(path), cwd=cwd)
        shutil.rmtree(tmp, ignore_errors=True)
        with contextlib.suppress(GitError):
            git("worktree", "prune", cwd=cwd)
