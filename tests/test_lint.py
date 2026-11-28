import json
from pathlib import Path

import pytest

from agent_skill_lint import lint_paths, lint_skill_dir
from agent_skill_lint.cli import main
from agent_skill_lint.fix import fix_skill, init_skill, normalize_name

GOOD = """---
name: pdf-tables
description: Extract tables from text-layer PDFs into CSV. Use when the user asks to pull tables out of a PDF.
license: MIT
metadata:
  author: example
---

# PDF tables

Run `scripts/extract.py` and read [the guide](references/guide.md).
"""


def make(tmp: Path, name: str, content: str, files=()) -> Path:
    d = tmp / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(content, encoding="utf-8")
    for rel, body in files:
        f = d / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body, encoding="utf-8")
    return d


def rules(findings):
    return sorted({f.rule for f in findings})


def test_good_skill_is_clean(tmp_path):
    d = make(tmp_path, "pdf-tables", GOOD, [("scripts/extract.py", "print(1)\n"), ("references/guide.md", "x")])
    fs, name = lint_skill_dir(d)
    assert fs == [] and name == "pdf-tables"


def test_missing_skill_md(tmp_path):
    (tmp_path / "empty").mkdir()
    fs, _ = lint_skill_dir(tmp_path / "empty")
    assert rules(fs) == ["E001"]


def test_no_frontmatter(tmp_path):
    d = make(tmp_path, "a", "# hello\n")
    assert rules(lint_skill_dir(d)[0]) == ["E002"]


def test_bad_yaml(tmp_path):
    d = make(tmp_path, "a", "---\nname: [oops\n---\nbody\n")
    assert rules(lint_skill_dir(d)[0]) == ["E003"]


def test_name_rules(tmp_path):
    d = make(tmp_path, "my-skill", GOOD.replace("name: pdf-tables", "name: My_Skill"),
             [("scripts/extract.py", ""), ("references/guide.md", "")])
    r = rules(lint_skill_dir(d)[0])
    assert "E011" in r and "E012" in r


def test_name_too_long(tmp_path):
    long = "a" * 65
    d = make(tmp_path, long, GOOD.replace("name: pdf-tables", f"name: {long}"),
             [("scripts/extract.py", ""), ("references/guide.md", "")])
    assert "E011" in rules(lint_skill_dir(d)[0])


def test_description_rules(tmp_path):
    d = make(tmp_path, "pdf-tables", GOOD.replace(
        "description: Extract tables from text-layer PDFs into CSV. Use when the user asks to pull tables out of a PDF.",
        "description: PDF stuff"), [("scripts/extract.py", ""), ("references/guide.md", "")])
    r = rules(lint_skill_dir(d)[0])
    assert "W022" in r and "W023" in r


def test_description_missing_and_too_long(tmp_path):
    d = make(tmp_path, "a", "---\nname: a\n---\nbody\n")
    assert "E020" in rules(lint_skill_dir(d)[0])
    d2 = make(tmp_path, "b", "---\nname: b\ndescription: " + "x" * 1100 + "\n---\nbody\n")
    assert "E021" in rules(lint_skill_dir(d2)[0])


def test_unknown_field_metadata_and_tools(tmp_path):
    d = make(tmp_path, "a", "---\nname: a\ndescription: Does a thing. Use when the user asks for the thing.\n"
             "version: 2\nmetadata:\n  n: 3\nallowed-tools: [Bash, Read]\n---\nbody\n")
    r = rules(lint_skill_dir(d)[0])
    assert {"W032", "E031", "W033"} <= set(r)


def test_broken_references(tmp_path):
    d = make(tmp_path, "pdf-tables", GOOD)
    fs = [f for f in lint_skill_dir(d)[0] if f.rule == "E050"]
    assert {f.message.split(": ")[-1] for f in fs} == {"scripts/extract.py", "references/guide.md"}


def test_urls_and_fenced_code_are_not_references(tmp_path):
    body = GOOD.split("# PDF tables")[0] + "See [docs](https://example.com) and [top](#x).\n```\n`scripts/missing.sh`\n```\n"
    d = make(tmp_path, "pdf-tables", body)
    assert lint_skill_dir(d)[0] == []


def test_secret_detection(tmp_path):
    d = make(tmp_path, "pdf-tables", GOOD, [("scripts/extract.py", 'API_KEY = "abcd1234efgh5678ijkl"\n'),
                                           ("references/guide.md", "AKIAABCDEFGHIJKLMNOP\n")])
    fs = [f for f in lint_skill_dir(d)[0] if f.rule == "E060"]
    assert len(fs) == 2


def test_env_placeholder_is_not_secret(tmp_path):
    d = make(tmp_path, "pdf-tables", GOOD, [("scripts/extract.py", 'token = "${GITHUB_TOKEN}"\n'),
                                           ("references/guide.md", "")])
    assert lint_skill_dir(d)[0] == []


def test_home_path_and_size_budget(tmp_path):
    body = GOOD + "Open /Users/alice/notes.txt\n" + ("line\n" * 501)
    d = make(tmp_path, "pdf-tables", body, [("scripts/extract.py", ""), ("references/guide.md", "")])
    r = rules(lint_skill_dir(d)[0])
    assert "W061" in r and "W040" in r


def test_duplicate_names_across_roots(tmp_path):
    a = make(tmp_path / "x", "pdf-tables", GOOD, [("scripts/extract.py", ""), ("references/guide.md", "")])
    b = make(tmp_path / "y", "pdf-tables", GOOD, [("scripts/extract.py", ""), ("references/guide.md", "")])
    fs = lint_paths([tmp_path])
    assert rules(fs) == ["W070"]
    assert rules(lint_paths([tmp_path], ignore=["W070"])) == []


def test_fix_and_normalize(tmp_path):
    assert normalize_name("  My Cool_Skill!! ") == "my-cool-skill"
    d = make(tmp_path, "my-cool-skill", "\ufeff---\r\nname: My Cool_Skill\r\ndescription: Use when x happens to the user.\r\n---\r\nbody\r\n")
    changes = fix_skill(d)
    assert changes
    text = (d / "SKILL.md").read_text(encoding="utf-8")
    assert "name: my-cool-skill" in text and "\r" not in text
    assert lint_skill_dir(d)[0] == [] or rules(lint_skill_dir(d)[0]) == ["W023"]


def test_init_creates_lintable_skill(tmp_path):
    d = init_skill(tmp_path, "Release Notes")
    fs, name = lint_skill_dir(d)
    assert name == "release-notes"
    assert all(f.severity == "warning" or f.rule == "E050" for f in fs) is True
    with pytest.raises(FileExistsError):
        init_skill(tmp_path, "release-notes")


def test_cli_formats_and_exit_codes(tmp_path, capsys):
    d = make(tmp_path, "pdf-tables", GOOD)
    assert main([str(d), "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert {x["rule"] for x in data} == {"E050"}
    assert main([str(d), "--format", "sarif", "--ignore", "E050"]) == 0
    sarif = json.loads(capsys.readouterr().out)
    assert sarif["version"] == "2.1.0" and sarif["runs"][0]["results"] == []
    d2 = make(tmp_path, "b", "---\nname: b\ndescription: short\n---\nbody\n")
    assert main([str(d2)]) == 0
    assert main([str(d2), "--strict"]) == 1


def test_cli_list_rules(capsys):
    assert main(["--list-rules"]) == 0
    assert "E011" in capsys.readouterr().out


@pytest.mark.parametrize("desc, flagged", [
    ("Before any deck work, read this. Covers slides, pptx and Keynote files.", False),
    ("For any slide deck task, read this first; it points to the setup files.", False),
    ("Read this first if a spreadsheet has broken encodings or decimal commas.", False),
    ("Use this skill before editing a pptx file so the layout stays intact.", False),
    ("During any data migration, follow these checks to avoid losing rows.", False),
    ("REQUIRED before a login or sign-up page, a one-time code or a captcha.", False),
    ("Converts spreadsheets into clean CSV files with fixed encodings.", True),
    ("Helpful notes about deck layouts, colours and fonts for presentations.", True),
])
def test_when_to_use_phrasings(desc, flagged):
    from agent_skill_lint.rules import WHEN_RE
    assert (WHEN_RE.search(desc) is None) is flagged
