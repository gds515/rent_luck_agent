"""
本檔案主要用於查看原始資料，將原始資料只篩出「文山區」
"""

from pathlib import Path
import pandas as pd

# 從這支程式的位置Path(__file__)找到專案根目錄.resolve().parents[1]。
PROJECT_ROOT = Path(__file__).resolve().parents[1] # 固定資料位置
DATA_FOLDER = (
    PROJECT_ROOT
    / "data"
    / "listings"
    / "raw"
    / "2026-09"
    / "tw-rental-data"
)


def main():
    if not DATA_FOLDER.is_dir():
        print(f"找不到資料夾：{DATA_FOLDER}")
        return

    files = sorted(DATA_FOLDER.glob("202609-deduplicated.csv"))

    print(f"找到 {len(files)} 個 CSV：")
    for file in files:
        print(file.relative_to(DATA_FOLDER))

    if len(files) != 1:
        print("請先確認要讀取哪個 CSV，再繼續。")
        return

    df = pd.read_csv(
        files[0],
        dtype=str,
        encoding="utf-8-sig",
        keep_default_na=False,
    )

    # 看資料有多少欄位、又有哪些欄位
    print(f"\n共有 {len(df.columns)} 個欄位：")
    for column in df.columns:
        print(repr(column))

    # 看下資料有中的這幾種欄位會有什麼資料
    selected = [
        "縣市",
        "鄉鎮市區",
        "月租金",
        "物件類型",
        "坪數",
    ]

    print("\n前 5 筆主要資料：")
    if selected:
        with pd.option_context(
            "display.unicode.east_asian_width", True,
            "display.unicode.ambiguous_as_wide", True,
        ):
            print(
                df[selected].head(5).to_string(
                    index=False,
                    justify="right",
                    col_space=4,
                )
            )
    else:
        print("沒有找到預期欄位，請先確認上面的欄位名稱。")  

    # 查看編碼表，確認「臺北市」與「文山區」分別使用什麼代碼。
    # 找到縣市與鄉鎮市區的編碼表、讀取編碼表。
    # 只顯示含有「臺北」「台北」或「文山」的資料列。
    patterns = ["*縣市*.csv", "*鄉鎮市區*.csv"] # 查看縣市與行政區編碼表。

    for pattern in patterns:
        code_files = sorted(DATA_FOLDER.rglob(pattern))

        if not code_files:
            print(f"\n找不到編碼表：{pattern}")
            continue

        for file in code_files:
            codes = pd.read_csv(
                file,
                dtype=str,
                encoding="utf-8-sig",
                keep_default_na=False,
            )

            print(f"\n編碼表：{file.name}")
            print("欄位名稱：", codes.columns.tolist())

            # 在每個欄位中尋找臺北、台北或文山。
            matched = codes.apply(
                lambda column: column.str.contains(
                    "臺北|台北|文山",
                    na=False,
                )
            ).any(axis=1)

            with pd.option_context(
                "display.unicode.east_asian_width", True,
                "display.unicode.ambiguous_as_wide", True,
            ):
                print(codes.loc[matched].to_string(index=False))

    # 同時符合臺北市與文山區的資料列。
    mask = (
        df["縣市"].str.strip().eq("17")
        & df["鄉鎮市區"].str.strip().eq("1709")
    )

    wenshan = df.loc[mask].copy()

    print(f"\n全部房源筆數：{len(df):,}")
    print(f"文山區房源筆數：{len(wenshan):,}")

    print("\n文山區前 10 筆房源：")

    with pd.option_context(
        "display.unicode.east_asian_width", True,
        "display.unicode.ambiguous_as_wide", True,
    ):
        print(
            wenshan[selected].head(10).to_string(
                index=False,
                justify="right",
                col_space=4,
            )
        )
    
    # 建立處理後資料的存放位置，與 raw 原始資料分開。
    output_folder = PROJECT_ROOT / "data" / "listings" / "processed"

    # 資料夾不存在就建立；已存在則繼續使用。
    output_folder.mkdir(parents=True, exist_ok=True)

    # 檔名標示地區與資料月份，方便辨識。
    output_file = output_folder / "wenshan_202609.csv"

    # 儲存全部文山區資料與全部欄位。
    # utf-8-sig：保留中文，也方便之後用 Excel 開啟。
    # 再次執行時，會更新同一路徑的輸出檔。
    wenshan.to_csv(
        output_file,
        index=False,
        encoding="utf-8-sig",
    )

    # 重新讀取剛存好的檔案，確認它能正常開啟。
    saved = pd.read_csv(
        output_file,
        dtype=str,
        encoding="utf-8-sig",
        keep_default_na=False,
    )

    print(f"\n已另存至：{output_file}")
    print(f"另存後筆數：{len(saved):,}")
    print(f"另存後欄位數：{len(saved.columns)}")

    # 檢查另存前後的筆數與欄位名稱是否一致。
    assert len(saved) == len(wenshan), "另存前後筆數不一致"
    assert saved.columns.tolist() == wenshan.columns.tolist(), \
        "另存前後欄位不一致"

    print("檢查通過：另存前後筆數與欄位一致。")
        
    # 找出房型編碼表，確認每個數字代表哪種房型。
    room_type_files = sorted(
        DATA_FOLDER.rglob("*物件類型*.csv")
    )

    if not room_type_files:
        print("\n找不到物件類型編碼表。")

    for file in room_type_files:
        room_types = pd.read_csv(
            file,
            dtype=str,
            encoding="utf-8-sig",
            keep_default_na=False,
        )

        print(f"\n房型編碼表：{file.name}")

        # 中文欄位按實際寬度對齊。
        with pd.option_context(
            "display.unicode.east_asian_width", True,
            "display.unicode.ambiguous_as_wide", True,
        ):
            print(room_types.to_string(index=False))

    # 統計文山區各房型的筆數，作為挑選樣本的依據。
    print("\n文山區各房型筆數：")
    print(
        wenshan["物件類型"]
        .str.strip()
        .value_counts()
        .sort_index()
        .rename_axis("房型代碼")
        .rename("筆數")
        .to_string()
    )

if __name__ == "__main__":
    main()