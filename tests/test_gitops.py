import pytest

from pruebalo import gitops


def test_diff_changed_files_and_show(make_repo):
    repo, (base, head) = make_repo(
        {"calc.py": "def add(a, b):\n    return a + b\n", "README": "x\n"},
        {"calc.py": "def add(a, b):\n    return a - b\n", "new.py": "X = 1\n"},
    )
    assert gitops.repo_root(repo) == repo.resolve()
    assert gitops.resolve("HEAD", repo) == head
    assert gitops.merge_base(base, head, repo) == base
    assert sorted(gitops.changed_files(base, head, repo)) == ["calc.py", "new.py"]
    assert "-    return a + b" in gitops.diff(base, head, repo)
    assert gitops.show(base, "calc.py", repo).endswith("a + b\n")
    assert gitops.show(base, "new.py", repo) is None


def test_resolve_unknown_revision(make_repo):
    repo, _ = make_repo({"a.py": "1\n"})
    with pytest.raises(gitops.GitError):
        gitops.resolve("does-not-exist", repo)


def test_default_base_falls_back_to_main(make_repo):
    repo, _ = make_repo({"a.py": "1\n"}, {"a.py": "2\n"})
    assert gitops.default_base(repo) == "main"


def test_worktree_is_checked_out_and_removed(make_repo):
    repo, (base, _) = make_repo({"a.py": "old\n"}, {"a.py": "new\n"})
    with gitops.worktree(base, repo) as path:
        assert (path / "a.py").read_text() == "old\n"
        assert (repo / "a.py").read_text() == "new\n"
    assert not path.exists()
    assert str(path) not in gitops.git("worktree", "list", cwd=repo)
