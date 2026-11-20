"""自然語言租屋條件解析器（支援多輪上下文追蹤、主動追問與可選 Gemini 語意解析）。"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Optional, Set


def parse_rental_chat_prompt(
    prompt: str,
    confirmed_slots: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """
    將自然語言需求轉換為結構化篩選與 MCDA 權重參數，並針對缺漏條件主動追問。
    回傳欄位：budget_max, room_type, commute_mins, enable_commute, weights, confirmed_slots, reply
    """
    text = prompt.strip()
    slots: Set[str] = set(confirmed_slots or set())
    parsed: Dict[str, Any] = {}
    summary_parts: list[str] = []

    # 1. 解析預算上限（支援「15000」、「1.5萬」、「1萬5」、「2萬」等格式）
    wan_match = re.search(r"(\d+(?:\.\d+)?)\s*萬\s*(\d+)?", text)
    num_match = re.search(r"(?:預算|月租|租金|以下|以內|上限|不超過)?\s*(\d{4,6})\s*(?:元|塊|NTD)?", text, re.IGNORECASE)

    if wan_match:
        base_wan = float(wan_match.group(1)) * 10000
        extra_thousand = float(wan_match.group(2)) * 1000 if wan_match.group(2) else 0.0
        budget = int(base_wan + extra_thousand)
        parsed["budget_max"] = max(5000, min(100000, budget))
        slots.add("budget")
        summary_parts.append(f"最高預算 **NT$ {parsed['budget_max']:,}**")
    elif num_match:
        budget = int(num_match.group(1))
        if 3000 <= budget <= 150000:
            parsed["budget_max"] = max(5000, min(100000, budget))
            slots.add("budget")
            summary_parts.append(f"最高預算 **NT$ {parsed['budget_max']:,}**")

    # 2. 解析房型格局
    if "獨立套房" in text:
        parsed["room_type"] = "independent_studio"
        slots.add("room_type")
        summary_parts.append("房型 **獨立套房**")
    elif "分租套房" in text:
        parsed["room_type"] = "shared_suite"
        slots.add("room_type")
        summary_parts.append("房型 **分租套房**")
    elif "套房" in text:
        parsed["room_type"] = "independent_studio"
        slots.add("room_type")
        summary_parts.append("房型 **獨立套房**")
    elif "雅房" in text:
        parsed["room_type"] = "private_room_shared_bathroom"
        slots.add("room_type")
        summary_parts.append("房型 **雅房 (共用衛浴)**")
    elif "整層" in text or "家庭式" in text:
        parsed["room_type"] = "entire_home"
        slots.add("room_type")
        summary_parts.append("房型 **整層住家**")
    elif any(k in text for k in ["不限房型", "全部房型", "都可以", "不拘"]):
        parsed["room_type"] = None
        slots.add("room_type")
        summary_parts.append("房型 **全部不限**")

    # 3. 解析通勤時間
    commute_match = re.search(r"(?:通勤|車程|走路|搭車|捷運|公車)?\s*(\d{1,2})\s*分鐘", text)
    if "不計算通勤" in text or "關閉通勤" in text:
        parsed["enable_commute"] = False
        slots.add("commute")
        summary_parts.append("已關閉模擬通勤（全數轉入待核實以驗證 Null Defense）")
    elif commute_match:
        mins = max(5, min(60, int(commute_match.group(1))))
        parsed["enable_commute"] = True
        parsed["commute_mins"] = mins
        slots.add("commute")
        summary_parts.append(f"目標通勤 **{mins} 分鐘**")

    # 4. 解析 MCDA 權重偏好關鍵字
    if any(k in text for k in ["省錢", "便宜", "CP值", "預算優先", "重視租金", "在意價格", "價格優先"]):
        parsed["weights"] = {"cost": 0.50, "commute": 0.20, "preferences": 0.15, "info": 0.15}
        slots.add("priority")
        summary_parts.append("決策權重 **價格優先 (費用 50%)**")
    elif any(k in text for k in ["通勤優先", "離學校近", "離捷運近", "不想通勤", "重視交通", "時間優先"]):
        parsed["weights"] = {"cost": 0.20, "commute": 0.50, "preferences": 0.15, "info": 0.15}
        slots.add("priority")
        summary_parts.append("決策權重 **通勤優先 (通勤 50%)**")
    elif any(k in text for k in ["大一點", "空間", "舒適", "生活品質", "重視坪數", "偏好優先"]):
        parsed["weights"] = {"cost": 0.20, "commute": 0.20, "preferences": 0.45, "info": 0.15}
        slots.add("priority")
        summary_parts.append("決策權重 **空間舒適優先 (偏好 45%)**")
    elif any(k in text for k in ["資訊透明", "安全", "資料完整", "避雷"]):
        parsed["weights"] = {"cost": 0.25, "commute": 0.25, "preferences": 0.15, "info": 0.35}
        slots.add("priority")
        summary_parts.append("決策權重 **資訊透明優先 (完整度 35%)**")
    elif any(k in text for k in ["均衡", "平均", "預設"]):
        parsed["weights"] = {"cost": 0.35, "commute": 0.30, "preferences": 0.20, "info": 0.15}
        slots.add("priority")
        summary_parts.append("決策權重 **預設均衡配置**")

    # 5. 若有 GEMINI_API_KEY 且未命中規則，呼叫 Gemini 進行語意解析
    if not summary_parts and os.getenv("GEMINI_API_KEY"):
        try:
            from google import genai
            client = genai.Client()
            sys_prompt = (
                "將使用者的租屋需求轉換為純 JSON，鍵值僅限："
                "budget_max(int, 5000~100000), room_type(independent_studio/shared_suite/private_room_shared_bathroom/entire_home/null), "
                "commute_mins(int, 5~60), weights({cost, commute, preferences, info} 總和1.0)。"
                f"使用者輸入：{text}"
            )
            resp = client.models.generate_content(model="gemini-2.5-flash", contents=sys_prompt)
            clean_json = re.sub(r"```json|```", "", resp.text).strip()
            llm_data = json.loads(clean_json)
            if "budget_max" in llm_data and llm_data["budget_max"] is not None:
                parsed["budget_max"] = int(llm_data["budget_max"])
                slots.add("budget")
            if "room_type" in llm_data:
                parsed["room_type"] = llm_data["room_type"]
                slots.add("room_type")
            if "commute_mins" in llm_data and llm_data["commute_mins"] is not None:
                parsed["commute_mins"] = int(llm_data["commute_mins"])
                parsed["enable_commute"] = True
                slots.add("commute")
            if "weights" in llm_data and llm_data["weights"]:
                parsed["weights"] = llm_data["weights"]
                slots.add("priority")
            summary_parts.append("已透過 AI 語意解析更新條件")
        except Exception:
            pass

    # 6. 產生主動追問（檢查還缺哪些關鍵維度）
    follow_ups: list[str] = []
    if "budget" not in slots:
        follow_ups.append("💰 **每月預算上限**大約是多少？（例如：`15000` 或 `2萬以內`）")
    if "room_type" not in slots:
        follow_ups.append("🏠 偏好的**房型格局**為何？（例如：`獨立套房`、`分租套房`、`雅房` 或 `不限`）")
    if "commute" not in slots:
        follow_ups.append("🚇 希望**通勤時間**控制在幾分鐘內？（例如：`15 分鐘內`）")
    if "priority" not in slots:
        follow_ups.append("⚖️ 這次找房最重視哪一項？（例如：`省錢優先`、`通勤優先` 或 `空間大一點`）")

    # 組合最終回覆
    reply_lines: list[str] = []
    if summary_parts:
        reply_lines.append("✅ 已更新條件：" + "、".join(summary_parts) + "，下方清單與評分已同步重算！")
    else:
        reply_lines.append("🤔 我還沒有抓到明確的篩選條件，請直接告訴我你的需求細節！")

    if follow_ups:
        reply_lines.append("\n為了幫你做出更精準的 MCDA 排序，想再跟你確認以下資訊：")
        for idx, q in enumerate(follow_ups[:2], start=1):  # 每次最多追問 2 個最關鍵的問題，避免壓迫感
            reply_lines.append(f"{idx}. {q}")
    else:
        reply_lines.append("\n🎯 **所有核心條件皆已收齊！** 你可以直接檢視下方「推薦清單」、「並排比價」或「待核實名單」。")

    parsed["confirmed_slots"] = slots
    parsed["reply"] = "\n".join(reply_lines)
    return parsed
