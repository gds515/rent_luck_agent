"""Render the actual LangGraph node progress for the chat interface."""
from html import escape

STEPS = (("requirement", "解析租屋需求"), ("discovery", "篩選合適房源"),
         ("cost_commute", "計算成本與通勤"), ("risk", "檢查租屋風險"),
         ("comparison", "比較與產生推薦"))


def initial_progress():
    return {name: "waiting" for name, _ in STEPS} | {"requirement": "running"}


def update_progress(progress, node, updates, state):
    if node in progress:
        status_source = {"cost_commute": "cost_status", "risk": "risk_status"}.get(node, "agent_statuses")
        status = updates.get(status_source, {}).get(node, "completed")
        if node in ("requirement", "discovery") and updates.get("workflow_status") in ("failed", "needs_input"):
            status = updates["workflow_status"]
        progress[node] = {"completed": "done", "partial": "partial", "failed": "failed",
                          "needs_input": "needs_input"}.get(status, "done")
        if node == "cost_commute" and status == "partial":
            progress[node] = "partial_error" if updates.get("cost_errors") else "done_incomplete"
    if node == "requirement" and state.get("workflow_status") == "running":
        progress["discovery"] = "running"
    if node == "discovery" and state.get("workflow_status") == "running" and state.get("listings"):
        progress["cost_commute"] = progress["risk"] = "running"
    if node in ("cost_commute", "risk") and all(progress[k] not in ("waiting", "running") for k in ("cost_commute", "risk")):
        progress["comparison"] = "running"
    if node == "finish":
        for name in progress:
            if progress[name] in ("waiting", "running"):
                progress[name] = "skipped"
    return progress


def render_progress(progress, *, finished=False):
    labels = {"waiting": ("●", "等待中"), "running": ("◌", "分析中"), "done": ("✓", "已完成"),
              "partial": ("!", "部分完成"), "failed": ("!", "分析失敗"),
              "done_incomplete": ("✓", "已完成・資料待確認"), "partial_error": ("!", "部分查詢失敗"),
              "needs_input": ("?", "需要補充"), "skipped": ("–", "未執行")}
    completed = sum(progress[name] in ("done", "done_incomplete", "partial", "partial_error", "failed", "needs_input") for name, _ in STEPS)
    heading = "房源分析已結束" if finished else "AI 正在為你分析合適的房源"
    rows = []
    for name, label in STEPS:
        status = progress[name]
        icon, status_label = labels[status]
        rows.append(f'<div class="analysis-row {status}"><span class="analysis-step"><span class="analysis-icon">{icon}</span>{escape(label)}</span><span class="analysis-status">{status_label}</span></div>')
    return (f'<div class="analysis-card"><div class="analysis-header"><span class="analysis-logo">✦</span>'
            f'<div><strong>{heading}</strong><div class="analysis-subtitle">綜合評估租屋條件、成本與潛在風險</div></div></div>'
            f'<div class="analysis-track"><div class="analysis-fill" style="width:{completed * 20}%"></div></div>'
            f'{"".join(rows)}</div>')
