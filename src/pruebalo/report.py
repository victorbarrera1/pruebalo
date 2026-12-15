"""Render a review for the terminal, for a pull request comment, or as JSON."""

from __future__ import annotations

import json

import typer

from pruebalo import __version__
from pruebalo.models import Result, Review, Verdict

COMMENT_MARKER = "<!-- pruebalo -->"

LABELS = {
    Verdict.PROVEN: "PROVEN",
    Verdict.PROVEN_NEW_CODE: "PROVEN",
    Verdict.PRE_EXISTING: "BEFORE",
    Verdict.NOT_REPRODUCED: "DROPPED",
    Verdict.INVALID_TEST: "DROPPED",
}
COLORS = {
    Verdict.PROVEN: typer.colors.RED,
    Verdict.PROVEN_NEW_CODE: typer.colors.RED,
    Verdict.PRE_EXISTING: typer.colors.YELLOW,
    Verdict.NOT_REPRODUCED: typer.colors.BRIGHT_BLACK,
    Verdict.INVALID_TEST: typer.colors.BRIGHT_BLACK,
}
ORDER = [
    Verdict.PROVEN,
    Verdict.PROVEN_NEW_CODE,
    Verdict.PRE_EXISTING,
    Verdict.NOT_REPRODUCED,
    Verdict.INVALID_TEST,
]


def _sorted(review: Review) -> list[Result]:
    return sorted(review.results, key=lambda r: ORDER.index(r.verdict))


def summary(review: Review) -> str:
    proven = len(review.confirmed)
    before = len(review.by_verdict(Verdict.PRE_EXISTING))
    dropped = len(review.dropped)
    parts = [f"{proven} proven"]
    if before:
        parts.append(f"{before} already broken before this change")
    parts.append(f"{dropped} dropped as unproven")
    return " · ".join(parts)


def _failure_line(result: Result) -> str:
    for line in result.head.output.splitlines():
        if line.startswith("E "):
            return line[1:].strip()
    return ""


def _painter(color: bool):
    def paint(text: str, fg=None, bold: bool = False) -> str:
        return typer.style(text, fg=fg, bold=bold) if color else text

    return paint


def result_lines(result: Result, color: bool = True) -> list[str]:
    """The lines that describe one result in the terminal."""
    paint = _painter(color)
    f = result.finding
    label = paint(f"{LABELS[result.verdict]:<7}", COLORS[result.verdict], bold=True)
    if not result.verdict.reportable:
        grey = typer.colors.BRIGHT_BLACK
        return [f"{label} " + paint(f.title, grey), paint(f"        {result.reason}", grey)]
    tag = "  [new code]" if result.verdict is Verdict.PROVEN_NEW_CODE else ""
    lines = [f"{label} {f.title}{paint(tag, typer.colors.CYAN)}"]
    where = f"{f.location} · " if f.location else ""
    lines.append(paint(f"        {where}{result.reason}", typer.colors.BRIGHT_BLACK))
    failure = _failure_line(result)
    if failure and result.verdict.confirmed:
        lines.append(paint(f"        {failure}", typer.colors.RED))
    if result.kept_as:
        lines.append(paint(f"        kept as {result.kept_as}", typer.colors.GREEN))
    return lines


def terminal(review: Review, color: bool = True, show_dropped: bool = True) -> str:
    lines = []
    for result in _sorted(review):
        if result.verdict.reportable or show_dropped:
            lines += result_lines(result, color)
    lines.append("")
    lines.append(_painter(color)(summary(review), bold=True))
    return "\n".join(lines)


def _code(text: str, lang: str = "") -> str:
    fence = "````" if "```" in text else "```"
    return f"{fence}{lang}\n{text.rstrip()}\n{fence}"


def markdown(review: Review) -> str:
    confirmed = review.confirmed
    before = review.by_verdict(Verdict.PRE_EXISTING)
    dropped = review.dropped
    out = [COMMENT_MARKER]
    if confirmed:
        noun = "finding" if len(confirmed) == 1 else "findings"
        out.append(f"## 🧪 pruebalo: {len(confirmed)} {noun} proven by a failing test")
    else:
        out.append("## 🧪 pruebalo: no proven bugs in this change")
    out.append("")
    out.append(
        "Each finding below comes with a test that **fails on this change and passes on "
        f"`{review.base[:7]}`**, the commit it builds on. Findings that could not be proven "
        "this way were dropped."
    )
    for result in confirmed:
        f = result.finding
        new = " (new code)" if result.verdict is Verdict.PROVEN_NEW_CODE else ""
        out += ["", f"### {f.title}", ""]
        meta = [f"**{f.severity}**"]
        if f.location:
            meta.append(f"`{f.location}`")
        meta.append(result.reason + new)
        out.append(" · ".join(meta))
        if f.explanation:
            out += ["", f.explanation]
        out += ["", "<details><summary>Test that proves it</summary>", "", _code(f.test, "python")]
        if result.head.output:
            out += ["", "Output on this change:", "", _code(result.head.output)]
        out += ["", "</details>"]
    if before:
        out += ["", "### Already broken before this change", ""]
        for result in before:
            where = f" (`{result.finding.location}`)" if result.finding.location else ""
            out.append(f"- {result.finding.title}{where}: {result.reason}")
    if dropped:
        out += ["", f"<details><summary>{len(dropped)} unproven findings dropped</summary>", ""]
        for result in dropped:
            out.append(f"- {result.finding.title}: {result.reason}")
        out += ["", "</details>"]
    out += [
        "",
        f"<sub>pruebalo {__version__} · head `{review.head[:7]}` · "
        "[how it works](https://github.com/victorbarrera1/pruebalo#how-it-works)</sub>",
    ]
    return "\n".join(out) + "\n"


def as_json(review: Review) -> str:
    data = {
        "version": __version__,
        "base": review.base,
        "head": review.head,
        "summary": {
            "proven": len(review.confirmed),
            "pre_existing": len(review.by_verdict(Verdict.PRE_EXISTING)),
            "dropped": len(review.dropped),
        },
        "results": [r.to_dict() for r in _sorted(review)],
    }
    return json.dumps(data, indent=2, ensure_ascii=False)
