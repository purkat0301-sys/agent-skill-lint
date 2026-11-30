# Changelog

## 0.2.0 - 2026-11-30

### Added
- Config file: `.skill-lint.toml`, or a `[tool.agent-skill-lint]` table in `pyproject.toml`, found by searching up from the current folder to the repo root. Supports `ignore`, `strict`, `exclude` globs, `[limits]` (`body-lines`, `body-tokens`, `description-min`, `description-max`, `compatibility-max`) and `[[per-path]]` ignores. Unknown keys or rule ids exit with code 2.
- `--config FILE` and `--no-config`.
- `.pre-commit-hooks.yaml` (hook id `agent-skill-lint`). File arguments are mapped to their enclosing skill folder; files outside any skill are skipped.
- 15 new tests (45 total).

### Changed
- Size and description-length messages now show the limit that was applied.
- New runtime dependency on Python 3.10 only: `tomli` (3.11+ uses the standard library `tomllib`).
- CI: GitHub Actions are pinned to commit SHAs, and third-party Python packages are installed with `constraints-ci.txt` (exact versions, regenerated with `uv pip compile`). No code change.

## 0.1.1 - 2026-11-29

### Changed
- W022 ("description does not say when to use the skill") now accepts "Before any/a/the …", "For any/every … task", "Read this first/before", "During any …", "After you …" and "Applies to …". On a private set of 73 real skills the warning count went from 37 to 34; the remaining hits are topic-only descriptions such as "X site playbook: …".

## 0.1.0 - 2026-11-29

### Added
- 21 rules for SKILL.md structure, frontmatter fields, body size, file references, secrets, home paths and duplicate names.
- Text, JSON and SARIF output; `--ignore`, `--strict`, `--fix`, `--init`, `--list-rules`.
- Composite GitHub Action (`action.yml`).
- Example skills (one valid, one intentionally broken) and 19 tests.
