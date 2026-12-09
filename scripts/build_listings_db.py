"""依 E3 固定資料版本建庫，驗證通過後更新本機 SQLite 快照。

執行 uv run --frozen python -m scripts.build_listings_db 此指令，
會使用專案內預設的十筆固定版本資料，建立或重建本機 SQLite，並產生驗證報告。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from uuid import uuid4

from agents.discovery_agent import discover_listings
from schemas.dataset import DatasetManifest
from scripts.clean_listings import clean_listings
from scripts.import_listings import import_listings
from scripts.listing_fingerprints import file_sha256
from scripts.verify_listings import verify_database
from services.database import DEFAULT_DB_PATH, PROJECT_ROOT, connect

DEFAULT_MANIFEST = PROJECT_ROOT / "config/listing_datasets.json"


def _write_report(path: Path, report: dict) -> None:
    """先完整寫入暫存檔再替換報告，避免留下只寫入部分內容的檔案。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _project_path(value: str) -> Path:
    path = Path(value)
    return (path if path.is_absolute() else PROJECT_ROOT / path).resolve()


def _check_inactive_database(path: Path) -> None:
    # 資料庫仍有使用中的 WAL 或交易日誌時直接替換，可能遺失已提交的資料。
    for suffix in ("-wal", "-shm", "-journal"):
        if Path(str(path) + suffix).exists():
            raise ValueError(f"請先關閉使用此資料庫的程式，並確認 journal/WAL 已收妥：{path}{suffix}")


def _provenance() -> dict:
    files = [
        "scripts/build_listings_db.py", "scripts/clean_listings.py",
        "scripts/import_listings.py", "scripts/convert_listing_samples.py",
        "scripts/verify_listings.py", "scripts/listing_fingerprints.py",
        "scripts/geo.py", "config/wenshan_boundary.json",
        "services/database.py", "agents/discovery_agent.py",
        "schemas/base.py", "schemas/listing.py", "schemas/nested.py",
        "schemas/requirement.py", "schemas/common.py", "schemas/dataset.py",
        "uv.lock",
    ]
    result = {
        "python_version": sys.version.split()[0],
        "sqlite_version": sqlite3.sqlite_version,
        "files_sha256": {name: file_sha256(PROJECT_ROOT / name) for name in files},
    }
    try:
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT,
            capture_output=True, text=True, check=True, timeout=5,
        )
        result["git_commit"] = revision.stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], cwd=PROJECT_ROOT,
            capture_output=True, text=True, check=True, timeout=5,
        )
        result["git_worktree_dirty"] = bool(dirty.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        result["git_commit"] = None
    return result


def build_database(
    *,
    dataset: str = "sample_202609",
    manifest_path: Path | str = DEFAULT_MANIFEST,
    db_path: Path | str = DEFAULT_DB_PATH,
    report_path: Path | str | None = None,
) -> dict:
    """建庫或驗證失敗時，保留原有資料庫。

    執行前請關閉使用該資料庫的應用程式及檢視工具。
    建置鎖只能避免本入口同時建庫，其他 SQLite 程式仍可能存取資料庫。
    """
    started = datetime.now(timezone.utc)
    run_id = started.strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid4().hex[:8]
    destination = Path(db_path).resolve()
    manifest_path = Path(manifest_path).resolve()
    fallback_report = PROJECT_ROOT / "logs" / f"listings-build-{run_id}.json"
    report_file = (
        Path(report_path).resolve() if report_path is not None
        else fallback_report
    )
    report = {
        "run_id": run_id, "started_at": started.isoformat(),
        "status": "failed", "phase": "configuration", "dataset": dataset,
        "database_path": str(destination), "report_path": str(report_file),
        "database_replaced": False, "errors": [],
    }
    lock = Path(str(destination) + ".build.lock")
    locked = False
    report_safe = report_path is None
    try:
        input_files = {manifest_path, PROJECT_ROOT / "uv.lock"}
        protected = {destination, *input_files}
        protected.update(Path(str(destination) + suffix) for suffix in ("-wal", "-shm", "-journal", ".build.lock"))
        # 保護所有版本的輸入檔，避免報告覆寫其他版本仍需使用的資料。
        raw_manifest = manifest_path.read_bytes()
        parsed = json.loads(raw_manifest)
        for item in parsed.get("datasets", {}).values():
            for key in ("input_file", "sources_file"):
                if isinstance(item.get(key), str):
                    input_files.add(_project_path(item[key]))
        protected.update(input_files)
        if report_file in protected or report_file.suffix.lower() != ".json":
            report_safe = False
            raise ValueError("報告必須為獨立的 .json 檔，不可覆寫資料庫、輸入檔或設定檔")
        report_safe = True
        manifest = DatasetManifest.model_validate(parsed)
        if dataset not in manifest.datasets:
            raise ValueError(f"未知資料版本：{dataset}；可用：{', '.join(manifest.datasets)}")
        profile = manifest.datasets[dataset]
        input_path = _project_path(profile.input_file)
        sources_path = _project_path(profile.sources_file)
        if destination in input_files:
            raise ValueError("資料庫不可覆寫輸入檔或設定檔")
        if destination.suffix.lower() not in {".db", ".sqlite", ".sqlite3"}:
            raise ValueError("資料庫檔名必須使用 .db、.sqlite 或 .sqlite3")
        if destination.exists() and not destination.is_file():
            raise ValueError("資料庫路徑不是一般檔案")
        report.update({
            "data_version": profile.data_version,
            "manifest_sha256": hashlib.sha256(raw_manifest).hexdigest(),
            "profile": profile.model_dump(mode="json"), "environment": _provenance(),
        })
        # 替換資料庫之前，先確認報告可以成功寫入。
        _write_report(report_file, report)
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        locked = True
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(f"pid={os.getpid()} run_id={run_id}\n")
        _check_inactive_database(destination)

        with tempfile.TemporaryDirectory(prefix=f".{destination.stem}-build-", dir=destination.parent) as folder:
            staging = Path(folder)
            report["phase"] = "input_checks"
            snapshot = staging / ("input.json" if profile.input_format == "json" else "input.csv")
            sources_snapshot = staging / "sources.json"
            shutil.copyfile(input_path, snapshot)
            shutil.copyfile(sources_path, sources_snapshot)
            report["inputs"] = {}
            for name, path, original, expected in (
                ("listings", snapshot, input_path, profile.input_sha256),
                ("sources", sources_snapshot, sources_path, profile.sources_sha256),
            ):
                actual = file_sha256(path)
                report["inputs"][name] = {"path": str(original), "sha256": actual, "expected_sha256": expected}
                if actual != expected:
                    raise ValueError(f"{name} SHA-256 不符，請取得指定版本的資料，勿直接修改檢查碼")

            report["phase"] = "import"
            import_path = snapshot
            if profile.input_format == "raw_csv":
                import_path = staging / "clean_listings.csv"
                report["etl"] = clean_listings(snapshot, import_path)
            stage_db = staging / "listings.db"
            report["imported_count"] = import_listings(import_path, stage_db, sources_snapshot)
            report["phase"] = "verification"
            verification = verify_database(
                stage_db, expected_count=profile.expected_count,
                expected_content_sha256=profile.expected_content_sha256,
            )
            report["verification"] = verification
            if verification["status"] != "passed":
                raise ValueError("暫存資料庫的筆數、來源、搜尋欄位或內容驗證失敗")
            # 每次建庫都驗證 UPSERT 冪等性，確認重複匯入後筆數與內容不變。
            import_listings(import_path, stage_db, sources_snapshot)
            repeated = verify_database(
                stage_db, expected_count=profile.expected_count,
                expected_content_sha256=profile.expected_content_sha256,
            )
            report["repeat_import"] = {"status": repeated["status"], "listing_count": repeated["listing_count"]}
            if repeated["status"] != "passed":
                raise ValueError("重複匯入後資料內容或筆數改變")

            report["phase"] = "discovery"
            report["discovery_checks"] = []
            for check in profile.discovery_checks:
                envelope = discover_listings(
                    check.requirement, execution_id=run_id, requirement_version=1,
                    db_path=stage_db, limit=profile.expected_count,
                )
                actual = envelope.result or {}
                ids = [item["listing_id"] for item in actual.get("listings", [])]
                passed = (
                    envelope.status == check.expected_status and not envelope.errors
                    and actual.get("matched_count") == check.expected_count
                    and actual.get("returned_count") == check.expected_count
                    and len(ids) == check.expected_count
                    and bool(actual.get("message"))
                    and (check.expected_ids is None or sorted(ids) == sorted(check.expected_ids))
                )
                report["discovery_checks"].append({
                    "name": check.name, "status": "passed" if passed else "failed",
                    "agent_status": envelope.status, "expected_count": check.expected_count,
                    "matched_count": actual.get("matched_count"),
                    "returned_ids": ids, "errors": envelope.errors,
                })
                if not passed:
                    raise ValueError(f"Discovery 驗證失敗：{check.name}")

            with connect(stage_db) as db:
                db.execute("CREATE TABLE build_metadata (key TEXT PRIMARY KEY, value_json TEXT NOT NULL)")
                db.execute("INSERT INTO build_metadata VALUES (?, ?)", (
                    "dataset", json.dumps({
                        "dataset": dataset, "data_version": profile.data_version,
                        "manifest_sha256": report["manifest_sha256"],
                        "content_sha256": verification["content_sha256"],
                    }, ensure_ascii=False, sort_keys=True),
                ))
            report["phase"] = "publish"
            _write_report(report_file, report)
            _check_inactive_database(destination)
            previous = staging / "previous.db"
            existed = destination.exists()
            if existed:
                shutil.copy2(destination, previous)
            os.replace(stage_db, destination)
            report["database_replaced"] = True
            report["verification"]["database_path"] = str(destination)
            report.update({"status": "passed", "phase": "completed", "finished_at": datetime.now(timezone.utc).isoformat()})
            try:
                _write_report(report_file, report)
            except OSError:
                # 最後的報告寫入失敗時，也要回復先前的資料庫快照。
                if existed:
                    os.replace(previous, destination)
                else:
                    destination.unlink()
                report["database_replaced"] = False
                report["phase"] = "report"
                raise
    except Exception as error:
        report["status"] = "failed"
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        report["errors"].append(f"{type(error).__name__}: {error}")
        if not report_safe:
            # 設定錯誤、檔案缺漏或 --report 路徑不安全時，改存唯一的失敗報告，
            # 保留原先指定的輸入檔案。
            report_file = fallback_report
            report["report_path"] = str(report_file)
        try:
            _write_report(report_file, report)
        except OSError as report_error:
            report["errors"].append(f"報告無法寫入：{report_error}")
    finally:
        if locked:
            lock.unlink(missing_ok=True)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="sample_202609")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = build_database(
        dataset=args.dataset, manifest_path=args.manifest,
        db_path=args.db, report_path=args.report,
    )
    print(json.dumps({
        key: report.get(key) for key in (
            "status", "dataset", "data_version", "database_path", "report_path", "database_replaced", "errors",
        )
    }, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
