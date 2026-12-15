import subprocess
from pathlib import Path

import pytest


def run(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def make_repo(tmp_path):
    """Create a git repo with one commit per dict of files; returns (path, [shas])."""

    def factory(*commits: dict[str, str]) -> tuple[Path, list[str]]:
        repo = tmp_path / "repo"
        repo.mkdir()
        run("git", "init", "-q", "-b", "main", cwd=repo)
        run("git", "config", "user.email", "test@example.com", cwd=repo)
        run("git", "config", "user.name", "Test", cwd=repo)
        run("git", "config", "commit.gpgsign", "false", cwd=repo)
        shas = []
        for i, files in enumerate(commits):
            for name, content in files.items():
                target = repo / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content)
            run("git", "add", "-A", cwd=repo)
            run("git", "commit", "-q", "-m", f"commit {i}", cwd=repo)
            sha = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True
            ).stdout.strip()
            shas.append(sha)
        return repo, shas

    return factory
