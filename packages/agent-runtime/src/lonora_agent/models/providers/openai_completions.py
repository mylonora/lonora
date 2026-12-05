"""OpenAI-compatible Chat Completions SSE."""

import json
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
from lonora_contracts.model_transcript import transform_messages

from ...prompts.runtime_prompt import TOOL_IMAGES_LABEL
from .base import (
    HttpProvider,
    JsonObject,
    MessageAssembly,
    Stop,
    as_dict,
    as_list,
    as_text,
    classify,
    failure,
    image_url,
    system_and_tools,
    token_count,
    tool_id,
)


def openai_effort(level: str) -> str:
    return "high" if level in ("xhigh", "max") else level


def _parts(content: Sequence[TextContent | ImageContent]) -> list[JsonObject]:
    return [
        {"type": "text", "text": part.text}
        if isinstance(part, TextContent)
        else {"type": "image_url", "image_url": {"url": image_url(part)}}
        for part in content
    ]


def _usage(raw: JsonObject) -> Usage:
    detail = as_dict(raw.get("prompt_tokens_details"))
    cached = token_count(detail.get("cached_tokens")) or token_count(
        raw.get("prompt_cache_hit_tokens")
    )
    total = token_count(raw.get("prompt_tokens"))
    return Usage(
        input=max(0, total - cached),
        cache_read=cached,
        output=token_count(raw.get("completion_tokens")),
        raw=raw,
    )


class OpenAICompletions(HttpProvider):
    path = "chat/completions"

    def payload(
        self, model: AgentRunModel, context: LlmContext, options: StreamOptions
    ) -> JsonObject:
        history = transform_messages(context.messages, model, tool_id)
        system, declarations = system_and_tools(history)
        messages: list[JsonObject] = (
            [{"role": "system", "content": "\n\n".join(system)}] if system else []
        )
        attached: list[ImageContent] = []

        def append_user(content: str | list[JsonObject]) -> None:
            if not messages or messages[-1]["role"] != "user":
                messages.append({"role": "user", "content": content})
                return
            previous = messages[-1]["content"]
            if isinstance(previous, str) and isinstance(content, str):
                messages[-1]["content"] = previous + "\n\n" + content
            else:
                left = (
                    _parts([TextContent(text=previous)])
                    if isinstance(previous, str)
                    else as_list(previous)
                )
                right = _parts([TextContent(text=content)]) if isinstance(content, str) else content
                messages[-1]["content"] = [*left, *right]

        def flush_images() -> None:
            if attached:
                append_user(_parts([TextContent(text=TOOL_IMAGES_LABEL), *attached]))
                attached.clear()

        for message in history:
            if isinstance(message, SystemMessage):
                continue
            if isinstance(message, ToolResultMessage):
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": message.tool_call_id,
                        "content": "\n".join(
                            part.text for part in message.content if isinstance(part, TextContent)
                        ),
                    }
                )
                attached.extend(part for part in message.content if isinstance(part, ImageContent))
                continue
            flush_images()
            if isinstance(message, AssistantMessage):
                text = "".join(
                    part.text for part in message.content if isinstance(part, TextContent)
                )
                calls = [
                    {
                        "id": part.id,
                        "type": "function",
                        "function": {"name": part.name, "arguments": json.dumps(part.arguments)},
                    }
                    for part in message.content
                    if isinstance(part, ToolCall)
                ]
                reasoning = "".join(
                    part.thinking
                    for part in message.content
                    if isinstance(part, ThinkingContent) and not part.redacted
                )
                if text or calls:
                    item: JsonObject = {"role": "assistant", "content": text or None}
                    if calls:
                        item["tool_calls"] = calls
                    if reasoning and model.replay_reasoning:
                        item["reasoning_content"] = reasoning
                    messages.append(item)
            else:
                append_user(
                    message.content if isinstance(message.content, str) else _parts(message.content)
                )
        flush_images()
        payload: JsonObject = {
            "model": model.id,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            model.completion_token_parameter: options.max_tokens or model.max_tokens,
        }
        if declarations:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
                for tool in declarations
            ]
        if model.reasoning and options.reasoning and options.reasoning != "off":
            payload["reasoning_effort"] = openai_effort(options.reasoning)
        if model.temperature is not None:
            payload["temperature"] = model.temperature
        return payload

    async def frames(
        self,
        assembly: MessageAssembly,
        events: AsyncIterator[JsonObject | None],
        options: StreamOptions,
    ) -> AsyncIterator[AssistantMessageEvent]:
        stop: Stop | None = None
        yield StreamStart(assembly.snapshot())
        async for event in events:
            if event is None:
                break
            if event.get("error"):
                yield failure(assembly, options, classify(None, event), event)
                return
            raw = as_dict(event.get("usage"))
            if raw:
                assembly.usage = _usage(raw)
            for value in as_list(event.get("choices"))[:1]:
                choice = as_dict(value)
                delta = as_dict(choice.get("delta"))
                reason = as_text(delta.get("reasoning_content") or delta.get("reasoning"))
                if reason:
                    for frame in assembly.text((0, 0), reason, thinking=True):
                        yield frame
                if text := as_text(delta.get("content") or delta.get("refusal")):
                    for frame in assembly.text((0, 1), text):
                        yield frame
                for raw_call in as_list(delta.get("tool_calls")):
                    call = as_dict(raw_call)
                    function = as_dict(call.get("function"))
                    for frame in assembly.tool(
                        (1, token_count(call.get("index"))),
                        identifier=as_text(call.get("id")),
                        name=as_text(function.get("name")),
                        delta=as_text(function.get("arguments")),
                    ):
                        yield frame
                finish = choice.get("finish_reason")
                if finish == "content_filter":
                    yield failure(
                        assembly, options, ModelOutputError("Model provider filtered the response")
                    )
                    return
                if finish is not None:
                    stop = (
                        "length"
                        if finish == "length"
                        else "tool_use"
                        if finish in ("tool_calls", "function_call")
                        else "stop"
                    )
        if stop is not None and not options.signal.is_set():
            for frame in assembly.done(stop):
                yield frame
