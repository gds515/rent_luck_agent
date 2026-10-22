"""確認 data/ 裡每個 JSON 都符合 json_schemas/ 的格式。"""
import validate_examples


def test_all_data_files_match_schema():
    assert validate_examples.main() == 0
