"""Agent self-metrics exposition (Prometheus text format)."""

from app import metrics as m


def test_render_returns_prometheus_text():
    body, ctype = m.render()
    assert ctype
    assert b"ai_agent_ticks_total" in body
    assert b"ai_agent_plan_valid_total" in body
