# Contributing

1. `pip install -e '.[dev]'`
2. Add or change a rule in `src/agent_skill_lint/rules.py` and add its id to `RULES`.
3. Add a test in `tests/`.
4. `pytest` must pass.

## Dependency pins

CI installs third-party packages with `constraints-ci.txt` and uses GitHub Actions pinned to commit SHAs. To refresh the pins, run `uv pip compile pyproject.toml --extra dev --universal --python-version 3.10 -o constraints-ci.txt`, run the tests, and open a pull request.
