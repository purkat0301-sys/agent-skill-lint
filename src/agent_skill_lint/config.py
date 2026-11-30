"""Project configuration: `.skill-lint.toml` or `[tool.agent-skill-lint]` in pyproject.toml.

Example `.skill-lint.toml`::

    ignore = ["W022"]
    strict = true
    exclude = ["vendor/**"]

    [limits]
    body-lines = 800
    body-tokens = 8000
    description-min = 20

    [[per-path]]
    paths = ["legacy/*"]
    ignore = ["W041"]
"""
from __future__ import annotations

import fnmatch
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised on Python 3.10 in CI
    import tomli as tomllib

CONFIG_NAME = ".skill-lint.toml"
PYPROJECT_TABLE = "agent-skill-lint"

# key in [limits] -> (attribute name, default)
LIMIT_KEYS = {
    "body-lines": ("max_body_lines", 500),
    "body-tokens": ("max_body_tokens", 5000),
    "description-max": ("max_description", 1024),
    "description-min": ("min_description", 40),
    "compatibility-max": ("max_compat", 500),
}
TOP_KEYS = {"ignore", "strict", "exclude", "limits", "per-path"}
PER_PATH_KEYS = {"paths", "ignore"}


class ConfigError(ValueError):
    """Raised for an unreadable or invalid configuration file."""


@dataclass
class Limits:
    max_body_lines: int = 500
    max_body_tokens: int = 5000
    max_description: int = 1024
    min_description: int = 40
    max_compat: int = 500


@dataclass
class PerPath:
    paths: list[str]
    ignore: list[str]


@dataclass
class Config:
    ignore: list[str] = field(default_factory=list)
    strict: bool = False
    exclude: list[str] = field(default_factory=list)
    limits: Limits = field(default_factory=Limits)
    per_path: list[PerPath] = field(default_factory=list)
    base_dir: Path | None = None
    source: Path | None = None

    def _rel(self, path: Path) -> str | None:
        """Path relative to the config folder, POSIX style; None if outside it."""
        if self.base_dir is None:
            return PurePosixPath(Path(path).as_posix()).as_posix()
        try:
            return Path(path).resolve().relative_to(self.base_dir.resolve()).as_posix()
        except ValueError:
            return None

    def is_excluded(self, skill_dir: Path) -> bool:
        rel = self._rel(skill_dir)
        return rel is not None and any(_match(rel, pat) for pat in self.exclude)

    def ignored_for(self, path: Path) -> set[str]:
        """Rule ids ignored for a finding at `path` (global + matching per-path)."""
        out = set(self.ignore)
        rel = self._rel(path)
        if rel is not None:
            for pp in self.per_path:
                if any(_match(rel, pat) for pat in pp.paths):
                    out.update(pp.ignore)
        return out


def _match(rel: str, pattern: str) -> bool:
    """Glob match a relative path or any of its parent folders.

    `legacy/*` matches `legacy/old-skill` and everything inside it;
    `**/` prefixes are accepted.
    """
    pattern = pattern.strip().rstrip("/")
    if pattern.startswith("./"):
        pattern = pattern[2:]
    candidates = [rel]
    parts = rel.split("/")
    candidates += ["/".join(parts[:i]) for i in range(1, len(parts))]
    pats = {pattern}
    if pattern.startswith("**/"):
        pats.add(pattern[3:])
    if pattern.endswith("/**"):
        pats.add(pattern[:-3])
    return any(fnmatch.fnmatchcase(c, p) for c in candidates for p in pats)


def _str_list(value, where: str) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise ConfigError(f"{where} must be a list of strings")
    return [x.strip() for x in value if x.strip()]


def parse_config(data: dict, base_dir: Path | None = None, source: Path | None = None,
                 known_rules: set[str] | None = None) -> Config:
    unknown = set(data) - TOP_KEYS
    if unknown:
        raise ConfigError(f"unknown key(s): {', '.join(sorted(unknown))} (allowed: {', '.join(sorted(TOP_KEYS))})")
    cfg = Config(base_dir=base_dir, source=source)
    cfg.ignore = _str_list(data.get("ignore", []), "ignore")
    strict = data.get("strict", False)
    if not isinstance(strict, bool):
        raise ConfigError("strict must be true or false")
    cfg.strict = strict
    cfg.exclude = _str_list(data.get("exclude", []), "exclude")

    limits = data.get("limits", {})
    if not isinstance(limits, dict):
        raise ConfigError("[limits] must be a table")
    bad = set(limits) - set(LIMIT_KEYS)
    if bad:
        raise ConfigError(f"unknown [limits] key(s): {', '.join(sorted(bad))} (allowed: {', '.join(LIMIT_KEYS)})")
    for key, value in limits.items():
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ConfigError(f"[limits] {key} must be a non-negative integer")
        setattr(cfg.limits, LIMIT_KEYS[key][0], value)

    per = data.get("per-path", [])
    if not isinstance(per, list):
        raise ConfigError("[[per-path]] must be an array of tables")
    for i, entry in enumerate(per, start=1):
        if not isinstance(entry, dict):
            raise ConfigError(f"[[per-path]] entry {i} must be a table")
        bad = set(entry) - PER_PATH_KEYS
        if bad:
            raise ConfigError(f"[[per-path]] entry {i}: unknown key(s) {', '.join(sorted(bad))}")
        if "paths" not in entry or "ignore" not in entry:
            raise ConfigError(f"[[per-path]] entry {i} needs both 'paths' and 'ignore'")
        cfg.per_path.append(PerPath(_str_list(entry["paths"], f"[[per-path]] entry {i} paths"),
                                    _str_list(entry["ignore"], f"[[per-path]] entry {i} ignore")))

    if known_rules is not None:
        ids = set(cfg.ignore) | {r for pp in cfg.per_path for r in pp.ignore}
        unknown_ids = sorted(ids - known_rules)
        if unknown_ids:
            raise ConfigError(f"unknown rule id(s) in ignore: {', '.join(unknown_ids)}")
    return cfg


def load_config(path: Path, known_rules: set[str] | None = None) -> Config:
    path = Path(path)
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from exc
    if path.name == "pyproject.toml":
        data = data.get("tool", {}).get(PYPROJECT_TABLE, {})
    try:
        return parse_config(data, base_dir=path.parent, source=path, known_rules=known_rules)
    except ConfigError as exc:
        raise ConfigError(f"{path}: {exc}") from exc


def find_config(start: Path) -> Path | None:
    """Walk up from `start` and return the first `.skill-lint.toml`, or a
    pyproject.toml that has a [tool.agent-skill-lint] table. Stops at a .git folder."""
    start = Path(start).resolve()
    if start.is_file():
        start = start.parent
    for d in [start, *start.parents]:
        cand = d / CONFIG_NAME
        if cand.is_file():
            return cand
        py = d / "pyproject.toml"
        if py.is_file():
            try:
                with py.open("rb") as fh:
                    if PYPROJECT_TABLE in tomllib.load(fh).get("tool", {}):
                        return py
            except (OSError, tomllib.TOMLDecodeError):
                pass
        if (d / ".git").exists():
            break
    return None
