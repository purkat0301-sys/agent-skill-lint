from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .config import ConfigError, find_config, load_config
from .fix import fix_skill, init_skill
from .rules import RULES, find_skill_dirs, lint_paths


def to_sarif(findings) -> dict:
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "agent-skill-lint",
                "version": __version__,
                "informationUri": "https://github.com/purkat0301-sys/agent-skill-lint",
                "rules": [{"id": k, "shortDescription": {"text": v}} for k, v in RULES.items()],
            }},
            "results": [{
                "ruleId": f.rule,
                "level": f.severity,
                "message": {"text": f.message},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": f.path},
                    "region": {"startLine": max(f.line, 1)},
                }}],
            } for f in findings],
        }],
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="agent-skill-lint", description="Lint Agent Skills (SKILL.md folders).")
    p.add_argument("paths", nargs="*", default=["."], help="skill folders or roots to scan (default: .)")
    p.add_argument("--format", choices=["text", "json", "sarif"], default="text")
    p.add_argument("--ignore", default="", help="comma-separated rule ids to ignore, e.g. W022,W041")
    p.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    p.add_argument("--fix", action="store_true", help="apply safe mechanical fixes before linting")
    p.add_argument("--init", metavar="NAME", help="create a new skill folder NAME under the first path")
    p.add_argument("--config", metavar="FILE",
                   help="config file (.skill-lint.toml or pyproject.toml); default: search upward from the current folder")
    p.add_argument("--no-config", action="store_true", help="ignore any config file")
    p.add_argument("--list-rules", action="store_true")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args(argv)

    if a.list_rules:
        for k, v in RULES.items():
            print(f"{k}  {v}")
        return 0
    if a.init:
        d = init_skill(Path(a.paths[0]), a.init)
        print(f"created {d / 'SKILL.md'}")
        return 0
    if a.fix:
        for root in a.paths:
            for d in find_skill_dirs(Path(root)):
                for c in fix_skill(d):
                    print(f"fixed {d}: {c}", file=sys.stderr)

    config = None
    if not a.no_config:
        cfg_path = Path(a.config) if a.config else find_config(Path.cwd())
        if cfg_path is not None:
            try:
                config = load_config(cfg_path, known_rules=set(RULES))
            except ConfigError as exc:
                print(f"agent-skill-lint: config error: {exc}", file=sys.stderr)
                return 2
    strict = a.strict or bool(config and config.strict)

    ignore = [x.strip() for x in a.ignore.split(",") if x.strip()]
    findings = lint_paths([Path(x) for x in a.paths], ignore=ignore, config=config)
    errors = sum(f.severity == "error" for f in findings)
    warnings = len(findings) - errors

    if a.format == "json":
        print(json.dumps([f.to_dict() for f in findings], indent=2, ensure_ascii=False))
    elif a.format == "sarif":
        print(json.dumps(to_sarif(findings), indent=2, ensure_ascii=False))
    else:
        for f in findings:
            print(f"{f.path}:{f.line}: {f.rule} {f.severity}: {f.message}")
        used = f" (config: {config.source})" if config is not None and config.source else ""
        print(f"{errors} error(s), {warnings} warning(s){used}", file=sys.stderr)
    return 1 if errors or (strict and warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
