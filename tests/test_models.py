import pytest

from pruebalo.models import Finding, Verdict


def test_finding_from_dict_normalizes_fields():
    f = Finding.from_dict(
        {
            "title": " Off by one ",
            "test": "def test_x(): assert 1",
            "line": "12",
            "severity": "HIGH",
            "file": "a.py",
        }
    )
    assert f.title == "Off by one"
    assert f.line == 12
    assert f.severity == "high"
    assert f.location == "a.py:12"
    assert f.test.endswith("\n")


def test_finding_accepts_test_code_alias_and_bad_values():
    f = Finding.from_dict({"title": "t", "test_code": "x", "line": "n/a", "severity": "blocker"})
    assert f.test == "x\n"
    assert f.line is None
    assert f.severity == "medium"
    assert f.location == ""


@pytest.mark.parametrize("data", [{}, {"title": "only title"}, {"test": "only test"}, "text"])
def test_finding_requires_title_and_test(data):
    with pytest.raises(ValueError):
        Finding.from_dict(data)


def test_verdict_groups():
    assert Verdict.PROVEN.confirmed and Verdict.PROVEN_NEW_CODE.confirmed
    assert not Verdict.PRE_EXISTING.confirmed and Verdict.PRE_EXISTING.reportable
    assert not Verdict.NOT_REPRODUCED.reportable and not Verdict.INVALID_TEST.reportable
