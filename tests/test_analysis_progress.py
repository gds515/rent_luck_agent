from services.analysis_progress import initial_progress, update_progress, render_progress


def test_parallel_steps_track_actual_completion():
    progress = initial_progress()
    update_progress(progress, "requirement", {"agent_statuses": {"requirement": "completed"}}, {"workflow_status": "running"})
    update_progress(progress, "discovery", {"agent_statuses": {"discovery": "completed"}}, {"workflow_status": "running", "listings": [1]})
    assert progress["cost_commute"] == progress["risk"] == "running"
    update_progress(progress, "risk", {"risk_status": {"risk": "completed"}}, {})
    assert progress["comparison"] == "waiting" and progress["cost_commute"] == "running"
    update_progress(progress, "cost_commute", {"cost_status": {"cost_commute": "partial"}}, {})
    assert progress["cost_commute"] == "done_incomplete" and progress["comparison"] == "running"
    assert "已完成・資料待確認" in render_progress(progress)


def test_cost_errors_still_show_partial_failure():
    progress = initial_progress()
    update_progress(progress, "cost_commute", {"cost_status": {"cost_commute": "partial"},
                                                "cost_errors": ["路線查詢失敗"]}, {})
    assert progress["cost_commute"] == "partial_error"
    assert "部分查詢失敗" in render_progress(progress)


def test_missing_input_marks_remaining_steps_skipped():
    progress = initial_progress()
    update_progress(progress, "requirement", {"workflow_status": "needs_input"}, {"workflow_status": "needs_input"})
    update_progress(progress, "finish", {}, {})
    assert progress["requirement"] == "needs_input"
    assert all(progress[name] == "skipped" for name in ("discovery", "cost_commute", "risk", "comparison"))
    assert "需要補充" in render_progress(progress, finished=True)
