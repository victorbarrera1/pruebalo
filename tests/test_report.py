import json

import pytest

from pruebalo import report
from pruebalo.models import Finding, Result, Review, Run, Verdict


@pytest.fixture
def review():
    r = Review(base="a" * 40, head="b" * 40)
    r.results = [
        Result(Finding("Noise", "t"), Verdict.NOT_REPRODUCED, Run("passed"), reason="passes"),
        Result(
            Finding("Real bug", "def test_x():\n    assert f() == 1\n", "m.py", 3, "high", "Why."),
            Verdict.PROVEN,
            Run("failed", "AssertionError", "E   assert 2 == 1"),
            Run("passed"),
            "fails (AssertionError) on this change and passes on the base",
            kept_as="tests/test_pruebalo_real_bug.py",
        ),
        Result(Finding("Old bug", "t", "n.py"), Verdict.PRE_EXISTING, Run("failed"), reason="same"),
        Result(Finding("New", "t"), Verdict.PROVEN_NEW_CODE, Run("failed"), reason="new"),
    ]
    return r


def test_summary(review):
    assert report.summary(review) == (
        "2 proven · 1 already broken before this change · 1 dropped as unproven"
    )


def test_terminal_orders_by_verdict_and_hides_dropped(review):
    text = report.terminal(review, color=False)
    lines = text.splitlines()
    assert lines[0] == "PROVEN  Real bug"
    assert "m.py:3 · fails" in lines[1]
    assert "assert 2 == 1" in lines[2]
    assert "kept as tests/test_pruebalo_real_bug.py" in text
    assert "PROVEN  New  [new code]" in text
    assert "DROPPED Noise\n        passes" in text
    assert "Noise" not in report.terminal(review, color=False, show_dropped=False)
    assert "\x1b[" in report.terminal(review, color=True)


def test_markdown(review):
    md = report.markdown(review)
    assert md.startswith(report.COMMENT_MARKER)
    assert "2 findings proven by a failing test" in md
    assert "passes on `aaaaaaa`" in md
    assert "### Real bug" in md and "**high** · `m.py:3`" in md
    assert "```python\ndef test_x():" in md
    assert "### Already broken before this change" in md
    assert "1 unproven findings dropped" in md


def test_markdown_without_findings():
    md = report.markdown(Review(base="a" * 40, head="b" * 40))
    assert "no proven bugs" in md


def test_markdown_escapes_fences():
    r = Review(base="a" * 40, head="b" * 40)
    r.results = [
        Result(Finding("F", "x = '```'\n"), Verdict.PROVEN, Run("failed"), Run("passed"), "why")
    ]
    assert "````python" in report.markdown(r)


def test_json(review):
    data = json.loads(report.as_json(review))
    assert data["summary"] == {"proven": 2, "pre_existing": 1, "dropped": 1}
    assert data["results"][0]["verdict"] == "proven"
    assert data["results"][0]["kept_as"].endswith("real_bug.py")
    assert data["results"][-1]["base"] is None
