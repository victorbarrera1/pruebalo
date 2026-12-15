# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-15

### Added
- Differential proof: each finding's pytest test runs on the change and on its merge-base in temporary git worktrees; only tests that fail on the change and pass on the base are reported.
- Verdicts: proven, proven in new code, pre-existing, not reproduced and invalid test, with trivial tests (`assert False`, `pytest.fail`, constant asserts) rejected.
- `pruebalo review`: asks a model for findings with tests, then proves them.
- `pruebalo verify`: proves findings from any reviewer, from a file or stdin.
- `pruebalo demo`: a self-contained demo repo that runs without a model or key.
- `pruebalo comment`: one sticky pull request comment, edited on every push.
- Providers: Ollama (local, default), any OpenAI-compatible server, and Anthropic through its SDK.
- Text, Markdown and JSON reports; `--fail-on proven`; `--keep` to save proving tests as regression tests.
- Composite GitHub Action with a job summary, a PR comment and a `proven` output.

[Unreleased]: https://github.com/victorbarrera1/pruebalo/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/victorbarrera1/pruebalo/releases/tag/v0.1.0
