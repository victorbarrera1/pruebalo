from pathlib import Path

import pytest

from pruebalo import prover
from pruebalo.models import Finding, Run, Verdict

from .sample_project import BASE, FINDINGS, HEAD


@pytest.fixture
def shop(make_repo):
    repo, (base, head) = make_repo(BASE, HEAD)
    return repo, base, head


def test_verify_sorts_real_bugs_from_noise(shop, tmp_path):
    repo, base, head = shop
    keep = tmp_path / "kept"
    seen = []
    review = prover.verify(
        [Finding.from_dict(f) for f in FINDINGS], repo, base, head, keep=keep, on_result=seen.append
    )
    verdicts = [r.verdict for r in review.results]
    assert verdicts == [
        Verdict.PROVEN,
        Verdict.NOT_REPRODUCED,
        Verdict.INVALID_TEST,
        Verdict.PROVEN_NEW_CODE,
        Verdict.PRE_EXISTING,
        Verdict.INVALID_TEST,
    ]
    assert len(seen) == 6
    assert review.results[0].head.exception == "AssertionError"
    assert review.results[0].base.outcome == "passed"
    assert review.results[2].head.exception == "ImportError"
    assert review.results[4].head.exception == "ValueError"
    assert "unconditionally" in review.results[5].reason
    kept = sorted(p.name for p in keep.iterdir())
    assert kept == [
        "test_pruebalo_bulk_discount_no_longer_applies_at_exactly_10.py",
        "test_pruebalo_orders_of_exactly_50_are_charged_shipping.py",
    ]
    assert review.results[0].kept_as.endswith("exactly_10.py")
    # The user's checkout is untouched.
    assert not (repo / prover.TEST_DIR).exists()


def test_verify_without_findings(shop):
    repo, base, head = shop
    review = prover.verify([], repo, base, head)
    assert review.results == [] and review.head == head


def test_timeout_on_head_that_passes_on_base(make_repo):
    repo, (base, head) = make_repo(
        {"loop.py": "def f():\n    return 1\n"},
        {"loop.py": "def f():\n    while True:\n        pass\n"},
    )
    finding = Finding("f hangs", "from loop import f\n\ndef test_f():\n    assert f() == 1\n")
    review = prover.verify([finding], repo, base, head, timeout=5)
    result = review.results[0]
    assert result.head.outcome == "timeout"
    assert result.verdict is Verdict.PROVEN
    assert "hangs" in result.reason


@pytest.mark.parametrize(
    ("head", "base", "verdict"),
    [
        (Run("passed"), None, Verdict.NOT_REPRODUCED),
        (Run("failed", "AssertionError"), Run("passed"), Verdict.PROVEN),
        (Run("error", "ImportError"), Run("passed"), Verdict.PROVEN),
        (Run("error", "SyntaxError"), Run("error", "SyntaxError"), Verdict.INVALID_TEST),
        (Run("timeout", "Timeout"), Run("timeout", "Timeout"), Verdict.INVALID_TEST),
        (Run("failed", "NameError"), Run("failed", "NameError"), Verdict.INVALID_TEST),
        (Run("failed", "AssertionError"), Run("error", "ImportError"), Verdict.PROVEN_NEW_CODE),
        (
            Run("failed", "ZeroDivisionError"),
            Run("failed", "AttributeError"),
            Verdict.PROVEN_NEW_CODE,
        ),
        (Run("failed", "ValueError"), Run("failed", "ValueError"), Verdict.PRE_EXISTING),
        (Run("failed", "ValueError"), Run("failed", "KeyError"), Verdict.INVALID_TEST),
        (Run("failed", "AssertionError"), None, Verdict.INVALID_TEST),
    ],
)
def test_classify(head, base, verdict):
    assert prover.classify(head, base)[0] is verdict


@pytest.mark.parametrize(
    ("source", "trivial"),
    [
        ("def test_a():\n    assert False\n", True),
        ("def test_a():\n    assert 0, 'no'\n", True),
        ("def test_a():\n    raise AssertionError('x')\n", True),
        ("import pytest\ndef test_a():\n    pytest.fail('x')\n", True),
        ("def test_a():\n    assert f() == 1\n", False),
        ("def helper():\n    assert False\n", False),
        ("def test_a(:\n", False),
    ],
)
def test_is_trivial(source, trivial):
    assert prover.is_trivial(source) is trivial


def test_parse_junit_without_report_is_an_error(tmp_path):
    run = prover.parse_junit(tmp_path / "missing.xml", 4, "ERROR: file not found\nOSError: x")
    assert run.outcome == "error"


def test_parse_junit_detects_missing_fixture(tmp_path):
    xml = tmp_path / "j.xml"
    xml.write_text(
        '<testsuites><testsuite><testcase name="t"><error message="failed on setup">'
        "fixture 'db' not found</error></testcase></testsuite></testsuites>"
    )
    run = prover.parse_junit(xml, 1, "")
    assert (run.outcome, run.exception) == ("error", "fixture")


def test_parse_junit_all_skipped(tmp_path):
    xml = tmp_path / "j.xml"
    xml.write_text(
        '<testsuites><testsuite><testcase name="t"><skipped message="s"/></testcase>'
        "</testsuite></testsuites>"
    )
    assert prover.parse_junit(xml, 0, "").exception == "Skipped"


def test_clean_env_drops_secrets(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-x")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp")
    monkeypatch.setenv("HARMLESS", "1")
    (tmp_path / "src").mkdir()
    env = prover._clean_env(tmp_path)
    assert "OPENAI_API_KEY" not in env and "GITHUB_TOKEN" not in env
    assert env["HARMLESS"] == "1"
    assert env["PYTHONPATH"].split(prover.os.pathsep)[0] == str(tmp_path / "src")


def test_find_python_prefers_explicit_and_falls_back(tmp_path):
    assert prover.find_python(tmp_path, "/usr/bin/python9") == "/usr/bin/python9"
    assert prover.find_python(tmp_path) == prover.sys.executable


def test_keep_test_avoids_overwriting(tmp_path):
    from pruebalo.models import Result

    result = Result(
        Finding("Same title!", "def test_x():\n    pass\n"), Verdict.PROVEN, Run("failed")
    )
    first = prover.keep_test(result, tmp_path)
    second = prover.keep_test(result, tmp_path)
    assert first.name == "test_pruebalo_same_title.py"
    assert second.name == "test_pruebalo_same_title_2.py"
    assert "Regression test kept by pruebalo" in Path(first).read_text()
