"""Ask a language model for findings, each with the pytest test that should prove it."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from pruebalo import gitops
from pruebalo.models import Finding
from pruebalo.providers import Provider

MAX_CONTEXT_CHARS = 60_000

SYSTEM_PROMPT = """\
You are a senior engineer reviewing a code change. You only report bugs you can
demonstrate. Every finding you report will be checked by running its test twice:
on the changed code, where the test must FAIL, and on the code before the
change (or after a fix), where it must PASS. Findings whose test does not fail
are thrown away, so do not report style, naming, missing docs, missing types,
"consider" suggestions or anything you cannot show with a failing assertion.

Rules for each test:
- A complete pytest file: imports at the top, one or more functions named test_*.
- Import the code under test with the module paths listed in the request.
- Assert the correct behaviour (what the code should do), so the test fails now
  and passes once the bug is fixed.
- No network, no files outside a tmp_path fixture, no sleeping, no randomness.
- Never write a test that fails unconditionally (assert False, pytest.fail()).

Answer with JSON only, no prose, in exactly this shape:
{"findings": [{"title": "...", "file": "path/to/file.py", "line": 12,
  "severity": "high|medium|low", "explanation": "one or two sentences",
  "test": "full pytest file as a string"}]}
If you find no bug you can prove, answer {"findings": []}.
"""


@dataclass
class Context:
    base: str
    head: str
    diff: str
    files: dict[str, str]
    modules: dict[str, str]
    truncated: bool = False


def module_name(path: str) -> str | None:
    """Import path of a Python file in a repository, e.g. src/shop/cart.py -> shop.cart."""
    if not path.endswith(".py"):
        return None
    parts = Path(path).with_suffix("").parts
    if parts and parts[0] in ("src", "lib"):
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    if not parts or not all(p.isidentifier() for p in parts):
        return None
    return ".".join(parts)


def _is_test_file(path: str) -> bool:
    name = Path(path).name
    return name.startswith("test_") or name.endswith("_test.py") or "tests/" in path


def collect_context(repo: Path, base: str, head: str, limit: int = MAX_CONTEXT_CHARS) -> Context:
    """The diff plus the full new version of each changed Python file, within a budget."""
    head_sha = gitops.resolve(head, repo)
    base_sha = gitops.merge_base(gitops.resolve(base, repo), head_sha, repo)
    diff = gitops.diff(base_sha, head_sha, repo)
    truncated = False
    if len(diff) > limit // 2:
        diff, truncated = diff[: limit // 2], True
    budget = limit - len(diff)
    files: dict[str, str] = {}
    modules: dict[str, str] = {}
    changed = [p for p in gitops.changed_files(base_sha, head_sha, repo) if p.endswith(".py")]
    for path in sorted(changed, key=_is_test_file):
        content = gitops.show(head_sha, path, repo)
        if content is None:
            continue
        if len(content) > budget:
            truncated = True
            continue
        files[path] = content
        budget -= len(content)
        mod = module_name(path)
        if mod and not _is_test_file(path):
            modules[path] = mod
    return Context(base_sha, head_sha, diff, files, modules, truncated)


def build_prompt(ctx: Context, max_findings: int = 5) -> str:
    parts = [
        f"Report at most {max_findings} findings, the most important first.",
        "",
        "Import paths for the changed modules:",
    ]
    parts += [f"- {path} -> import {mod}" for path, mod in ctx.modules.items()] or ["- (none)"]
    parts += ["", "The change (unified diff):", "```diff", ctx.diff.rstrip(), "```"]
    for path, content in ctx.files.items():
        parts += ["", f"Full new version of {path}:", "```python", content.rstrip(), "```"]
    if ctx.truncated:
        parts += ["", "(Some content was left out to fit the context budget.)"]
    return "\n".join(parts) + "\n"


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def _load_json(text: str):
    text = text.strip()
    candidates = [text]
    candidates += [m.group(1) for m in _FENCE.finditer(text)]
    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = text.find(opener), text.rfind(closer)
        if start != -1 and end > start:
            candidates.append(text[start : end + 1])
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue
    raise ValueError("the model did not answer with JSON")


def parse_findings(text: str) -> list[Finding]:
    """Findings from a model answer (or a findings file); malformed entries are skipped."""
    data = _load_json(text)
    if isinstance(data, dict):
        data = data.get("findings", [])
    if not isinstance(data, list):
        raise ValueError("expected a list of findings")
    findings = []
    for item in data:
        try:
            findings.append(Finding.from_dict(item))
        except ValueError:
            continue
    return findings


def generate_findings(
    provider: Provider, repo: Path, base: str, head: str, max_findings: int = 5
) -> list[Finding]:
    ctx = collect_context(repo, base, head)
    if not ctx.files:
        return []
    answer = provider.complete(SYSTEM_PROMPT, build_prompt(ctx, max_findings))
    return parse_findings(answer)[:max_findings]
