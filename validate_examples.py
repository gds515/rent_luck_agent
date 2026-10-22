"""Validate every data/**/*.json against its json_schemas/**/*.schema.json.

Usage:
    uv run python validate_examples.py          # or: python validate_examples.py
Exit code 0 when all files pass, 1 otherwise.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

try:
    from jsonschema import Draft202012Validator, FormatChecker
except ImportError:  # pragma: no cover
    sys.exit("jsonschema not installed. Run `uv sync` or `pip install jsonschema`.")

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SCHEMAS = ROOT / "json_schemas"
SKIP_DIRS = {"raw"}


def main() -> int:
    failures = 0
    checked = 0
    for data_path in sorted(DATA.rglob("*.json")):
        rel = data_path.relative_to(DATA)
        if rel.parts[0] in SKIP_DIRS:
            continue
        schema_path = SCHEMAS / rel.with_suffix(".schema.json")
        if not schema_path.exists():
            print(f"MISSING SCHEMA  {rel}")
            failures += 1
            continue
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        try:
            instance = json.loads(data_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as err:
            checked += 1
            failures += 1
            print(f"FAIL  {rel}")
            print(f"      JSON 語法錯誤：第 {err.lineno} 行第 {err.colno} 個字附近（{err.msg}）")
            continue
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        errors = sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path))
        checked += 1
        if errors:
            failures += 1
            print(f"FAIL  {rel}")
            for err in errors[:10]:
                loc = "/".join(str(p) for p in err.absolute_path) or "<root>"
                print(f"      at {loc}: {err.message}")
            if len(errors) > 10:
                print(f"      ... {len(errors) - 10} more")
        else:
            print(f"ok    {rel}")
    print(f"\n{checked} files checked, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
