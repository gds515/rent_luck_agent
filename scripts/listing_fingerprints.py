"""計算輸入檔與已驗證資料內容的檢查碼，供不同電腦比對資料版本。"""
import hashlib
import json
from pathlib import Path


def file_sha256(path: Path | str) -> str:
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def content_sha256(listings: list[dict], sources: list[dict]) -> str:
    """依固定順序計算資料內容檢查碼，排除 SQLite 分頁、路徑與執行時間的差異。"""
    content = {
        "listings": sorted(listings, key=lambda item: item["listing_id"]),
        "sources": sorted(sources, key=lambda item: item["source_id"]),
    }
    encoded = json.dumps(
        content, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
