"""
依房型與租金排序，從文山區資料挑選十筆候選房源。
"""
from pathlib import Path
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]

# 讀取 inspect_listings.py 已篩選並另存的文山區資料。
INPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "listings"
    / "processed"
    / "wenshan_202609.csv"
)

# 候選樣本另存一份，不覆寫完整的文山區資料。
OUTPUT_FILE = INPUT_FILE.parent / "sample_candidates_202609.csv"

# 每種房型預計挑選的租金排序位置。
# 例如 0.25，代表由低到高排序後，約四分之一的位置。
SAMPLE_PLAN = {
    "0": ("整層住家", [0.25, 0.75]), # 取2筆
    "1": ("獨立套房", [0.25, 0.50, 0.75]), # 取3筆
    "2": ("分租套房", [0.25, 0.50, 0.75]), # 取3筆
    "3": ("雅房", [0.25, 0.75]), # 取2筆
}


def main():
    if not INPUT_FILE.is_file():
        raise SystemExit(f"找不到輸入檔案：{INPUT_FILE}")

    df = pd.read_csv(
        INPUT_FILE,
        dtype=str,
        encoding="utf-8-sig",
        keep_default_na=False,
    )

    # 建立工作副本，清除房型代碼前後可能存在的空白。
    working = df.copy()
    working["物件類型"] = working["物件類型"].str.strip()

    # 建立暫時計算欄位，將租金文字轉成數字。
    # 無法轉換的值會變成 NaN，方便辨識與排除。
    working["_rent"] = pd.to_numeric(
        working["月租金"].str.strip(),
        errors="coerce",
    )

    # 這次先挑有明確正數租金的樣本。
    # 此條件只用於挑樣本，不會刪除原始 CSV 裡的房源。
    eligible = working.loc[working["_rent"] > 0].copy()

    print(f"文山區全部資料：{len(df):,} 筆")
    print(f"可供本次挑樣本：{len(eligible):,} 筆")

    parts = []

    for code, (name, fractions) in SAMPLE_PLAN.items():
        # 取出指定房型，按租金排序。
        # 租金相同時再按物件編號排序，讓結果可重現。
        group = (
            eligible.loc[eligible["物件類型"] == code]
            .sort_values(["_rent", "最大物件編號"])
            .reset_index(drop=True)
        )

        if len(group) < len(fractions):
            raise ValueError(f"{name}的可用資料不足")

        # 將百分比位置換成資料列的位置。
        positions = [
            int((len(group) - 1) * fraction)
            for fraction in fractions
        ]

        picked = group.iloc[positions].copy()
        parts.append(picked)

        print(f"{name}：從 {len(group)} 筆中挑出 {len(picked)} 筆")

    # 合併四種房型的樣本，移除暫時用來排序的欄位。
    samples = (
        pd.concat(parts, ignore_index=True)
        .drop(columns=["_rent"])
    )

    assert len(samples) == 10, "挑選結果不是預期的 10 筆"

    # 保留全部原始欄位，供下一步轉換成專案格式。
    # 重跑程式時，會更新同名候選檔案。
    samples.to_csv(
        OUTPUT_FILE,
        index=False,
        encoding="utf-8-sig",
    )

    preview_columns = [
        "最大物件編號",
        "物件類型",
        "月租金",
        "坪數",
        "月管理費",
        "押金金額",
    ]

    with pd.option_context(
        "display.unicode.east_asian_width", True,
        "display.unicode.ambiguous_as_wide", True,
    ):
        print("\n挑選出的 10 筆候選樣本：")
        print(
            samples[preview_columns].to_string(
                index=False,
                justify="right",
            )
        )

        # 額外查看第一筆的部分原始欄位。
        # 下一步需要確認它們如何表示缺漏、真假值與座標。
        detail_prefixes = (
            "常見約略地點",
            "押金",
            "需要管理費",
            "月管理費",
            "額外費用_電費",
            "額外費用_水費",
            "可寵",
            "提供家具_洗衣機",
            "提供家具_冰箱",
        )

        detail_columns = [
            column
            for column in samples.columns
            if column.startswith(detail_prefixes)
        ]

        print("\n第一筆樣本的費用、定位與設備原始值：")
        print(samples.loc[0, detail_columns].to_string())

    print(f"\n候選樣本已另存至：{OUTPUT_FILE}")


if __name__ == "__main__":
    main()
