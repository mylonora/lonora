"""Stateless OpenAI Responses SSE with encrypted reasoning continuity."""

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
from .openai_completions import openai_effort


def _input_parts(content: Sequence[TextContent | ImageContent]) -> list[JsonObject]:
    return [
        {"type": "input_text", "text": part.text}
        if isinstance(part, TextContent)
        else {"type": "input_image", "image_url": image_url(part), "detail": "auto"}
        for part in content
    ]


def _reasoning_item(part: ThinkingContent) -> JsonObject | None:
    if not part.signature:
        return None
    try:
        signature = as_dict(json.loads(part.signature))
    except ValueError:
        return None
    identifier = as_text(signature.get("id"))
    encrypted = as_text(signature.get("encrypted_content"))
    if not identifier or not encrypted:
        return None
    return {
        "type": "reasoning",
        "id": identifier,
        "encrypted_content": encrypted,
        "summary": [{"type": "summary_text", "text": part.thinking}] if part.thinking else [],
    }


def _usage(raw: JsonObject) -> Usage:
    cached = token_count(as_dict(raw.get("input_tokens_details")).get("cached_tokens"))
    return Usage(
        input=max(0, token_count(raw.get("input_tokens")) - cached),
        cache_read=cached,
        output=token_count(raw.get("output_tokens")),
        raw=raw,
    )


class OpenAIResponses(HttpProvider):
    path = "responses"

    def payload(
        self, model: AgentRunModel, context: LlmContext, options: StreamOptions
    ) -> JsonObject:
        history = transform_messages(context.messages, model, tool_id)
        system, declarations = system_and_tools(history)
        items: list[JsonObject] = []
        for message in history:
            if isinstance(message, SystemMessage):
                continue
            if isinstance(message, ToolResultMessage):
                output: str | list[JsonObject]
                if any(isinstance(part, ImageContent) for part in message.content):
                    output = _input_parts(message.content)
                else:
                    output = "\n".join(
                        part.text for part in message.content if isinstance(part, TextContent)
                    )
                items.append(
                    {
                        "type": "function_call_output",
                        "call_id": message.tool_call_id,
                        "output": output,
                    }
                )
            elif isinstance(message, AssistantMessage):
                for part in message.content:
                    if isinstance(part, TextContent) and part.text:
                        items.append({"role": "assistant", "content": part.text})
                    elif isinstance(part, ThinkingContent) and (reasoning := _reasoning_item(part)):
                        items.append(reasoning)
                    elif isinstance(part, ToolCall):
                        items.append(
                            {
                                "type": "function_call",
                                "call_id": part.id,
                                "name": part.name,
                                "arguments": json.dumps(part.arguments),
                            }
                        )
            else:
                items.append(
                    {
                        "role": "user",
                        "content": message.content
                        if isinstance(message.content, str)
                        else _input_parts(message.content),
                    }
                )
        payload: JsonObject = {
            "model": model.id,
            "input": items,
            "instructions": "\n\n".join(system),
            "stream": True,
            "store": False,
            "max_output_tokens": options.max_tokens or model.max_tokens,
        }
        if declarations:
            payload["tools"] = [
                {
                    "type": "function",
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                    "strict": False,
                }
                for tool in declarations
            ]
        if options.cache_retention != "off":
            payload["prompt_cache_key"] = options.session_id
        if options.cache_retention == "long":
            payload["prompt_cache_retention"] = "24h"
        if model.reasoning and options.reasoning and options.reasoning != "off":
            payload["reasoning"] = {"effort": openai_effort(options.reasoning), "summary": "auto"}
            payload["include"] = ["reasoning.encrypted_content"]
        elif model.temperature is not None:
            payload["temperature"] = model.temperature
        return payload

    def _finished_item(
        self, assembly: MessageAssembly, index: int, item: JsonObject
    ) -> list[AssistantMessageEvent]:
        key = (index, 0)
        kind = item.get("type")
        if kind == "function_call":
            return assembly.finish_tool(
                key,
                identifier=as_text(item.get("call_id")),
                name=as_text(item.get("name")),
                encoded=as_text(item.get("arguments")),
            )
        frames: list[AssistantMessageEvent] = []
        if kind == "reasoning":
            encrypted = as_text(item.get("encrypted_content"))
            signature = (
                json.dumps({"id": as_text(item.get("id")), "encrypted_content": encrypted})
                if encrypted
                else None
            )
            old = assembly.blocks.get(key)
            if isinstance(old, ThinkingContent):
                assembly.blocks[key] = old.model_copy(
                    update={"signature": signature or old.signature}
                )
            else:
                thinking = "".join(
                    as_text(as_dict(part).get("text")) for part in as_list(item.get("summary"))
                )
                frames.append(
                    assembly.start(
                        key,
                        ThinkingContent(
                            thinking=thinking,
                            signature=signature,
                            redacted=bool(encrypted and not thinking),
                        ),
                    )
                )
            frames.extend(assembly.end(key))
        if kind == "message":
            for content_index, raw in enumerate(as_list(item.get("content"))):
                part = as_dict(raw)
                block_key = (index, content_index)
                if block_key not in assembly.blocks:
                    frames.extend(
                        assembly.text(block_key, as_text(part.get("text") or part.get("refusal")))
                    )
                frames.extend(assembly.end(block_key))
        return frames

    async def frames(
        self,
        assembly: MessageAssembly,
        events: AsyncIterator[JsonObject | None],
        options: StreamOptions,
    ) -> AsyncIterator[AssistantMessageEvent]:
        yield StreamStart(assembly.snapshot())
        async for event in events:
            if event is None:
                return
            kind = event.get("type")
            index = token_count(event.get("output_index"))
            content = (index, token_count(event.get("content_index")))
            response = as_dict(event.get("response"))
            if kind in ("error", "response.failed"):
                details = response if response.get("error") else event
                yield failure(assembly, options, classify(None, details), details)
                return
            frames: list[AssistantMessageEvent] = []
            if kind in ("response.output_text.delta", "response.refusal.delta"):
                frames = assembly.text(content, as_text(event.get("delta")))
            elif kind in ("response.reasoning_summary_text.delta", "response.reasoning_text.delta"):
                frames = assembly.text((index, 0), as_text(event.get("delta")), thinking=True)
            elif kind == "response.output_item.added":
                item = as_dict(event.get("item"))
                if item.get("type") == "function_call":
                    frames = assembly.tool(
                        (index, 0),
                        identifier=as_text(item.get("call_id")),
                        name=as_text(item.get("name")),
                        delta=as_text(item.get("arguments")),
                    )
            elif kind == "response.function_call_arguments.delta":
                frames = assembly.tool((index, 0), delta=as_text(event.get("delta")))
            elif kind == "response.output_item.done":
                frames = self._finished_item(assembly, index, as_dict(event.get("item")))
            elif kind in ("response.completed", "response.incomplete"):
                usage = as_dict(response.get("usage"))
                if usage:
                    assembly.usage = _usage(usage)
                if (
                    kind == "response.incomplete"
                    and as_dict(response.get("incomplete_details")).get("reason")
                    != "max_output_tokens"
                ):
                    yield failure(
                        assembly,
                        options,
                        ModelOutputError("Model provider returned an incomplete response"),
                    )
                    return
                for position, item in enumerate(as_list(response.get("output"))):
                    frames.extend(self._finished_item(assembly, position, as_dict(item)))
                stop: Stop = (
                    "length"
                    if kind == "response.incomplete"
                    else "tool_use"
                    if any(isinstance(block, ToolCall) for block in assembly.blocks.values())
                    else "stop"
                )
                for frame in (*frames, *assembly.done(stop)):
                    yield frame
                return
            for frame in frames:
                yield frame
