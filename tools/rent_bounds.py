"""離線備援的常見租金區間解析；不支援的語句交由使用者補充。"""
import re

_AMOUNT = r"(?:\d[\d,]*(?:\.\d+)?|[一二兩三四五六七八九十]+)(?:\s*(?:萬|万|[kKwW千])\s*(?:\d+(?:\.\d+)?|[一二兩三四五六七八九])?\s*(?:千)?)?"
_DIGITS = {"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _number(text):
    text = text.strip().replace(",", "")
    if text in _DIGITS:
        return float(_DIGITS[text])
    if "十" in text:
        left, _, right = text.partition("十")
        return float((_DIGITS.get(left, 1) * 10) + _DIGITS.get(right, 0))
    return float(text)


def _amount(text):
    text = re.sub(r"\s+", "", text).lower()
    match = re.fullmatch(r"(.+?)(萬|万|w|k|千)(.*)", text)
    if not match:
        return int(_number(text))
    head, unit, tail = match.groups()
    factor = 10000 if unit in ("萬", "万", "w") else 1000
    result = _number(head) * factor
    if tail:
        result += _number(tail.removesuffix("千")) * (1000 if factor == 10000 else 100)
    return int(result)


def parse_rent_bounds(text):
    """回傳明確描述的 rent_budget_min/max；後一輪可單獨覆蓋界線。"""
    result = {}
    for line in text.splitlines():
        # 不將總支出或每人分攤直接誤判為房租範圍。
        if re.search(r"總支出|總預算|含水電|全部加起來|每人", line):
            continue
        found = False
        for m in re.finditer(rf"({_AMOUNT})\s*(?:元|塊)?\s*(?:到|至|~|～|－|—|-)\s*({_AMOUNT})", line):
            if re.match(r"\s*(?:坪|分鐘|小時|人|樓|間)", line[m.end():]):
                continue
            result.update(rent_budget_min=_amount(m.group(1)), rent_budget_max=_amount(m.group(2)))
            found = True
        for m in re.finditer(rf"(?:至少|最低|不低於|下限(?:是|為)?|超過)\s*({_AMOUNT})|({_AMOUNT})\s*(?:元|塊)?\s*(?:以上|起跳)", line):
            if re.match(r"\s*(?:坪|分鐘|小時|人|樓|間)", line[m.end():]):
                continue
            result["rent_budget_min"] = _amount(m.group(1) or m.group(2)) + (1 if m.group(0).startswith("超過") else 0)
            found = True
        for m in re.finditer(rf"(?:最多|最高|不超過|上限(?:是|為)?)\s*({_AMOUNT})|({_AMOUNT})\s*(?:元|塊)?\s*(?:以下|以內|之內)", line):
            if re.match(r"\s*(?:坪|分鐘|小時|人|樓|間)", line[m.end():]):
                continue
            result["rent_budget_max"] = _amount(m.group(1) or m.group(2))
            found = True
        if not found:
            # 備援只接受明確預算或純金額，避免將通勤、坪數當成租金。
            m = re.search(rf"(?:預算|月租|租金|房租)\s*(?:是|為|約|大約)?\s*({_AMOUNT})", line)
            if not m:
                m = re.fullmatch(rf"\s*({_AMOUNT})\s*(?:元|塊)?\s*", line)
            if m:
                result["rent_budget_max"] = _amount(m.group(1))
    return result
