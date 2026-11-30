import subprocess
import sys
from pathlib import Path

import pytest

from agent_skill_lint import lint_paths
from agent_skill_lint.cli import main
from agent_skill_lint.config import ConfigError, find_config, load_config, parse_config
from agent_skill_lint.rules import RULES

GOOD = """---
name: {name}
description: Extract tables from text-layer PDFs into CSV. Use when the user asks to pull tables out of a PDF.
---

# Tables

Plain body.
"""


def skill(root: Path, rel: str, text: str | None = None) -> Path:
    d = root / rel
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(text or GOOD.format(name=d.name), encoding="utf-8")
    return d


def rules(fs):
    return sorted({f.rule for f in fs})


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_limits_override_defaults(tmp_path):
    body = GOOD.format(name="big") + "line\n" * 600
    skill(tmp_path, "big", body)
    assert rules(lint_paths([tmp_path])) == ["W040"]
    cfg = parse_config({"limits": {"body-lines": 800}}, base_dir=tmp_path)
    assert lint_paths([tmp_path], config=cfg) == []
    cfg = parse_config({"limits": {"body-lines": 100, "description-min": 200}}, base_dir=tmp_path)
    fs = lint_paths([tmp_path], config=cfg)
    assert rules(fs) == ["W023", "W040"]
    assert any("limit 100" in f.message for f in fs)


def test_exclude_and_per_path_ignore(tmp_path):
    skill(tmp_path, "vendor/third-party", GOOD.format(name="Wrong_Name"))
    skill(tmp_path, "legacy/old", GOOD.format(name="old").replace("Use when the user asks to pull tables out of a PDF.", "Old notes about tables."))
    skill(tmp_path, "skills/new", GOOD.format(name="new").replace("Use when the user asks to pull tables out of a PDF.", "New notes about tables."))
    assert rules(lint_paths([tmp_path])) == ["E011", "E012", "W022"]
    cfg = parse_config({"exclude": ["vendor/**"], "per-path": [{"paths": ["legacy/*"], "ignore": ["W022"]}]},
                       base_dir=tmp_path)
    fs = lint_paths([tmp_path], config=cfg)
    assert [(f.rule, Path(f.path).parent.name) for f in fs] == [("W022", "new")]


def test_global_ignore_in_config(tmp_path):
    skill(tmp_path, "a", GOOD.format(name="a").replace("Use when the user asks to pull tables out of a PDF.", "Tables."))
    cfg = parse_config({"ignore": ["W022", "W023"]}, base_dir=tmp_path)
    assert lint_paths([tmp_path], config=cfg) == []


@pytest.mark.parametrize("data, msg", [
    ({"ignroe": ["W022"]}, "unknown key"),
    ({"limits": {"body-line": 5}}, "unknown [limits] key"),
    ({"limits": {"body-lines": -1}}, "non-negative"),
    ({"limits": {"body-lines": True}}, "non-negative"),
    ({"strict": "yes"}, "true or false"),
    ({"ignore": [1]}, "list of strings"),
    ({"per-path": [{"paths": ["x"]}]}, "needs both"),
    ({"ignore": ["W999"]}, "unknown rule id"),
])
def test_invalid_config_is_rejected(data, msg):
    with pytest.raises(ConfigError, match=msg.replace("[", r"\[")):
        parse_config(data, known_rules=set(RULES))


def test_find_config_prefers_dotfile_and_reads_pyproject(tmp_path):
    (tmp_path / ".git").mkdir()
    sub = tmp_path / "skills" / "a"
    sub.mkdir(parents=True)
    assert find_config(sub) is None
    write(tmp_path / "pyproject.toml", '[project]\nname = "x"\n')
    assert find_config(sub) is None  # no [tool.agent-skill-lint] table
    write(tmp_path / "pyproject.toml", '[tool.agent-skill-lint]\nstrict = true\n')
    assert find_config(sub) == (tmp_path / "pyproject.toml").resolve()
    assert load_config(tmp_path / "pyproject.toml").strict is True
    write(tmp_path / ".skill-lint.toml", "strict = false\n")
    assert find_config(sub) == (tmp_path / ".skill-lint.toml").resolve()


def test_find_config_stops_at_repo_root(tmp_path):
    write(tmp_path / ".skill-lint.toml", "strict = true\n")
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    assert find_config(repo) is None


def test_invalid_toml_reports_path(tmp_path):
    p = write(tmp_path / ".skill-lint.toml", "ignore = [\n")
    with pytest.raises(ConfigError, match="invalid TOML"):
        load_config(p)


def test_cli_uses_config_strict_and_exit_2_on_bad_config(tmp_path, monkeypatch, capsys):
    (tmp_path / ".git").mkdir()
    skill(tmp_path, "b", "---\nname: b\ndescription: short\n---\nbody\n")
    monkeypatch.chdir(tmp_path)
    assert main(["."]) == 0
    write(tmp_path / ".skill-lint.toml", "strict = true\n")
    assert main(["."]) == 1
    assert "config:" in capsys.readouterr().err
    assert main([".", "--no-config"]) == 0
    write(tmp_path / ".skill-lint.toml", 'strict = true\nignore = ["W022", "W023"]\n')
    assert main(["."]) == 0
    write(tmp_path / ".skill-lint.toml", "strictt = true\n")
    assert main(["."]) == 2
    assert "unknown key" in capsys.readouterr().err
    other = write(tmp_path / "other.toml", 'ignore = ["W022", "W023"]\nstrict = true\n')
    assert main([".", "--config", str(other)]) == 0


def test_file_arguments_map_to_their_skill(tmp_path, monkeypatch, capsys):
    """Pre-commit passes changed files; each maps to its enclosing skill once."""
    d = skill(tmp_path, "skills/a", GOOD.format(name="a") + "Run `scripts/missing.py`.\n")
    (d / "scripts").mkdir()
    (d / "scripts" / "other.py").write_text("print(1)\n", encoding="utf-8")
    readme = write(tmp_path / "README.md", "# repo\n")
    monkeypatch.chdir(tmp_path)
    assert main([str(readme), "--no-config"]) == 0  # not inside a skill: skipped
    assert main([str(d / "SKILL.md"), str(d / "scripts" / "other.py"), "--no-config", "--format", "json"]) == 1
    out = capsys.readouterr().out
    assert out.count('"E050"') == 1


def test_precommit_hook_manifest():
    import yaml
    hooks = yaml.safe_load(Path(__file__).resolve().parents[1].joinpath(".pre-commit-hooks.yaml").read_text())
    assert hooks[0]["id"] == "agent-skill-lint" and hooks[0]["entry"] == "agent-skill-lint"
    assert hooks[0]["language"] == "python"


def test_module_entry_point_runs(tmp_path):
    skill(tmp_path, "c")
    r = subprocess.run([sys.executable, "-m", "agent_skill_lint", str(tmp_path / "c"), "--no-config"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
