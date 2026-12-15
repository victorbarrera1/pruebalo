"""Command line interface: ``pruebalo review``, ``verify`` and ``comment``."""

from __future__ import annotations

import os
import sys
from enum import Enum
from pathlib import Path
from typing import Annotated

import typer

from pruebalo import __version__, demo, github, gitops, prover, report, reviewer
from pruebalo.models import Finding, Result, Review
from pruebalo.providers import ProviderError, get_provider

app = typer.Typer(
    help="AI code review that only reports what it can prove with a failing test.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode=None,
)


class Format(str, Enum):
    text = "text"
    markdown = "markdown"
    json = "json"


class FailOn(str, Enum):
    proven = "proven"
    never = "never"


def _version(value: bool) -> None:
    if value:
        typer.echo(f"pruebalo {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Show the version.")
    ] = False,
) -> None:
    """AI code review that only reports what it can prove with a failing test."""


Base = Annotated[
    str | None,
    typer.Option(
        "--base",
        "-b",
        help="Branch or commit the change builds on. [default: origin/HEAD, then main or master]",
    ),
]
Head = Annotated[str, typer.Option("--head", help="Commit with the change.")]
Repo = Annotated[Path, typer.Option("--repo", help="Path inside the git repository.")]
Python = Annotated[
    str | None,
    typer.Option("--python", help="Interpreter that runs the tests. [default: .venv or current]"),
]
Timeout = Annotated[float, typer.Option("--timeout", help="Seconds allowed per test run.")]
Keep = Annotated[
    Path | None,
    typer.Option("--keep", help="Save the tests of proven findings in this folder."),
]
Fmt = Annotated[Format, typer.Option("--format", "-f", help="Output format.")]
Output = Annotated[Path | None, typer.Option("--output", "-o", help="Write the report here.")]
MarkdownOut = Annotated[
    Path | None,
    typer.Option("--markdown-out", help="Also write the PR comment (Markdown) to this file."),
]
Fail = Annotated[
    FailOn, typer.Option("--fail-on", help="Exit with code 1 when a finding is proven.")
]
Dropped = Annotated[
    bool,
    typer.Option("--show-dropped/--hide-dropped", help="List the findings that were dropped."),
]


def _err(message: str, fg=None) -> None:
    typer.secho(message, err=True, fg=fg)


def _fail(message: str) -> None:
    _err(f"error: {message}", typer.colors.RED)
    raise typer.Exit(2)


def _run(
    findings: list[Finding],
    base: str | None,
    head: str,
    python: str | None,
    timeout: float,
    keep: Path | None,
    fmt: Format,
    output: Path | None,
    fail_on: FailOn,
    show_dropped: bool,
    root: Path,
    markdown_out: Path | None = None,
) -> None:
    live = fmt is Format.text and output is None
    color = sys.stdout.isatty()

    def on_result(result: Result) -> None:
        if live and (show_dropped or result.verdict.reportable):
            typer.echo("\n".join(report.result_lines(result, color)))

    if findings:
        noun = "finding" if len(findings) == 1 else "findings"
        _err(f"Proving {len(findings)} {noun}: each test must fail on {head} and pass on {base}…")
    try:
        review = prover.verify(
            findings, root, base, head, python, timeout, keep, on_result=on_result
        )
    except gitops.GitError as exc:
        _fail(str(exc))
    _emit(review, fmt, output, show_dropped, color, live)
    if markdown_out:
        markdown_out.write_text(report.markdown(review) + "\n", encoding="utf-8")
    if fail_on is FailOn.proven and review.confirmed:
        raise typer.Exit(1)


def _emit(
    review: Review, fmt: Format, output: Path | None, show_dropped: bool, color: bool, live: bool
) -> None:
    if fmt is Format.markdown:
        text = report.markdown(review)
    elif fmt is Format.json:
        text = report.as_json(review)
    elif live:
        typer.echo("")
        typer.echo(
            typer.style(report.summary(review), bold=True) if color else report.summary(review)
        )
        return
    else:
        text = report.terminal(review, color=False, show_dropped=show_dropped)
    if output:
        output.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        _err(f"Report written to {output}")
    else:
        typer.echo(text)


def _root_and_base(repo: Path, base: str | None) -> tuple[Path, str]:
    try:
        root = gitops.repo_root(repo)
    except gitops.GitError:
        _fail(f"{repo} is not inside a git repository")
    return root, base or gitops.default_base(root)


@app.command()
def review(
    base: Base = None,
    head: Head = "HEAD",
    provider: Annotated[
        str, typer.Option("--provider", "-p", help="ollama, openai, anthropic or auto.")
    ] = "auto",
    model: Annotated[str | None, typer.Option("--model", "-m", help="Model name.")] = None,
    max_findings: Annotated[
        int, typer.Option("--max-findings", "-n", min=1, help="Most findings to ask for.")
    ] = 5,
    save_findings: Annotated[
        Path | None,
        typer.Option("--save-findings", help="Also save the model's raw findings as JSON."),
    ] = None,
    python: Python = None,
    timeout: Timeout = prover.DEFAULT_TIMEOUT,
    keep: Keep = None,
    fmt: Fmt = Format.text,
    output: Output = None,
    markdown_out: MarkdownOut = None,
    fail_on: Fail = FailOn.never,
    show_dropped: Dropped = True,
    repo: Repo = Path("."),
) -> None:
    """Ask a model to review a change, then keep only the findings its tests prove."""
    root, base = _root_and_base(repo, base)
    try:
        llm = get_provider(provider, model)
        _err(f"Reviewing {base}..{head} with {llm.name} ({llm.model})…")
        findings = reviewer.generate_findings(llm, root, base, head, max_findings)
    except (ProviderError, ValueError, gitops.GitError) as exc:
        _fail(str(exc))
    if save_findings:
        import json
        from dataclasses import asdict

        save_findings.write_text(
            json.dumps({"findings": [asdict(f) for f in findings]}, indent=2), encoding="utf-8"
        )
    if not findings:
        _err("The model reported no findings.")
    _run(
        findings,
        base,
        head,
        python,
        timeout,
        keep,
        fmt,
        output,
        fail_on,
        show_dropped,
        root,
        markdown_out,
    )


@app.command()
def verify(
    findings_file: Annotated[
        str, typer.Argument(metavar="FINDINGS", help="JSON file with findings, or - for stdin.")
    ],
    base: Base = None,
    head: Head = "HEAD",
    python: Python = None,
    timeout: Timeout = prover.DEFAULT_TIMEOUT,
    keep: Keep = None,
    fmt: Fmt = Format.text,
    output: Output = None,
    markdown_out: MarkdownOut = None,
    fail_on: Fail = FailOn.never,
    show_dropped: Dropped = True,
    repo: Repo = Path("."),
) -> None:
    """Prove findings that come from any reviewer, human or bot."""
    root, base = _root_and_base(repo, base)
    try:
        text = sys.stdin.read() if findings_file == "-" else Path(findings_file).read_text("utf-8")
        findings = reviewer.parse_findings(text)
    except (OSError, ValueError) as exc:
        _fail(f"could not read findings: {exc}")
    _run(
        findings,
        base,
        head,
        python,
        timeout,
        keep,
        fmt,
        output,
        fail_on,
        show_dropped,
        root,
        markdown_out,
    )


@app.command(name="demo")
def run_demo(
    path: Annotated[
        Path | None,
        typer.Option("--path", help="Build the demo repo here and keep it. [default: temp dir]"),
    ] = None,
) -> None:
    """Try pruebalo in seconds: no model and no key, just git and pytest."""
    import shutil
    import tempfile

    if path and path.exists() and any(path.iterdir()):
        _fail(f"{path} is not empty")
    target = path or Path(tempfile.mkdtemp(prefix="pruebalo-demo-"))
    try:
        demo.build(target)
        where = target if path else "a temp folder"
        _err(f"Built a demo shop repo in {where}: branch bulk-pricing, 6 findings to check.")
        _run(
            [Finding.from_dict(f) for f in demo.FINDINGS],
            "main",
            "HEAD",
            None,
            prover.DEFAULT_TIMEOUT,
            None,
            Format.text,
            None,
            FailOn.never,
            True,
            target,
        )
    finally:
        if path is None:
            shutil.rmtree(target, ignore_errors=True)
    if path:
        _err(f"Try it yourself: cd {path} && pruebalo verify findings.json")


@app.command()
def comment(
    report_file: Annotated[
        Path, typer.Argument(metavar="REPORT", help="Markdown report from --format markdown.")
    ],
    pr: Annotated[
        int | None, typer.Option("--pr", help="Pull request number (read from the event if unset).")
    ] = None,
    repository: Annotated[
        str | None, typer.Option("--repository", envvar="GITHUB_REPOSITORY", help="owner/name.")
    ] = None,
) -> None:
    """Post the Markdown report as one PR comment, edited in place on every push."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        _fail("set GITHUB_TOKEN to post the comment")
    if not repository:
        _fail("set GITHUB_REPOSITORY or pass --repository owner/name")
    try:
        body = report_file.read_text("utf-8")
        number = pr or github.pr_number()
        api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
        action = github.upsert_comment(repository, number, body, token, api)
    except (OSError, ValueError, github.GitHubError) as exc:
        _fail(str(exc))
    _err(f"Comment {action} on {repository}#{number}.")
