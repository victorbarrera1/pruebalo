# pruebalo 🧪

**AI code review that only reports bugs it can prove.**
Every finding comes with a pytest test. pruebalo runs that test on your change *and* on the commit it builds on, and keeps the finding only if the test **fails on the change and passes before it**. Hallucinations, nitpicks and bugs that were already there before your PR never reach the comment.

[![tests](https://github.com/victorbarrera1/pruebalo/actions/workflows/tests.yml/badge.svg)](https://github.com/victorbarrera1/pruebalo/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![models](https://img.shields.io/badge/models-local%20first-green)

![pruebalo proving two findings and dropping three in a demo repo](docs/demo.gif)

```bash
uvx --from git+https://github.com/victorbarrera1/pruebalo pruebalo demo
```

That runs the demo above on your machine in a few seconds: a real git repo, real pytest runs, no model and no API key. All you need is [uv](https://docs.astral.sh/uv/).

pruebalo is not on PyPI yet. To keep it installed, run `uv tool install git+https://github.com/victorbarrera1/pruebalo`; the commands below assume you did.

> *pruebalo* is Chilean Spanish for "try it", and *prueba* means both "test" and "proof".

## Why?

AI reviewers are noisy. In [Greptile's own measurements](https://greptile.com/blog/make-llms-shut-up), 79% of their bot's comments were nits and only 19% got addressed. A [CMU study of 3,100 practitioner write-ups](https://www.alphaxiv.org/abs/2607.07980.md) on code review in the AI era records a common refrain: agents now write code faster than people can review it, and AI reviewers can raise false alarms. Teams [try a dozen bots and keep one](https://www.indiehackers.com/post/we-ran-11-ai-pr-bots-and-kept-1-061e5ec680).

The fix most tools try is a better prompt or a filter. pruebalo asks for evidence instead:

- **Proof, not opinion.** A finding without a failing test is dropped. No test, no comment.
- **Differential.** The test must also *pass on the base*. If it fails there too, the bug is not your PR's fault, and pruebalo says so in a separate section instead of blaming you.
- **Cheats are rejected.** `assert False`, `pytest.fail()`, constant asserts and tests that can't import the code are thrown out before they run.
- **Local first.** Works with a model on your laptop through [Ollama](https://ollama.com). Bring your own key for OpenAI-compatible servers or Anthropic if you prefer.
- **Works with any reviewer.** `pruebalo verify` checks findings from another bot, a teammate or yourself. The model is optional.
- **Proven tests become regression tests.** `--keep tests/regressions` saves each proving test so the bug can't come back.

## How it works

```
your change (HEAD) ──┐
                     ├─ git merge-base ─▶ base
model or reviewer ───┘
        │
        ▼  one pytest test per finding
  ┌───────────────┬──────────────────┐
  │ run on HEAD   │ run on base      │   each in its own temporary git worktree,
  └───────┬───────┴────────┬─────────┘   with API keys stripped from the env
          ▼                ▼
                verdict
```

| Verdict | On your change | On the base | Shown as |
|---|---|---|---|
| **proven** | fails | passes | 🟥 a bug this change introduced |
| **proven, new code** | fails | can't import the name, because the code is new | 🟥 a bug in code this change added |
| **pre-existing** | fails | fails the same way | 🟨 "already broken before this change" |
| **not reproduced** | passes | — | dropped |
| **invalid test** | can't run, or fails unconditionally | — | dropped |

## Usage

### Review a branch with a model

```bash
# Local model (default): install Ollama, then
ollama pull qwen2.5-coder:7b
pruebalo review                     # reviews HEAD against main

# Or bring your own key
export ANTHROPIC_API_KEY=...        # or OPENAI_API_KEY (+ OPENAI_BASE_URL for OpenRouter, Groq, vLLM...)
uv tool install 'pruebalo[anthropic] @ git+https://github.com/victorbarrera1/pruebalo'
pruebalo review --model <model-name>
```

### Verify findings from anywhere

```bash
pruebalo verify findings.json         # or: other-tool | pruebalo verify -
```

A findings file is a JSON list (or `{"findings": [...]}`) where each item has a `title` and a `test`:

```json
[
  {
    "title": "Bulk discount no longer applies at exactly 10 units",
    "file": "shop/pricing.py",
    "line": 14,
    "severity": "high",
    "explanation": "The comparison changed from >= to >.",
    "test": "from shop.pricing import bulk_price\n\ndef test_ten_units():\n    assert bulk_price(2.0, 10) == 18.0\n"
  }
]
```

### Useful options

| Option | What it does |
|---|---|
| `--base main` | Branch or commit the change builds on. Default: `origin/HEAD`, then `main` or `master`. |
| `--format text\|markdown\|json`, `-o FILE` | Output for people, for a PR comment, or for scripts. |
| `--markdown-out FILE` | Also write the PR comment while printing another format. |
| `--fail-on proven` | Exit with code 1 when a bug is proven, to block a merge. |
| `--keep DIR` | Save the tests of proven findings as regression tests. |
| `--python PATH` | Interpreter for your tests. Default: the repo's `.venv`, else the current one. |
| `--timeout 60` | Seconds allowed for each test run. |

Exit codes: `0` done, `1` a bug was proven with `--fail-on proven`, `2` usage or setup error.

## GitHub Action

pruebalo posts **one** comment on the pull request and edits it on every push, so the thread never fills up.

```yaml
# .github/workflows/pruebalo.yml
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }       # the base commit must be there
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install -e . pytest   # your project and its test deps
      - uses: victorbarrera1/pruebalo@v0.1.0
        with:
          provider: anthropic
          model: ${{ vars.PRUEBALO_MODEL }}
          fail-on: never               # or proven
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```

Inputs: `provider`, `model`, `findings` (verify a file instead of calling a model), `base`, `max-findings`, `timeout`, `fail-on`, `comment`. Output: `proven`, `report`. The full example is in [examples/pruebalo.yml](examples/pruebalo.yml).

## Configuration

| Variable | Used for |
|---|---|
| `PRUEBALO_MODEL` | Model name, instead of `--model`. Required for `openai` and `anthropic`. |
| `OLLAMA_HOST` | Ollama server. Default `http://localhost:11434`, model `qwen2.5-coder:7b`. |
| `OPENAI_API_KEY`, `OPENAI_BASE_URL` | Any OpenAI-compatible server: OpenAI, OpenRouter, Groq, Together, LM Studio, llama.cpp, vLLM. |
| `ANTHROPIC_API_KEY` | Claude models, with `pip install 'pruebalo[anthropic] @ git+https://github.com/victorbarrera1/pruebalo'`. |
| `GITHUB_TOKEN` | Posting the PR comment with `pruebalo comment`. |

With `--provider auto` (the default), pruebalo uses Anthropic if its key is set, then an OpenAI-compatible server, then Ollama.

## Limits, honestly

- **Python and pytest only** for now. The prover is small (`src/pruebalo/prover.py`), so other runners are welcome.
- **It runs code a model wrote.** Tests run in throwaway worktrees and without API keys in the environment, but that is not a sandbox. Run it in CI or a container, as you would any PR's tests.
- **It can only prove what a test can show.** Design problems, naming and missing docs are out of scope by design. Use a human for those.
- **A proven bug can still be intended behaviour.** The comment shows the test, so you decide in one read.

## Prior art

[pr-review-skills](https://www.flowhunt.io/blog/ai-code-review-false-positives/) asks an agent to write a failing test before it reports a finding. pruebalo adds the run on the base commit, which separates bugs your change introduced from bugs that were already there, and it works as a standalone CLI and Action with local models. [PR-Agent](https://github.com/qodo-ai/pr-agent) and most review bots comment without running anything.

## Contributing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Setup:

```bash
git clone https://github.com/victorbarrera1/pruebalo && cd pruebalo
uv run --group dev pytest -q
```

## License

[MIT](LICENSE) © 2026 Víctor Barrera
