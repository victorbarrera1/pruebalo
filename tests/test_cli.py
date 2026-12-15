import json

import pytest
from typer.testing import CliRunner

from pruebalo import __version__, cli
from tests.sample_project import BASE, FINDINGS, HEAD

runner = CliRunner()


@pytest.fixture
def shop(make_repo, tmp_path):
    repo, shas = make_repo(BASE, HEAD)
    findings = tmp_path / "findings.json"
    findings.write_text(json.dumps({"findings": FINDINGS}))
    return repo, shas[0], findings


def verify(repo, base, *args):
    return runner.invoke(cli.app, ["verify", *args, "--base", base, "--repo", str(repo)])


def test_version():
    result = runner.invoke(cli.app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_verify_text_lists_every_verdict(shop):
    repo, base, findings = shop
    result = verify(repo, base, str(findings))
    assert result.exit_code == 0, result.output
    assert "2 proven · 1 already broken before this change · 3 dropped" in result.output
    assert "Bulk discount no longer applies at exactly 10 units" in result.output


def test_verify_json_and_fail_on_proven(shop, tmp_path):
    repo, base, findings = shop
    out = tmp_path / "report.json"
    result = verify(repo, base, str(findings), "-f", "json", "-o", str(out), "--fail-on", "proven")
    assert result.exit_code == 1
    report = json.loads(out.read_text())
    assert report["summary"] == {"proven": 2, "pre_existing": 1, "dropped": 3}


def test_verify_markdown_and_keep(shop, tmp_path):
    repo, base, findings = shop
    kept = tmp_path / "regressions"
    result = verify(repo, base, str(findings), "-f", "markdown", "--keep", str(kept))
    assert result.exit_code == 0, result.output
    assert "<!-- pruebalo -->" in result.output
    assert len(list(kept.glob("test_pruebalo_*.py"))) == 2


def test_verify_markdown_out_next_to_json(shop, tmp_path):
    repo, base, findings = shop
    md = tmp_path / "comment.md"
    result = verify(repo, base, str(findings), "-f", "json", "--markdown-out", str(md))
    assert result.exit_code == 0, result.output
    assert md.read_text().startswith("<!-- pruebalo -->")
    assert '"proven": 2' in result.output


def test_verify_reads_stdin(shop):
    repo, base, _ = shop
    result = runner.invoke(
        cli.app,
        ["verify", "-", "--base", base, "--repo", str(repo), "-f", "json"],
        input=json.dumps(FINDINGS[:1]),
    )
    assert result.exit_code == 0, result.output
    assert '"proven": 1' in result.output


def test_verify_bad_file_exits_2(shop, tmp_path):
    repo, base, _ = shop
    bad = tmp_path / "bad.json"
    bad.write_text("not json at all")
    assert verify(repo, base, str(bad)).exit_code == 2
    assert verify(repo, base, str(tmp_path / "missing.json")).exit_code == 2


def test_verify_outside_git_exits_2(tmp_path):
    findings = tmp_path / "f.json"
    findings.write_text("[]")
    result = runner.invoke(cli.app, ["verify", str(findings), "--repo", str(tmp_path)])
    assert result.exit_code == 2


class FakeProvider:
    name = "fake"
    model = "fake-model"

    def complete(self, system: str, user: str) -> str:
        assert "shop/pricing.py" in user
        return json.dumps({"findings": FINDINGS[:2]})


def test_review_uses_the_provider_and_proves(shop, tmp_path, monkeypatch):
    repo, base, _ = shop
    monkeypatch.setattr(cli, "get_provider", lambda name, model: FakeProvider())
    saved = tmp_path / "raw.json"
    result = runner.invoke(
        cli.app,
        ["review", "--base", base, "--repo", str(repo), "--save-findings", str(saved)],
    )
    assert result.exit_code == 0, result.output
    assert "1 proven" in result.output
    assert len(json.loads(saved.read_text())["findings"]) == 2


def test_review_provider_error_exits_2(shop, monkeypatch):
    repo, base, _ = shop

    def boom(name, model):
        raise cli.ProviderError("no model configured")

    monkeypatch.setattr(cli, "get_provider", boom)
    result = runner.invoke(cli.app, ["review", "--base", base, "--repo", str(repo)])
    assert result.exit_code == 2
    assert "no model configured" in result.output


def test_demo_runs_without_a_model():
    result = runner.invoke(cli.app, ["demo"])
    assert result.exit_code == 0, result.output
    assert "2 proven · 1 already broken before this change · 3 dropped" in result.output


def test_demo_keeps_the_repo_when_asked(tmp_path):
    target = tmp_path / "shop"
    result = runner.invoke(cli.app, ["demo", "--path", str(target)])
    assert result.exit_code == 0, result.output
    assert (target / "findings.json").exists()
    assert (target / "shop" / "pricing.py").exists()
    again = runner.invoke(cli.app, ["demo", "--path", str(target)])
    assert again.exit_code == 2
