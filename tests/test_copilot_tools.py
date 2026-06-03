from src.copilot_tools import CopilotTools, TOOL_SCHEMAS, TOOL_NAMES
from src.llm_client import LLMClient


def test_full_tool_workflow(wheel_spec_dict):
    t = CopilotTools()
    authored = t.author_component(wheel_spec_dict)
    assert authored["ok"] is True
    assert authored["validation"]["ok"] is True
    assert t.validate_arxml()["ok"] is True
    assert "WheelSpeed" in t.explain_arxml()["description"]
    stubs = t.generate_c_stubs()
    assert stubs["ok"] is True
    misra = t.check_misra()
    assert misra["ok"] is True
    assert misra["compliant"] is True


def test_author_rejects_bad_spec():
    t = CopilotTools()
    out = t.author_component({"interfaces": [{"name": "I", "kind": "sender-receiver",
                                              "elements": [{"name": "x", "type": "bogus"}]}]})
    assert out["ok"] is False
    assert "error" in out


def test_tools_need_workspace_state():
    t = CopilotTools()
    assert t.validate_arxml()["ok"] is False      # nothing authored yet
    assert t.generate_c_stubs()["ok"] is False
    assert t.check_misra()["ok"] is False


def test_dispatch_unknown_tool():
    t = CopilotTools()
    assert "error" in t.dispatch("does_not_exist")


def test_schema_well_formed():
    for s in TOOL_SCHEMAS:
        assert s["type"] == "function"
        fn = s["function"]
        assert fn["name"] in TOOL_NAMES
        assert "description" in fn and "parameters" in fn


def test_agentic_loop_authors_then_stubs(wheel_spec_dict, monkeypatch):
    """Model authors a component, then generates stubs, then answers."""
    tools = CopilotTools()
    client = LLMClient(model="fake")

    responses = [
        {"message": {"role": "assistant", "content": "",
                     "tool_calls": [{"function": {
                         "name": "author_component",
                         "arguments": {"spec": wheel_spec_dict}}}]},
         "prompt_eval_count": 60, "eval_count": 8, "eval_duration": 100_000_000},
        {"message": {"role": "assistant", "content": "",
                     "tool_calls": [{"function": {
                         "name": "generate_c_stubs", "arguments": {}}}]},
         "prompt_eval_count": 70, "eval_count": 4, "eval_duration": 80_000_000},
        {"message": {"role": "assistant",
                     "content": "Created WheelSpeed with valid ARXML and generated its C stubs."},
         "prompt_eval_count": 90, "eval_count": 16, "eval_duration": 200_000_000},
    ]
    seq = {"i": 0}

    def fake_chat(messages, tools=None):
        r = responses[seq["i"]]
        seq["i"] += 1
        return r

    monkeypatch.setattr(client, "_chat", fake_chat)

    messages = [{"role": "system", "content": "sys"},
                {"role": "user", "content": "make WheelSpeed and show the C"}]
    answer, metrics = client.run_turn(messages, TOOL_SCHEMAS, tools.dispatch)

    assert "WheelSpeed" in answer
    assert metrics.tool_calls == ["author_component", "generate_c_stubs"]
    assert metrics.rounds == 3
    # workspace really was populated by the tool calls
    assert tools.ws.spec is not None
    assert tools.ws.source is not None
