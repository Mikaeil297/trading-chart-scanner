# Contributing to trading-chart-scanner

Thanks for wanting to improve the skill! Contributions of every size are welcome — new strategies, new sets
of rules, bug fixes, docs, translations, or tests.

## Quick guide

1. **Open an issue first** for anything bigger than a typo (bug report or feature request templates are provided).
2. Fork the repo and create a branch: `git checkout -b feature/my-idea`.
3. Keep the code **standard-library Python** where possible (only `Pillow` for chart drawing is allowed by default).
4. Every script must keep working from the `scripts/` folder with relative paths; do not hard-code machine paths.
5. Add or update **unit tests** for logic changes (`python3 -m unittest discover -s tests -v`).
6. Update docs: `SKILL.md` / `references/*.md` / `README.md` when behaviour changes.
7. Write everything in **English** (the skill itself is English).
8. Open a pull request using the template and describe: what, why, how you tested it.

## What makes a great contribution here

| Area | Ideas |
|---|---|
| Strategies | Add a well-known setup to `strategies.py` (+ entry in `references/strategies.md`) or an example JSON to `strategies/`. |
| Analysis | New indicator/pattern helpers in `extras.py` / `patterns.py`, new market data source in `marketdata.py`. |
| Agents | Better challenge rules in `agents.py` (with a test that shows the improvement). |
| Risk | Portfolio or execution improvements in `capital.py` / `portfolio.py` / `risk_engine.py`. |
| Docs | Clearer explanations, diagrams, more examples in `references/`. |

## Code style

- Python 3.10+, 4 spaces, type hints where they help readability.
- CLI scripts: `argparse`, `--json` output for machine-readable results, clear exit codes.
- No secrets, no account numbers, no private data in commits (see `SECURITY.md`).

## Reporting bugs

Use the bug report template and include: command run, expected vs actual output, Python version, OS and a
minimal sample (a small CSV or the first lines of JSON) if possible.

## Code of conduct

By participating you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).
