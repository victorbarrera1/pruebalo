"""Data types shared by the reviewer, the prover and the reports."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum

SEVERITIES = ("high", "medium", "low")


class Verdict(str, Enum):
    """What running a finding's test on both sides of the change showed."""

    PROVEN = "proven"
    """Fails on the change and passes on the base: the change introduced it."""

    PROVEN_NEW_CODE = "proven-new-code"
    """Fails on the change; the code it tests does not exist on the base yet."""

    PRE_EXISTING = "pre-existing"
    """Fails the same way on both sides: a real bug, but not this change's fault."""

    NOT_REPRODUCED = "not-reproduced"
    """The test passes on the change, so the claimed bug is not there."""

    INVALID_TEST = "invalid-test"
    """The test could not run (syntax, imports, fixtures) or proves nothing."""

    @property
    def confirmed(self) -> bool:
        return self in (Verdict.PROVEN, Verdict.PROVEN_NEW_CODE)

    @property
    def reportable(self) -> bool:
        return self.confirmed or self is Verdict.PRE_EXISTING


@dataclass
class Finding:
    """A claim about a bug, plus the pytest test that should demonstrate it."""

    title: str
    test: str
    file: str = ""
    line: int | None = None
    severity: str = "medium"
    explanation: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> Finding:
        if not isinstance(data, dict):
            raise ValueError("each finding must be a JSON object")
        title = str(data.get("title") or "").strip()
        test = str(data.get("test") or data.get("test_code") or "").strip()
        if not title or not test:
            raise ValueError("a finding needs at least a 'title' and a 'test'")
        severity = str(data.get("severity") or "medium").lower()
        if severity not in SEVERITIES:
            severity = "medium"
        line = data.get("line")
        try:
            line = int(line) if line not in (None, "") else None
        except (TypeError, ValueError):
            line = None
        return cls(
            title=title,
            test=test + "\n",
            file=str(data.get("file") or ""),
            line=line,
            severity=severity,
            explanation=str(data.get("explanation") or "").strip(),
        )

    @property
    def location(self) -> str:
        if not self.file:
            return ""
        return f"{self.file}:{self.line}" if self.line else self.file


@dataclass
class Run:
    """Outcome of running one test file on one revision."""

    outcome: str
    """One of: passed, failed, error, timeout."""

    exception: str = ""
    """Exception class name of the first failure, when it can be found."""

    output: str = ""
    """Short excerpt of pytest's output, for the report."""


@dataclass
class Result:
    finding: Finding
    verdict: Verdict
    head: Run
    base: Run | None = None
    reason: str = ""
    kept_as: str = ""

    def to_dict(self) -> dict:
        data = {
            "verdict": self.verdict.value,
            "reason": self.reason,
            "finding": asdict(self.finding),
            "head": asdict(self.head),
            "base": asdict(self.base) if self.base else None,
        }
        if self.kept_as:
            data["kept_as"] = self.kept_as
        return data


@dataclass
class Review:
    base: str
    head: str
    results: list[Result] = field(default_factory=list)

    def by_verdict(self, *verdicts: Verdict) -> list[Result]:
        return [r for r in self.results if r.verdict in verdicts]

    @property
    def confirmed(self) -> list[Result]:
        return [r for r in self.results if r.verdict.confirmed]

    @property
    def dropped(self) -> list[Result]:
        return self.by_verdict(Verdict.NOT_REPRODUCED, Verdict.INVALID_TEST)
