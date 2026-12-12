"""Clarify optional housing preferences before starting the search."""
import re

UNRESTRICTED = r"(?:不限|不拘|都可以|皆可|沒(?:有)?(?:特別)?(?:要求|限制)|無(?:要求|限制))"


def unanswered_preferences(raw_input, requirement):
    """Return questions for preferences neither specified nor explicitly unrestricted."""
    room_answered = requirement.room_type not in (None, "unknown")
    commute_answered = requirement.commute_max_minutes is not None or requirement.transport_mode is not None
    lines = [line.strip() for line in raw_input.splitlines() if line.strip()]
    for line in lines:
        if re.search(rf"(?:房型|房間類型|格局).{{0,8}}{UNRESTRICTED}", line):
            room_answered = True
        if re.search(rf"(?:通勤|交通|交通方式|交通工具|路程).{{0,8}}{UNRESTRICTED}", line):
            commute_answered = True
        if re.fullmatch(rf"(?:兩項|兩個|全部|都)?\s*{UNRESTRICTED}[。！!\s]*", line) and len(lines) > 1:
            room_answered = commute_answered = True
    questions = []
    if not room_answered:
        questions.append("想要什麼房型？例如獨立套房、雅房，或房型不限。")
    if not commute_answered:
        questions.append("對通勤時間或交通方式有要求嗎？例如機車 20 分鐘內，或通勤不限。")
    return questions
