"""Run each finding's test on both sides of a change and decide what it proves.

A finding is *proven* when its test fails on the change (head) and passes on the
code the change started from (base). That one rule removes most of the noise an
AI reviewer produces: a hallucinated API fails on both sides, a nitpick has no
failing test at all, and a misunderstanding passes on the head.
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from pathlib import Path

from pruebalo import gitops
from pruebalo.models import Finding, Result, Review, Run, Verdict

TEST_DIR = ".pruebalo"
DEFAULT_TIMEOUT = 60.0

# Failures that mean "this name does not exist here" rather than "this behaves wrong".
MISSING_NAME = {"ImportError", "ModuleNotFoundError", "NameError", "AttributeError"}
# Failures that say more about the test than about the code under test.
NOT_A_BUG = MISSING_NAME | {"SyntaxError", "IndentationError", "fixture", "Skipped", ""}

SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "AUTH")

_EXC_LINE = re.compile(r"^E\s+(?:[\w.]+\.)?([A-Z]\w*(?:Error|Exception|Exit|Interrupt))\b", re.M)
_EXC_ANY = re.compile(r"\b(?:[\w]+\.)*([A-Z]\w*(?:Error|Exception))\b")


def find_python(repo: Path, explicit: str | None = None) -> str:
    """Interpreter that runs the tests: --python, the repo's .venv, or our own."""
    if explicit:
        return explicit
    for candidate in (repo / ".venv" / "bin" / "python", repo / ".venv" / "Scripts" / "python.exe"):
        if candidate.exists() and _has_pytest(str(candidate)):
            return str(candidate)
    return sys.executable


def _has_pytest(python: str) -> bool:
    proc = subprocess.run([python, "-c", "import pytest"], capture_output=True)
    return proc.returncode == 0


def is_trivial(test: str) -> bool:
    """True when the test fails no matter what code it runs (``assert False`` and friends)."""
    try:
        tree = ast.parse(test)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.name.startswith("test"):
            continue
        for stmt in node.body:
            if isinstance(stmt, ast.Assert) and isinstance(stmt.test, ast.Constant):
                if not stmt.test.value:
                    return True
            if isinstance(stmt, ast.Raise) and stmt.exc is not None:
                return True
            if (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Call)
                and isinstance(stmt.value.func, ast.Attribute)
                and stmt.value.func.attr == "fail"
            ):
                return True
    return False


def _clean_env(tree: Path) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not any(hint in k.upper() for hint in SECRET_HINTS)
        and k not in ("PYTHONPATH", "PYTEST_ADDOPTS")
    }
    paths = [str(tree)]
    if (tree / "src").is_dir():
        paths.insert(0, str(tree / "src"))
    env["PYTHONPATH"] = os.pathsep.join(paths)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONHASHSEED"] = "0"
    return env


def _exception(text: str) -> str:
    match = _EXC_LINE.search(text)
    if match:
        return match.group(1)
    match = _EXC_ANY.search(text)
    return match.group(1) if match else ""


def _excerpt(text: str, limit: int = 1200) -> str:
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    keep = [ln for ln in lines if ln.startswith(("E ", ">", "    assert")) or "Error" in ln]
    text = "\n".join(keep or lines[-15:])
    return text if len(text) <= limit else text[-limit:]


def parse_junit(path: Path, returncode: int, stdout: str) -> Run:
    """Turn pytest's JUnit XML (or its absence) into a Run."""
    if not path.exists():
        return Run("error", _exception(stdout), _excerpt(stdout))
    root = ET.parse(path).getroot()
    cases = list(root.iter("testcase"))
    for case in cases:
        node = case.find("error")
        if node is not None:
            text = (node.get("message") or "") + "\n" + (node.text or "")
            exc = _exception(text)
            if "fixture" in text and "not found" in text:
                exc = "fixture"
            return Run("error", exc, _excerpt(text))
    for case in cases:
        node = case.find("failure")
        if node is not None:
            message = node.get("message") or ""
            text = message + "\n" + (node.text or "")
            exc = "AssertionError" if message.startswith("assert") else _exception(text)
            return Run("failed", exc or "AssertionError", _excerpt(text))
    ran = [c for c in cases if c.find("skipped") is None]
    if not ran:
        return Run("error", "Skipped" if cases else "", _excerpt(stdout))
    if returncode not in (0, 1):
        return Run("error", _exception(stdout), _excerpt(stdout))
    return Run("passed")


def run_test(
    tree: Path, test: str, python: str, timeout: float = DEFAULT_TIMEOUT, name: str = "1"
) -> Run:
    """Write ``test`` into ``tree`` and run it with pytest."""
    folder = tree / TEST_DIR
    folder.mkdir(exist_ok=True)
    test_file = folder / f"test_pruebalo_{name}.py"
    test_file.write_text(test, encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="pruebalo-junit-") as tmp:
        junit = Path(tmp) / "junit.xml"
        cmd = [
            python,
            "-m",
            "pytest",
            str(test_file),
            "-q",
            "--no-header",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:randomly",
            "-o",
            "addopts=",
            f"--rootdir={tree}",
            f"--junitxml={junit}",
        ]
        try:
            proc = subprocess.run(
                cmd,
                cwd=tree,
                env=_clean_env(tree),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return Run("timeout", "Timeout", f"no result after {timeout:g} s")
        finally:
            test_file.unlink(missing_ok=True)
        return parse_junit(junit, proc.returncode, proc.stdout + proc.stderr)


def classify(head: Run, base: Run | None) -> tuple[Verdict, str]:
    """Decide what a test's results on both sides prove."""
    if head.outcome == "passed":
        return Verdict.NOT_REPRODUCED, "the test passes on this change, so the bug is not there"
    if base is not None and base.outcome == "passed":
        what = "hangs" if head.outcome == "timeout" else f"fails ({head.exception or 'error'})"
        return Verdict.PROVEN, f"{what} on this change and passes on the base"
    if head.outcome in ("error", "timeout"):
        why = head.exception or head.outcome
        return Verdict.INVALID_TEST, f"the test could not run on this change ({why})"
    if head.exception in NOT_A_BUG:
        return Verdict.INVALID_TEST, f"the test fails with {head.exception or 'an unknown error'}"
    if base is None:
        return Verdict.INVALID_TEST, "there was no base to compare with"
    if base.exception in MISSING_NAME:
        return (
            Verdict.PROVEN_NEW_CODE,
            f"fails ({head.exception}) on this change; the code it tests is new",
        )
    if base.outcome == "failed" and base.exception == head.exception:
        return Verdict.PRE_EXISTING, f"fails the same way ({head.exception}) before this change"
    return Verdict.INVALID_TEST, (
        f"fails with {head.exception} on this change but with "
        f"{base.exception or base.outcome} on the base"
    )


def prove(
    finding: Finding,
    head_tree: Path,
    base_tree: Path,
    python: str,
    timeout: float = DEFAULT_TIMEOUT,
    name: str = "1",
) -> Result:
    if is_trivial(finding.test):
        run = Run("failed", "AssertionError", "the test fails unconditionally")
        return Result(finding, Verdict.INVALID_TEST, run, None, "the test fails unconditionally")
    head = run_test(head_tree, finding.test, python, timeout, name)
    base = None
    if head.outcome != "passed":
        base = run_test(base_tree, finding.test, python, timeout, name)
    verdict, reason = classify(head, base)
    return Result(finding, verdict, head, base, reason)


def slug(text: str, limit: int = 48) -> str:
    """File-name friendly version of a title, cut at a word boundary."""
    value = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if len(value) > limit:
        cut = value[:limit]
        value = cut[: cut.rfind("_")] if "_" in cut else cut
    return value or "finding"


def keep_test(result: Result, folder: Path) -> Path:
    """Save a proven finding's test so it stays as a regression test."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"test_pruebalo_{slug(result.finding.title)}.py"
    n = 2
    while path.exists():
        path = folder / f"test_pruebalo_{slug(result.finding.title)}_{n}.py"
        n += 1
    header = f'"""Regression test kept by pruebalo: {result.finding.title}"""\n\n'
    path.write_text(header + result.finding.test, encoding="utf-8")
    return path


def verify(
    findings: Iterable[Finding],
    repo: Path,
    base: str,
    head: str,
    python: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    keep: Path | None = None,
    on_result: Callable[[Result], None] | None = None,
) -> Review:
    """Prove or drop each finding against ``base`` and ``head`` of ``repo``."""
    findings = list(findings)
    head_sha = gitops.resolve(head, repo)
    base_sha = gitops.merge_base(gitops.resolve(base, repo), head_sha, repo)
    review = Review(base=base_sha, head=head_sha)
    interpreter = find_python(repo, python)
    if not findings:
        return review
    with gitops.worktree(head_sha, repo) as head_tree, gitops.worktree(base_sha, repo) as base_tree:
        for i, finding in enumerate(findings, start=1):
            result = prove(finding, head_tree, base_tree, interpreter, timeout, str(i))
            if keep is not None and result.verdict.confirmed:
                result.kept_as = str(keep_test(result, keep))
            review.results.append(result)
            if on_result:
                on_result(result)
    return review
