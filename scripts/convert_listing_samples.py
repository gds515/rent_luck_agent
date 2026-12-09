import json
from decimal import Decimal
from pathlib import Path
import re

import pandas as pd

# 使用專案現有的樣本格式，不重新定義 Schema。
from schemas.listing import SampleListingsRecord


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROCESSED_FOLDER = PROJECT_ROOT / "data" / "listings" / "processed"

INPUT_FILE = PROCESSED_FOLDER / "sample_candidates_202609.csv"
OUTPUT_FILE = PROCESSED_FOLDER / "sample_listings_202609.json"

# 這是資料涵蓋月份，不是今天的下載或處理日期。
SOURCE_PERIOD = "2026-09"
# 連結 source_metadata.json，與單筆刊登編號分開。
SOURCE_ID = "SRC-OPEN-202609-DEDUP"
# 原始資料的「最大物件編號」即 591 物件編號；只組出網址，不擷取刊登內容。
PLATFORM_URLS = {"591 租屋網": "https://rent.591.com.tw/{}"}

# 原始房型代碼 → 中文展示名稱、專案房型。
# 雅房與分租套房分開，供需求解析與房源比較使用。
ROOM_TYPES = {
    "0": ("整層住家", "entire_home"),
    "1": ("獨立套房", "independent_studio"),
    "2": ("分租套房", "shared_suite"),
    "3": ("雅房", "private_room_shared_bathroom"),
}

# 原始設備名稱 → 專案使用的英文名稱。
EQUIPMENT_NAMES = {
    "床": "bed",
    "桌子": "desk",
    "椅子": "chair",
    "電視": "television",
    "熱水器": "water_heater",
    "冷氣": "air_conditioner",
    "沙發": "sofa",
    "洗衣機": "washing_machine",
    "衣櫃": "wardrobe",
    "冰箱": "refrigerator",
    "網路": "internet",
    "第四台": "cable_tv",
    "天然瓦斯": "natural_gas",
}


def parse_number(value, *, integer=False):
    """將數字文字轉型；缺漏保留 None，不把未知當成零。"""
    text = str(value).strip()

    if text in {"", "-"}:
        return None

    number = Decimal(text)

    # 負數、無限大等資料先停止處理，避免悄悄寫入。
    if not number.is_finite() or number < 0:
        raise ValueError(f"不合理的數值：{text}")

    if integer:
        # 金額若出現小數，先報錯，不自行四捨五入。
        if number != number.to_integral_value():
            raise ValueError(f"金額不是整數，請確認：{text}")
        return int(number)

    return float(number)


def convert_row(row, period=SOURCE_PERIOD):
    """把一筆原始 CSV 資料轉成專案的標準房源格式；period 為資料月份（YYYY-MM）。"""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
        raise ValueError(f"資料月份格式應為 YYYY-MM：{period}")
    month = period.replace("-", "")
    source_record_id = row["最大物件編號"].strip()

    if source_record_id in {"", "-"}:
        raise ValueError("缺少來源物件編號")

    # 再次確認這筆確實屬於臺北市文山區。
    if row["縣市"].strip() != "17" or row["鄉鎮市區"].strip() != "1709":
        raise ValueError(f"{source_record_id} 不屬於臺北市文山區")

    room_name, room_type = ROOM_TYPES[row["物件類型"].strip()]

    # 此檔案 x 約為 25、y 約為 121，分別對應緯度與經度。
    latitude = parse_number(row.get("常見約略地點_x", "-"))
    longitude = parse_number(row.get("常見約略地點_y", "-"))

    if latitude is not None and not -90 <= latitude <= 90:
        raise ValueError(f"{source_record_id} 緯度超出範圍")
    if longitude is not None and not -180 <= longitude <= 180:
        raise ValueError(f"{source_record_id} 經度超出範圍")

    # 兩個座標都有有效值才表示約略定位，否則以已確認的行政區表示。
    location_precision = (
        "approximate"
        if latitude is not None and longitude is not None
        else "district"
    )

    # 只收錄原始資料明確記為 T 的設備。
    # 沒列入清單不代表已確認沒有該設備。
    equipment = [
        english_name
        for chinese_name, english_name in EQUIPMENT_NAMES.items()
        if row.get(f"提供家具_{chinese_name}?", "").strip() == "T"
    ]

    # F 無法保留原刊登文字的細節，因此先當成待確認。
    pet_policy = (
        "allowed"
        if row.get("可寵?", "").strip() == "T"
        else "unknown"
    )

    listing = {
        # 月份＋來源編號構成固定 ID，重跑不會重新編號。
        "listing_id": f"OPEN-{month}-{source_record_id}",
        "source_id": f"SRC-OPEN-{month}-DEDUP",
        "source_record_id": source_record_id,

        # 這是系統產生的展示名稱，不是房東原始標題。
        "title": f"文山區{room_name}｜歷史資料 {source_record_id}",
        "title_origin": "generated",
        "source_type": "open_dataset",
        "source_name": "開放台灣民間租屋資料",
        # 原刊登網址；歷史物件多半已下架，畫面須提示可能失效。
        "source_url": url.format(source_record_id) if (url := PLATFORM_URLS.get(row.get("租屋平台", "").strip())) else None,
        "source_date": period,

        # 歷史刊登狀態不等於目前仍可租。
        "availability_status": "unknown",

        "location": {
            "city": "臺北市",
            "district": "文山區",
            "address": None,
            "latitude": latitude,
            "longitude": longitude,
            "location_precision": location_precision,
        },

        "rent": parse_number(row["月租金"], integer=True),
        "management_fee": parse_number(
            row["月管理費"], integer=True
        ),
        "deposit": parse_number(row["押金金額"], integer=True),
        "size_ping": parse_number(row["坪數"]),
        "room_type": room_type,
        "pet_policy": pet_policy,
        "equipment": equipment,

        # 原始欄位沒有提供每月金額，因此保留未知。
        "electricity_fee": None,
        "water_fee": None,
        "raw_text": None,
        "missing_fields": [],
    }

    # 記錄頂層缺少的資訊。
    missing = [
        name
        for name, value in listing.items()
        if value is None
    ]

    # 記錄地點欄位缺少的資訊。
    missing.extend(
        f"location.{name}"
        for name, value in listing["location"].items()
        if value is None
    )

    if pet_policy == "unknown":
        missing.append("pet_policy")

    # 本月份設備資料有已知品質限制，清單完整度仍待確認。
    missing.append("equipment")
    listing["missing_fields"] = missing

    # 欄位、型別或允許值不符時，會在這裡報錯。
    validated = SampleListingsRecord.model_validate(listing)
    return validated.model_dump(mode="json")


def main():
    df = pd.read_csv(
        INPUT_FILE,
        dtype=str,
        encoding="utf-8-sig",
        keep_default_na=False,
    )

    # 統一欄位名稱中的空白與問號，方便程式讀取。
    # 只修改記憶體中的名稱，不會修改原始 CSV。
    df.columns = [
        "".join(column.split()).replace("？", "?")
        for column in df.columns
    ]

    if len(df) != 10:
        raise ValueError(f"預期 10 筆候選樣本，實際為 {len(df)} 筆")

    listings = [
        convert_row(row)
        for row in df.to_dict(orient="records")
    ]

    # 固定 ID 必須唯一，避免後續匯入資料庫時互相覆蓋。
    ids = [listing["listing_id"] for listing in listings]
    if len(ids) != len(set(ids)):
        raise ValueError("樣本出現重複 listing_id")

    # 全部驗證成功後才寫出 JSON。
    # ensure_ascii=False：直接保留中文。
    # indent=2：縮排排版，方便人工閱讀。
    OUTPUT_FILE.write_text(
        json.dumps(
            listings,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        ) + "\n",
        encoding="utf-8",
    )

    print(f"通過專案格式驗證：{len(listings)} 筆")
    print(f"listing_id 唯一性檢查：通過")
    print(f"JSON 已儲存至：{OUTPUT_FILE}")

    print("\n第一筆標準化樣本：")
    print(json.dumps(listings[0], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
