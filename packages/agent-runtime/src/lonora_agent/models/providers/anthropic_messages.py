"""Anthropic Messages SSE with signed thinking and prompt-cache usage."""

from collections.abc import AsyncIterator, Sequence

from lonora_contracts.agent_errors import ModelOutputError
from lonora_contracts.agent_messages import (
    AssistantMessage,
    ImageContent,
    SystemMessage,
    TextContent,
    ThinkingContent,
    ToolCall,
    ToolResultMessage,
    Usage,
)
from lonora_contracts.model_stream import (
    AgentRunModel,
    AssistantMessageEvent,
    LlmContext,
    StreamOptions,
    StreamStart,
)
from lonora_contracts.model_transcript import split_error_tool_result_images, transform_messages

from .base import (
    HttpProvider,
    JsonObject,
    MessageAssembly,
    Stop,
    as_dict,
    as_text,
    classify,
    failure,
    system_and_tools,
    token_count,
    tool_id,
)

# Pi 1.7.0 defaults, verified in dist/api/simple-options.js.
_BUDGET = {
    "minimal": 1024,
    "low": 2048,
    "medium": 8192,
    "high": 16384,
    "xhigh": 16384,
    "max": 16384,
}


def _visible(content: Sequence[TextContent | ImageContent]) -> list[JsonObject]:
    return [
        {"type": "text", "text": part.text}
        if isinstance(part, TextContent)
        else {
            "type": "image",
            "source": {"type": "base64", "media_type": part.mime_type, "data": part.data},
        }
        for part in content
        if not isinstance(part, TextContent) or part.text
    ]


def _assistant(message: AssistantMessage) -> list[JsonObject]:
    parts: list[JsonObject] = []
    for block in message.content:
        if isinstance(block, TextContent) and block.text:
            parts.append({"type": "text", "text": block.text})
        elif isinstance(block, ToolCall):
            parts.append(
                {"type": "tool_use", "id": block.id, "name": block.name, "input": block.arguments}
            )
        elif isinstance(block, ThinkingContent) and block.signature:
            if block.redacted:
                parts.append({"type": "redacted_thinking", "data": block.signature})
            else:
                parts.append(
                    {"type": "thinking", "thinking": block.thinking, "signature": block.signature}
                )
    return parts


def _usage(raw: JsonObject) -> Usage:
    return Usage(
        input=token_count(raw.get("input_tokens")),
        output=token_count(raw.get("output_tokens")),
        cache_read=token_count(raw.get("cache_read_input_tokens")),
        cache_write=token_count(raw.get("cache_creation_input_tokens")),
        raw=dict(raw),
    )


class AnthropicMessages(HttpProvider):
    path = "messages"
    request_id_header = "request-id"

    def headers(self, key: str) -> dict[str, str]:
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}

    def payload(
        self, model: AgentRunModel, context: LlmContext, options: StreamOptions
    ) -> JsonObject:
        history = transform_messages(context.messages, model, tool_id)
        prompt, declarations = system_and_tools(history)
        system: list[JsonObject] = [{"type": "text", "text": line} for line in prompt]
        tools: list[JsonObject] = [
            {"name": tool.name, "description": tool.description, "input_schema": tool.parameters}
            for tool in declarations
        ]
        turns: list[JsonObject] = []
        attached: list[JsonObject] = []

        def append(role: str, parts: list[JsonObject]) -> None:
            if parts:
                if turns and turns[-1]["role"] == role:
                    turns[-1]["content"].extend(parts)
                else:
                    turns.append({"role": role, "content": list(parts)})

        for message in history:
            if isinstance(message, SystemMessage):
                continue
            if isinstance(message, ToolResultMessage):
                split = split_error_tool_result_images(message)
                append(
                    "user",
                    [
                        {
                            "type": "tool_result",
                            "tool_use_id": message.tool_call_id,
                            "content": _visible(split.content if split else message.content),
                            "is_error": message.is_error,
                        }
                    ],
                )
                if split:
                    attached.extend(_visible([TextContent(text=split.caption), *split.images]))
            else:
                append("user", attached)
                attached.clear()
                if isinstance(message, AssistantMessage):
                    append("assistant", _assistant(message))
                else:
                    content = (
                        [TextContent(text=message.content)]
                        if isinstance(message.content, str)
                        else message.content
                    )
                    append("user", _visible(content))
        append("user", attached)
        if options.cache_retention in ("short", "long"):
            marker = {
                "type": "ephemeral",
                **({"ttl": "1h"} if options.cache_retention == "long" else {}),
            }
            if system:
                system[-1]["cache_control"] = marker
            if tools:
                tools[-1]["cache_control"] = marker
            latest = next(
                (turn["content"][-1] for turn in reversed(turns) if turn["role"] == "user"), None
            )
            if latest is not None:
                latest["cache_control"] = marker
        maximum = options.max_tokens or model.max_tokens
        payload: JsonObject = {
            "model": model.id,
            "system": system,
            "messages": turns,
            "max_tokens": maximum,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
        effort = options.reasoning
        if model.reasoning and effort is not None and effort in _BUDGET:
            if model.adaptive_thinking:
                payload["thinking"] = {"type": "adaptive"}
                payload["output_config"] = {
                    "effort": "max"
                    if effort in {"xhigh", "max"}
                    else "low"
                    if effort == "minimal"
                    else effort
                }
            elif maximum >= 2048:
                payload["thinking"] = {
                    "type": "enabled",
                    "budget_tokens": min(_BUDGET[effort], maximum - 1024),
                }
        if model.temperature is not None and "thinking" not in payload:
            payload["temperature"] = model.temperature
        return payload

    async def frames(
        self,
        assembly: MessageAssembly,
        events: AsyncIterator[JsonObject | None],
        options: StreamOptions,
    ) -> AsyncIterator[AssistantMessageEvent]:
        raw: JsonObject = {}
        stop: Stop = "stop"
        yield StreamStart(assembly.snapshot())
        async for event in events:
            if event is None:
                return
            kind = event.get("type")
            key = (token_count(event.get("index")), 0)
            frames: list[AssistantMessageEvent] = []
            if kind == "error":
                yield failure(assembly, options, classify(None, event), event)
                return
            if kind == "message_start":
                raw.update(as_dict(as_dict(event.get("message")).get("usage")))
                assembly.usage = _usage(raw)
            elif kind == "message_delta":
                raw.update(as_dict(event.get("usage")))
                assembly.usage = _usage(raw)
                reason = as_dict(event.get("delta")).get("stop_reason")
                if reason in ("refusal", "sensitive"):
                    yield failure(
                        assembly, options, ModelOutputError("Model provider declined the response")
                    )
                    return
                stop = (
                    "length"
                    if reason == "max_tokens"
                    else "tool_use"
                    if reason == "tool_use"
                    else "stop"
                )
            elif kind == "content_block_start":
                block = as_dict(event.get("content_block"))
                block_type = block.get("type")
                if block_type == "text":
                    frames = [assembly.start(key, TextContent(text=as_text(block.get("text"))))]
                elif block_type == "tool_use":
                    frames = [
                        assembly.start(
                            key,
                            ToolCall(
                                id=as_text(block.get("id")),
                                name=as_text(block.get("name")),
                                arguments=as_dict(block.get("input")),
                            ),
                        )
                    ]
                elif block_type in ("thinking", "redacted_thinking"):
                    frames = [
                        assembly.start(
                            key,
                            ThinkingContent(
                                thinking=as_text(block.get("thinking")),
                                signature=as_text(block.get("signature") or block.get("data"))
                                or None,
                                redacted=block_type == "redacted_thinking",
                            ),
                        )
                    ]
            elif kind == "content_block_delta":
                delta = as_dict(event.get("delta"))
                event_type = delta.get("type")
                if event_type == "text_delta":
                    frames = assembly.text(key, as_text(delta.get("text")))
                elif event_type == "thinking_delta":
                    frames = assembly.text(key, as_text(delta.get("thinking")), thinking=True)
                elif event_type == "input_json_delta":
                    frames = assembly.tool(key, delta=as_text(delta.get("partial_json")))
                elif event_type == "signature_delta" and isinstance(
                    part := assembly.blocks.get(key), ThinkingContent
                ):
                    assembly.blocks[key] = part.model_copy(
                        update={
                            "signature": (part.signature or "") + as_text(delta.get("signature"))
                        }
                    )
            elif kind == "content_block_stop":
                frames = assembly.end(key)
            elif kind == "message_stop":
                for frame in assembly.done(stop):
                    yield frame
                return
            for frame in frames:
                yield frame
