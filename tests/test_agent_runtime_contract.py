from decimal import Decimal

import pytest
from lonora_contracts.agent_errors import AccountModelError, ModelError, sanitize_sensitive_text
from lonora_contracts.agent_messages import AssistantMessage, Message, TextContent, ToolCall, Usage
from lonora_contracts.agent_runtime import (
    AgentUsage,
    ConnectorTool,
    RuntimeEvent,
    TurnCheckpoint,
    YieldedEvent,
)
from pydantic import TypeAdapter, ValidationError


def test_model_message_round_trip_keeps_tool_identity() -> None:
    call = ToolCall(
        id="runtime-call",
        name="read_record",
        arguments={"id": "الصافي"},
        provider_call_id="original",
    )
    message = AssistantMessage(
        content=[TextContent(text="Reading"), call],
        api="responses",
        provider="fixture",
        model="fixture",
        usage=Usage(),
        stop_reason="tool_use",
        timestamp=123,
    )
    codec = TypeAdapter(Message)
    decoded = codec.validate_json(codec.dump_json(message))
    assert decoded == message
    assert isinstance(decoded, AssistantMessage)
    assert decoded.content[-1] == call


def test_thinking_event_never_contains_reasoning_text() -> None:
    codec = TypeAdapter(RuntimeEvent)
    event = codec.validate_python({"type": "thinking", "active": True})
    assert codec.dump_python(event) == {"type": "thinking", "active": True}
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        codec.validate_python({"type": "thinking", "active": True, "text": "hidden"})


def test_checkpoint_event_keeps_callback_out_of_data() -> None:
    checkpoint = TurnCheckpoint(
        provider="fixture",
        model="fixture",
        system_prompt="",
        pending_tool_call_id="tool-1",
        messages=[],
        execution_mode="sequential",
    )
    answers: list[bool] = []
    event = YieldedEvent(checkpoint=checkpoint, answer=answers.append)
    event.answer(True)
    assert answers == [True]
    assert event.model_dump()["checkpoint"]["pending_tool_call_id"] == "tool-1"
    assert "answer" not in event.model_dump()


def test_usage_distinguishes_unreported_tokens_from_zero() -> None:
    usage = AgentUsage(
        input_tokens=0, cost_usd=Decimal("0.000002"), cost_source="deployment-tariff"
    )
    assert usage.input_tokens == 0
    assert usage.output_tokens is None
    assert usage.model_dump(mode="json")["cost_usd"] == "0.000002"


def test_tool_declaration_requires_an_object_schema_and_a_sanitized_name() -> None:
    data = {
        "name": "read_record",
        "label": "Read record",
        "description": "Read one record.",
        "parameters": {"type": "object"},
        "execution_mode": "parallel",
        "connector": "fixture",
        "category": "files",
        "consequential": False,
        "mutates_money": False,
    }
    assert ConnectorTool.model_validate(data).name == "read_record"
    with pytest.raises(ValidationError, match="tool_parameters_must_be_an_object_schema"):
        ConnectorTool.model_validate({**data, "parameters": {"type": "array"}})
    with pytest.raises(ValidationError, match="String should match pattern"):
        ConnectorTool.model_validate({**data, "name": "read record"})


def test_model_errors_keep_credentials_out_of_the_exception() -> None:
    message = (
        "Key sk-fixture-abcdef rejected, Bearer fixture-secret, "
        'token eyJfixture.eyJbody.signature, "password":"phrase with spaces"'
    )
    error = AccountModelError(message)
    assert isinstance(error, ModelError)
    assert str(error) == sanitize_sensitive_text(message)
    for value in ("sk-fixture", "fixture-secret", "eyJfixture", "phrase with spaces"):
        assert value not in str(error)
