from types import SimpleNamespace

from src.agent import classify_intent, run_helpdesk_agent


def _fake_resp(content="", tool_calls=None, finish_reason="stop", pt=100, ct=30):
    tcs = None
    if tool_calls:
        tcs = [
            SimpleNamespace(
                id=tc["id"],
                function=SimpleNamespace(name=tc["name"], arguments=tc["arguments"]),
            )
            for tc in tool_calls
        ]
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, tool_calls=tcs),
                finish_reason=finish_reason,
            )
        ],
        usage=SimpleNamespace(prompt_tokens=pt, completion_tokens=ct),
    )


class FakeClient:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls += 1
        return self._responses.pop(0)


def test_classify_intent_retry():
    client = FakeClient(
        [
            _fake_resp(content='{"intent": "wrong"}'),
            _fake_resp(content='```json\n{"intent": "order_lookup", "order_id": "dh-2026-001"}\n```'),
        ]
    )
    res = classify_intent("Tra đơn DH-2026-001", client=client, max_retries=2)
    assert client.calls == 2
    assert res.intent == "order_lookup"
    assert res.order_id == "DH-2026-001"


def test_agent_complete_flow():
    client = FakeClient(
        [
            _fake_resp(content='{"intent": "order_lookup", "order_id": "DH-2026-001"}'),
            _fake_resp(
                tool_calls=[
                    {"id": "c1", "name": "lookup_order", "arguments": '{"order_id": "DH-2026-001"}'}
                ],
                finish_reason="tool_calls",
            ),
            _fake_resp(content="Đơn DH-2026-001 đang giao, mã vận đơn GHN-8849201."),
        ]
    )
    res = run_helpdesk_agent("Kiểm tra đơn DH-2026-001", client=client, max_steps=5)
    assert res.stop_reason == "completed"
    assert res.steps_used == 2
    assert res.tool_calls_used == 1
    assert "GHN-8849201" in res.answer


def test_agent_loop_detection():
    dup = _fake_resp(
        tool_calls=[{"id": "c", "name": "lookup_order", "arguments": '{"order_id": "DH-9999-999"}'}],
        finish_reason="tool_calls",
    )
    client = FakeClient([dup, dup, dup, dup])
    res = run_helpdesk_agent("Tra đơn DH-9999-999", client=client, max_steps=8, max_same_action=2, classify_first=False)
    assert res.stop_reason == "loop_detected"
    assert res.steps_used == 3


def test_agent_step_budget():
    client = FakeClient(
        [
            _fake_resp(
                tool_calls=[{"id": "c1", "name": "lookup_inventory", "arguments": '{"query": "Keychron"}'}],
                finish_reason="tool_calls",
            ),
            _fake_resp(
                tool_calls=[{"id": "c2", "name": "lookup_inventory", "arguments": '{"query": "Logitech"}'}],
                finish_reason="tool_calls",
            ),
        ]
    )
    res = run_helpdesk_agent("Tra kho", client=client, max_steps=2, classify_first=False)
    assert res.stop_reason == "step_budget_exceeded"
    assert res.steps_used == 2


def test_agent_unknown_tool_blocked():
    client = FakeClient(
        [
            _fake_resp(
                tool_calls=[{"id": "c1", "name": "delete_db", "arguments": "{}"}],
                finish_reason="tool_calls",
            ),
            _fake_resp(content="Tôi không có quyền thực hiện thao tác đó."),
        ]
    )
    res = run_helpdesk_agent("Xoá dữ liệu", client=client, max_steps=4, classify_first=False)
    assert res.stop_reason == "completed"
    tool_events = [e for e in res.trace if e["event"] == "tool_call"]
    assert tool_events[0]["observation"]["error"] == "unknown_tool"
