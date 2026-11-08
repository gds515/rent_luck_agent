"""建立本機 SQLite 資料庫與資料表，可安全重複執行。"""
import argparse

from services.database import DEFAULT_DB_PATH, count_listings, initialize_database


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=DEFAULT_DB_PATH)
    args = parser.parse_args()
    initialize_database(args.db)
    print(f"資料庫已初始化：{args.db}；現有房源 {count_listings(args.db)} 筆")


if __name__ == "__main__":
    main()
