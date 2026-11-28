"""Rule implementations. Every rule has a stable id so it can be ignored."""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable

import yaml

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ALLOWED_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_COMPAT = 500
MAX_BODY_LINES = 500
MAX_BODY_TOKENS = 5000

RULES = {
    "E001": "Folder has no SKILL.md",
    "E002": "SKILL.md has no YAML frontmatter (--- ... ---) at the top",
    "E003": "Frontmatter is not valid YAML or not a mapping",
    "E010": "Frontmatter field 'name' is missing",
    "E011": "'name' must be 1-64 chars of lowercase letters, digits and single hyphens",
    "E012": "'name' does not match the folder name",
    "E020": "Frontmatter field 'description' is missing or empty",
    "E021": "'description' is longer than 1024 characters",
    "W022": "'description' does not say when to use the skill",
    "W023": "'description' is very short (under 40 characters)",
    "E030": "'compatibility' is longer than 500 characters",
    "E031": "'metadata' must be a mapping of string keys to string values",
    "W032": "Unknown top-level frontmatter field",
    "W033": "'allowed-tools' should be a space-separated string",
    "W040": "Body is longer than 500 lines; move detail into reference files",
    "W041": "Body is estimated above 5000 tokens",
    "W042": "Body is empty",
    "E050": "Body references a relative file that does not exist",
    "E060": "Possible secret or credential in the skill folder",
    "W061": "Absolute machine-specific path (home directory) in SKILL.md",
    "W070": "Duplicate skill name across scanned folders",
}

SECRET_PATTERNS = [
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("OpenAI-style key", re.compile(r"\bsk-[A-Za-z0-9_-]{24,}\b")),
    ("Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("Hard-coded credential", re.compile(
        r"(?i)\b(?:api[_-]?key|secret|token|password)\b\s*[:=]\s*['\"][^'\"\s$<{]{12,}['\"]")),
]
HOME_PATH_RE = re.compile(r"(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|[A-Za-z]:\\Users\\[^\\\s]+\\)")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
CODE_PATH_RE = re.compile(r"`((?:scripts|references|assets|templates|examples)/[^`\s]+)`")
WHEN_RE = re.compile(
    r"(?i)\b(when|whenever|if the user|use (?:this|it)(?: skill)? (?:for|to|before|after|during|whenever)|use for|triggers?"
    r"|before (?:any|a|an|the|you|starting|doing|working|editing|writing|creating|running|using|opening)\b"
    r"|for (?:any|every|all) \w+|read (?:this|it) (?:first|before)|applies to|during (?:any|a|an) \w+"
    r"|after (?:any|you|a|an) \w+)"
)
TEXT_SUFFIXES = {".md", ".txt", ".py", ".sh", ".js", ".ts", ".json", ".yaml", ".yml", ".toml", ".env", ".cfg", ".ini"}


@dataclass
class Finding:
    rule: str
    severity: str  # "error" | "warning"
    path: str
    line: int
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


def _f(rule: str, path: Path, line: int, detail: str = "") -> Finding:
    sev = "error" if rule.startswith("E") else "warning"
    msg = RULES[rule] + (f": {detail}" if detail else "")
    return Finding(rule, sev, str(path), line, msg)


def split_frontmatter(text: str):
    """Return (frontmatter_text, body_text, body_start_line) or None if absent."""
    text = text.lstrip("\ufeff")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return "\n".join(lines[1:i]), "\n".join(lines[i + 1:]), i + 2
    return None


def estimate_tokens(text: str) -> int:
    # Rough, dependency-free estimate: ~4 chars per token for Latin text,
    # ~1 token per CJK character.
    cjk = len(re.findall(r"[\u3000-\u9fff\uac00-\ud7af]", text))
    return cjk + (len(text) - cjk) // 4


def _field_line(fm_text: str, field: str) -> int:
    for i, line in enumerate(fm_text.splitlines(), start=2):
        if line.startswith(field + ":"):
            return i
    return 1


def lint_skill_dir(skill_dir: Path) -> tuple[list[Finding], str | None]:
    """Lint one skill folder. Returns findings and the skill name (if parsed)."""
    skill_dir = Path(skill_dir)
    skill_md = skill_dir / "SKILL.md"
    out: list[Finding] = []
    if not skill_md.is_file():
        return [_f("E001", skill_dir, 0)], None
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    parts = split_frontmatter(text)
    if parts is None:
        return [_f("E002", skill_md, 1)], None
    fm_text, body, body_start = parts
    try:
        fm = yaml.safe_load(fm_text) if fm_text.strip() else {}
    except yaml.YAMLError as exc:
        return [_f("E003", skill_md, 1, str(exc).splitlines()[0])], None
    if not isinstance(fm, dict):
        return [_f("E003", skill_md, 1, "expected key: value pairs")], None

    name = fm.get("name")
    if name in (None, ""):
        out.append(_f("E010", skill_md, 1))
        name = None
    else:
        name = str(name)
        ln = _field_line(fm_text, "name")
        if len(name) > MAX_NAME or not NAME_RE.match(name):
            out.append(_f("E011", skill_md, ln, repr(name)))
        if name != skill_dir.name:
            out.append(_f("E012", skill_md, ln, f"name={name!r}, folder={skill_dir.name!r}"))

    desc = fm.get("description")
    ln = _field_line(fm_text, "description")
    if not isinstance(desc, str) or not desc.strip():
        out.append(_f("E020", skill_md, ln))
    else:
        d = desc.strip()
        if len(d) > MAX_DESCRIPTION:
            out.append(_f("E021", skill_md, ln, f"{len(d)} chars"))
        if len(d) < 40:
            out.append(_f("W023", skill_md, ln, f"{len(d)} chars"))
        if not WHEN_RE.search(d):
            out.append(_f("W022", skill_md, ln, "add e.g. 'Use when the user asks to ...'"))

    compat = fm.get("compatibility")
    if compat is not None and len(str(compat)) > MAX_COMPAT:
        out.append(_f("E030", skill_md, _field_line(fm_text, "compatibility"), f"{len(str(compat))} chars"))

    meta = fm.get("metadata")
    if meta is not None:
        ok = isinstance(meta, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in meta.items())
        if not ok:
            out.append(_f("E031", skill_md, _field_line(fm_text, "metadata")))

    tools = fm.get("allowed-tools")
    if tools is not None and not isinstance(tools, str):
        out.append(_f("W033", skill_md, _field_line(fm_text, "allowed-tools")))

    for key in fm:
        if key not in ALLOWED_FIELDS:
            out.append(_f("W032", skill_md, _field_line(fm_text, str(key)), repr(key)))

    # Body checks
    body_lines = body.splitlines()
    if not body.strip():
        out.append(_f("W042", skill_md, body_start))
    if len(body_lines) > MAX_BODY_LINES:
        out.append(_f("W040", skill_md, body_start, f"{len(body_lines)} lines"))
    toks = estimate_tokens(body)
    if toks > MAX_BODY_TOKENS:
        out.append(_f("W041", skill_md, body_start, f"~{toks} tokens"))

    in_fence = False
    for offset, line in enumerate(body_lines):
        lineno = body_start + offset
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        refs = [m.group(1) for m in LINK_RE.finditer(line)]
        if not in_fence:
            refs += [m.group(1) for m in CODE_PATH_RE.finditer(line)]
        for ref in refs:
            target = ref.split("#", 1)[0].split("?", 1)[0]
            if not target or not re.search(r"[A-Za-z0-9]", target) or " " in target or re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("/"):
                continue
            if not (skill_dir / target).exists():
                out.append(_f("E050", skill_md, lineno, target))
        if HOME_PATH_RE.search(line):
            out.append(_f("W061", skill_md, lineno, HOME_PATH_RE.search(line).group(0)))

    out.extend(scan_secrets(skill_dir))
    return out, name


def scan_secrets(skill_dir: Path) -> list[Finding]:
    found: list[Finding] = []
    for p in sorted(skill_dir.rglob("*")):
        if not p.is_file() or p.stat().st_size > 1_000_000:
            continue
        if p.suffix.lower() not in TEXT_SUFFIXES and p.name not in {".env", "Makefile"}:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for i, line in enumerate(text.splitlines(), start=1):
            for label, pat in SECRET_PATTERNS:
                if pat.search(line):
                    found.append(_f("E060", p, i, label))
                    break
    return found


def find_skill_dirs(root: Path) -> list[Path]:
    root = Path(root)
    if (root / "SKILL.md").is_file():
        return [root]
    skip = {".git", "node_modules", ".venv", "venv", "__pycache__"}
    dirs = []
    for p in sorted(root.rglob("SKILL.md")):
        if any(part in skip for part in p.parts):
            continue
        dirs.append(p.parent)
    return dirs


def lint_paths(paths: Iterable[Path], ignore: Iterable[str] = ()) -> list[Finding]:
    ignore = set(ignore)
    findings: list[Finding] = []
    names: dict[str, Path] = {}
    for root in paths:
        root = Path(root)
        dirs = find_skill_dirs(root)
        if not dirs:
            findings.append(_f("E001", root, 0, "no SKILL.md found under this path"))
        for d in dirs:
            fs, name = lint_skill_dir(d)
            findings.extend(fs)
            if name:
                if name in names and names[name] != d:
                    findings.append(_f("W070", d / "SKILL.md", 1, f"{name!r} also in {names[name]}"))
                names.setdefault(name, d)
    return [f for f in findings if f.rule not in ignore]
