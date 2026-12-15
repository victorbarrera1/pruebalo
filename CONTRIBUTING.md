# Contributing to pruebalo

Thanks for helping. pruebalo's promise is simple: never report a bug it can't prove. Every change should keep that promise.

## Getting started

```bash
git clone https://github.com/victorbarrera1/pruebalo && cd pruebalo
uv run --group dev pytest -q              # run the tests
uv run --group dev ruff check src tests   # lint
uv run --group dev ruff format src tests  # format
uv run pruebalo demo                      # see it work end to end
```

No model or API key is needed for development: the tests use fake providers and real git and pytest runs.

## Branches

We use git flow:

- `main` holds released versions, each with a `vX.Y.Z` tag.
- `develop` is where the next version comes together.
- Work happens on `feature/<short-name>` branches cut from `develop`, and fixes for a release on `hotfix/<name>` from `main`.
- Pull requests target `develop`.

## Commits

Small commits, one topic each, in the form `type(scope): description`, for example `fix(prover): detect timeouts on Windows`. Types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `ci`. Each commit should pass the tests.

## What makes a good pull request

- A test that fails without your change and passes with it. Yes, we review our own code the way pruebalo does.
- Docs and `CHANGELOG.md` updated under *Unreleased* when behaviour changes.
- No new required dependency without a reason in the PR description. Model SDKs stay optional extras.

## Good first areas

- Runners besides pytest (`unittest`, `jest`, `go test`): see `src/pruebalo/prover.py`.
- New providers in `src/pruebalo/providers.py`.
- Better prompts in `src/pruebalo/reviewer.py`, measured on real pull requests.

## Reporting a security problem

pruebalo runs tests that a model wrote. If you find a way for a finding to escape its worktree or read secrets, please open a private security advisory on GitHub instead of a public issue.

## Code of conduct

Be kind and assume good intent. Harassment of any kind isn't welcome.
