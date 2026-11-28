"""Safe, mechanical fixes. Never rewrites the body or invents a description."""
from __future__ import annotations

import re
from pathlib import Path

from .rules import split_frontmatter


def normalize_name(raw: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower())
    return re.sub(r"-{2,}", "-", s).strip("-")[:64].strip("-")


def fix_skill(skill_dir: Path) -> list[str]:
    """Apply safe fixes in place; return a list of human-readable changes."""
    skill_md = Path(skill_dir) / "SKILL.md"
    if not skill_md.is_file():
        return []
    original = skill_md.read_text(encoding="utf-8")
    text = original.lstrip("\ufeff").replace("\r\n", "\n")
    changes = []
    if text != original:
        changes.append("removed BOM / normalized CRLF line endings")
    parts = split_frontmatter(text)
    if parts is None:
        if changes:
            skill_md.write_text(text, encoding="utf-8")
        return changes
    fm_text, _body, _start = parts
    new_lines = []
    for line in fm_text.split("\n"):
        m = re.match(r"^name:\s*(['\"]?)(.*?)\1\s*$", line)
        if m:
            fixed = normalize_name(m.group(2))
            if fixed and fixed != m.group(2):
                changes.append(f"name {m.group(2)!r} -> {fixed!r}")
                line = f"name: {fixed}"
        new_lines.append(line.rstrip())
    new_fm = "\n".join(new_lines)
    if new_fm != fm_text:
        if not any(c.startswith("name") for c in changes):
            changes.append("trimmed trailing whitespace in frontmatter")
        text = text.replace(fm_text, new_fm, 1)
    if changes:
        skill_md.write_text(text, encoding="utf-8")
    return changes


TEMPLATE = """---
name: {name}
description: {desc}
license: MIT
---

# {title}

## When to use

- Describe the user requests that should trigger this skill.

## Steps

1. First step.
2. Second step.

## Files

- `scripts/` holds helper scripts (create it when you add one).
"""


def init_skill(parent: Path, name: str) -> Path:
    name = normalize_name(name)
    if not name:
        raise ValueError("skill name is empty after normalization")
    d = Path(parent) / name
    if (d / "SKILL.md").exists():
        raise FileExistsError(d / "SKILL.md")
    d.mkdir(parents=True, exist_ok=True)
    title = name.replace("-", " ").title()
    desc = f"TODO what {title} does. Use when the user asks to TODO."
    (d / "SKILL.md").write_text(TEMPLATE.format(name=name, desc=desc, title=title), encoding="utf-8")
    return d
