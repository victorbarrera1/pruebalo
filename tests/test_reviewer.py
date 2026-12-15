import json

import pytest

from pruebalo import reviewer

from .sample_project import BASE, FINDINGS, HEAD


@pytest.mark.parametrize(
    ("path", "module"),
    [
        ("shop/pricing.py", "shop.pricing"),
        ("src/shop/cart.py", "shop.cart"),
        ("shop/__init__.py", "shop"),
        ("app.py", "app"),
        ("README.md", None),
        ("my-scripts/run.py", None),
    ],
)
def test_module_name(path, module):
    assert reviewer.module_name(path) == module


def test_collect_context_and_prompt(make_repo):
    repo, (base, head) = make_repo(
        BASE, {**HEAD, "tests/test_pricing.py": "def test_x():\n    pass\n", "notes.md": "x"}
    )
    ctx = reviewer.collect_context(repo, base, head)
    assert list(ctx.files) == ["shop/pricing.py", "tests/test_pricing.py"]
    assert ctx.modules == {"shop/pricing.py": "shop.pricing"}
    assert "quantity > BULK_THRESHOLD" in ctx.diff
    prompt = reviewer.build_prompt(ctx, max_findings=3)
    assert "at most 3 findings" in prompt
    assert "- shop/pricing.py -> import shop.pricing" in prompt
    assert "Full new version of shop/pricing.py" in prompt


def test_collect_context_respects_budget(make_repo):
    repo, (base, head) = make_repo(BASE, HEAD)
    ctx = reviewer.collect_context(repo, base, head, limit=1000)
    assert ctx.truncated
    assert len(ctx.diff) <= 500
    assert "left out" in reviewer.build_prompt(ctx)


@pytest.mark.parametrize(
    "answer",
    [
        json.dumps({"findings": FINDINGS[:2]}),
        json.dumps(FINDINGS[:2]),
        "Here you go:\n```json\n" + json.dumps({"findings": FINDINGS[:2]}) + "\n```",
        "Sure! " + json.dumps({"findings": FINDINGS[:2]}) + " Hope it helps.",
    ],
)
def test_parse_findings_formats(answer):
    findings = reviewer.parse_findings(answer)
    assert [f.title for f in findings] == [FINDINGS[0]["title"], FINDINGS[1]["title"]]


def test_parse_findings_skips_bad_entries_and_rejects_prose():
    assert len(reviewer.parse_findings('{"findings": [{"title": "no test"}, 3]}')) == 0
    with pytest.raises(ValueError):
        reviewer.parse_findings("I could not find any bugs.")
    with pytest.raises(ValueError):
        reviewer.parse_findings('"just a string"')


class FakeProvider:
    name, model = "fake", "fake-model"

    def __init__(self, answer):
        self.answer = answer
        self.prompts = []

    def complete(self, system, user):
        self.prompts.append((system, user))
        return self.answer


def test_generate_findings_uses_provider_and_caps(make_repo):
    repo, (base, head) = make_repo(BASE, HEAD)
    fake = FakeProvider(json.dumps({"findings": FINDINGS}))
    findings = reviewer.generate_findings(fake, repo, base, head, max_findings=2)
    assert len(findings) == 2
    system, user = fake.prompts[0]
    assert "must FAIL" in system and "shop.pricing" in user


def test_generate_findings_skips_changes_without_python(make_repo):
    repo, (base, head) = make_repo({"a.md": "1"}, {"a.md": "2"})
    fake = FakeProvider("{}")
    assert reviewer.generate_findings(fake, repo, base, head) == []
    assert fake.prompts == []
