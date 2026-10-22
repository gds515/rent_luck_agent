"""Validate every data/*.json with its single-source Pydantic model.
Run: uv run python validate_examples.py
"""
import json
from pathlib import Path
from pydantic import ValidationError
from schemas.registry import FIXTURE_MODELS
ROOT = Path(__file__).resolve().parent

def main() -> int:
    failures = 0
    count = 0
    paths = sorted((ROOT / "data").rglob("*.json"))
    for path in paths:
        rel = path.relative_to(ROOT / "data").as_posix()
        if rel.startswith("raw/"):
            continue
        count += 1
        cls = FIXTURE_MODELS.get(rel)
        if cls is None:
            print(f"FAIL  {rel}: no registered model")
            failures += 1
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            for obj in data if isinstance(data, list) else [data]:
                cls.model_validate(obj)
            print(f"ok    {rel}")
        except (ValueError, ValidationError) as error:
            print(f"FAIL  {rel}: {error}")
            failures += 1
    print(f"\n{count} files checked, {failures} failed")
    return int(bool(failures))

if __name__ == "__main__":
    raise SystemExit(main())
