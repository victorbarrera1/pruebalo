import json

import httpx
import pytest
from typer.testing import CliRunner

from pruebalo import cli, github
from pruebalo.report import COMMENT_MARKER


def fake_api(comments, calls, status=200):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path, request))
        assert request.headers["Authorization"] == "Bearer t0k"
        if status != 200:
            return httpx.Response(status)
        if request.method == "GET":
            page = int(request.url.params["page"])
            return httpx.Response(200, json=comments[(page - 1) * 100 : page * 100])
        return httpx.Response(201, json={"id": 99})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_creates_comment_when_none_exists():
    calls = []
    client = fake_api([{"id": 1, "body": "nice PR"}], calls)
    result = github.upsert_comment("me/repo", 7, "## report", "t0k", client=client)
    assert result == "created"
    method, path, request = calls[-1]
    assert (method, path) == ("POST", "/repos/me/repo/issues/7/comments")
    assert json.loads(request.content)["body"].startswith(COMMENT_MARKER)


def test_updates_existing_comment_on_a_later_page():
    calls = []
    comments = [{"id": i, "body": "other"} for i in range(100)]
    comments.append({"id": 555, "body": f"{COMMENT_MARKER}\nold"})
    client = fake_api(comments, calls)
    result = github.upsert_comment("me/repo", 7, f"{COMMENT_MARKER}\nnew", "t0k", client=client)
    assert result == "updated"
    assert calls[-1][:2] == ("PATCH", "/repos/me/repo/issues/comments/555")
    assert [c[0] for c in calls] == ["GET", "GET", "PATCH"]


def test_permission_error_has_a_hint():
    client = fake_api([], [], status=403)
    with pytest.raises(github.GitHubError, match="pull-requests: write"):
        github.upsert_comment("me/repo", 7, "x", "t0k", client=client)


def test_pr_number_from_event(tmp_path):
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"pull_request": {"number": 42}}))
    assert github.pr_number(str(event)) == 42
    event.write_text(json.dumps({"ref": "refs/heads/main"}))
    with pytest.raises(github.GitHubError, match="not a pull request"):
        github.pr_number(str(event))


def test_comment_command(tmp_path, monkeypatch):
    report = tmp_path / "report.md"
    report.write_text(f"{COMMENT_MARKER}\nhello")
    seen = {}

    def fake_upsert(repository, number, body, token, api):
        seen.update(repository=repository, number=number, body=body, token=token, api=api)
        return "updated"

    monkeypatch.setattr(github, "upsert_comment", fake_upsert)
    monkeypatch.setenv("GITHUB_TOKEN", "t0k")
    monkeypatch.setenv("GITHUB_REPOSITORY", "me/repo")
    result = CliRunner().invoke(cli.app, ["comment", str(report), "--pr", "3"])
    assert result.exit_code == 0, result.output
    assert seen["number"] == 3 and seen["repository"] == "me/repo"
    assert "Comment updated on me/repo#3." in result.output


def test_comment_command_needs_a_token(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    result = CliRunner().invoke(cli.app, ["comment", str(tmp_path / "r.md"), "--pr", "1"])
    assert result.exit_code == 2
    assert "GITHUB_TOKEN" in result.output
