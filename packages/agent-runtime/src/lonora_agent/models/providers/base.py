"""Credential-scoped HTTP streams and shared typed event assembly."""

import json
import os
import re
from collections.abc import AsyncGenerator, AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Literal, Protocol, cast

import httpx
from lonora_contracts.agent_errors import (
    ContextBudgetError,
    ModelError,
    ModelOutputError,
    TransientModelError,
)
from lonora_contracts.agent_messages import (
    AssistantContent,
    AssistantMessage,
    ImageContent,
    Message,
    SystemMessage,
    TextContent,
    ThinkingContent,
    ToolCall,
    ToolDecl,
    Usage,
)
from lonora_contracts.model_stream import (
    AgentRunModel,
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamBoundary,
    StreamDelta,
    StreamDone,
    StreamError,
    StreamOptions,
    StreamToolCallEnd,
)
from lonora_contracts.model_transcript import now_ms

JsonObject = dict[str, Any]
Stop = Literal["stop", "length", "tool_use"]
BlockKey = tuple[int, int]
_ENV = re.compile(r"LONORA_PROVIDER_KEY_[A-Z0-9_]{1,40}\Z")
_CALL_ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_PROVIDER_REFERENCE = re.compile(r"[A-Za-z0-9._:/-]{1,256}")
_MAX_ERROR_BYTES = 16_384
_MAX_EVENT_BYTES = 1_000_000
_CONTEXT_LIMIT = re.compile(
    r"max(?:imum)? context (?:length|window)(?: is| of)\s+([0-9][0-9,]{0,20})", re.IGNORECASE
)
_AFFORDABLE = re.compile(r"can only afford\s+([0-9][0-9,]{0,20})", re.IGNORECASE)
_EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max")


def as_dict(value: object) -> JsonObject:
    return cast(JsonObject, value) if isinstance(value, dict) else {}


def as_list(value: object) -> list[Any]:
    return cast(list[Any], value) if isinstance(value, list) else []


def as_text(value: object) -> str:
    return value if isinstance(value, str) else ""


def token_count(value: object) -> int:
    return value if type(value) is int and value >= 0 else 0


async def operator_key(model: AgentRunModel) -> str | None:
    name = model.credential_ref
    return os.environ.get(name) if name and _ENV.fullmatch(name) else None


def tool_id(identifier: str, model: ModelInfo, message: AssistantMessage) -> str:
    return (
        identifier
        if _CALL_ID.fullmatch(identifier)
        else "call_" + sha256(identifier.encode()).hexdigest()[:32]
    )


def image_url(part: ImageContent) -> str:
    return f"data:{part.mime_type};base64,{part.data}"


def system_and_tools(messages: Sequence[Message]) -> tuple[list[str], list[ToolDecl]]:
    system: list[str] = []
    tools: dict[str, ToolDecl] = {}
    for message in messages:
        if not isinstance(message, SystemMessage):
            continue
        content = (
            message.content
            if isinstance(message.content, str)
            else "".join(part.text for part in message.content)
        )
        if content:
            system.append(content)
        for name in message.tools_removed:
            tools.pop(name, None)
        tools.update((tool.name, tool) for tool in message.tools_added)
    return system, list(tools.values())


class ProviderClient(Protocol):
    def stream(
        self, model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncIterator[AssistantMessageEvent]: ...


@dataclass
class _ToolBuffer:
    identifier: str
    name: str
    initial: JsonObject
    encoded: str = ""


class MessageAssembly:
    def __init__(self, model: ModelInfo) -> None:
        self._model = model
        self._created = now_ms()
        self.blocks: dict[BlockKey, AssistantContent] = {}
        self._tools: dict[BlockKey, _ToolBuffer] = {}
        self._open: set[BlockKey] = set()
        self.usage = Usage()

    def snapshot(
        self, stop: Literal["stop", "length", "tool_use", "error", "aborted"] = "stop"
    ) -> AssistantMessage:
        return AssistantMessage(
            provider=self._model.provider,
            model=self._model.id,
            api=self._model.api,
            stop_reason=stop,
            usage=self.usage,
            timestamp=self._created,
            content=[self.blocks[key] for key in sorted(self.blocks)],
        )

    def start(self, key: BlockKey, part: AssistantContent) -> StreamBoundary:
        self.blocks[key] = part
        self._open.add(key)
        if isinstance(part, ToolCall):
            self._tools[key] = _ToolBuffer(part.id, part.name, part.arguments)
            return StreamBoundary("tool_call_start", self.snapshot())
        return StreamBoundary(
            "text_start" if isinstance(part, TextContent) else "thinking_start", self.snapshot()
        )

    def text(
        self, key: BlockKey, delta: str, *, thinking: bool = False
    ) -> list[AssistantMessageEvent]:
        events: list[AssistantMessageEvent] = []
        if key not in self.blocks:
            events.append(
                self.start(key, ThinkingContent(thinking="") if thinking else TextContent(text=""))
            )
        part = self.blocks[key]
        if isinstance(part, ThinkingContent):
            self.blocks[key] = part.model_copy(update={"thinking": part.thinking + delta})
        elif isinstance(part, TextContent):
            self.blocks[key] = part.model_copy(update={"text": part.text + delta})
        if delta:
            events.append(
                StreamDelta("thinking_delta" if thinking else "text_delta", self.snapshot(), delta)
            )
        return events

    def tool(
        self, key: BlockKey, *, identifier: str = "", name: str = "", delta: str = ""
    ) -> list[AssistantMessageEvent]:
        events: list[AssistantMessageEvent] = []
        if key not in self._tools:
            events.append(self.start(key, ToolCall(id=identifier, name="", arguments={})))
        parts = self._tools[key]
        if identifier:
            parts.identifier = identifier
        parts.name += name
        parts.encoded += delta
        self.blocks[key] = ToolCall(id=parts.identifier, name=parts.name, arguments={})
        if delta:
            events.append(StreamDelta("tool_call_delta", self.snapshot(), delta))
        return events

    def end(self, key: BlockKey) -> list[AssistantMessageEvent]:
        if key not in self._open:
            return []
        self._open.remove(key)
        part = self.blocks[key]
        if isinstance(part, ToolCall):
            tool = self._tools[key]
            arguments = tool.initial
            invalid = None
            if tool.encoded:
                try:
                    value = json.loads(tool.encoded)
                    if not isinstance(value, dict):
                        raise ValueError
                    arguments = cast(JsonObject, value)
                except ValueError:
                    invalid = "expected complete JSON object arguments"
            part = ToolCall(
                id=tool.identifier, name=tool.name, arguments=arguments, arguments_error=invalid
            )
            self.blocks[key] = part
            return [StreamToolCallEnd(self.snapshot(), part)]
        return [
            StreamBoundary(
                "text_end" if isinstance(part, TextContent) else "thinking_end", self.snapshot()
            )
        ]

    def finish_tool(
        self, key: BlockKey, *, identifier: str, name: str, encoded: str
    ) -> list[AssistantMessageEvent]:
        frames: list[AssistantMessageEvent] = []
        if key not in self._tools:
            frames.append(self.start(key, ToolCall(id=identifier, name=name, arguments={})))
        tool = self._tools[key]
        tool.identifier = identifier or tool.identifier
        tool.name = name or tool.name
        tool.encoded = encoded or tool.encoded
        frames.extend(self.end(key))
        return frames

    def done(self, reason: Stop) -> list[AssistantMessageEvent]:
        ended = [event for key in sorted(self._open) for event in self.end(key)]
        return [*ended, StreamDone(reason, self.snapshot(reason))]


async def _lines(response: httpx.Response, options: StreamOptions) -> AsyncIterator[str]:
    buffer = bytearray()
    async for chunk in response.aiter_bytes():
        if options.signal.is_set():
            return
        if options.on_activity is not None:
            options.on_activity()
        buffer.extend(chunk)
        while (end := buffer.find(b"\n")) >= 0:
            if end > _MAX_EVENT_BYTES:
                raise ModelOutputError("Model stream event is too large")
            line = buffer[:end].rstrip(b"\r").decode()
            del buffer[: end + 1]
            yield line
        if len(buffer) > _MAX_EVENT_BYTES:
            raise ModelOutputError("Model stream event is too large")
    if buffer:
        yield buffer.rstrip(b"\r").decode()


async def sse(response: httpx.Response, options: StreamOptions) -> AsyncIterator[JsonObject | None]:
    data: list[str] = []
    size = 0
    async for line in _lines(response, options):
        if line.startswith("data:"):
            payload = line[5:].lstrip(" ")
            size += len(payload.encode())
            if size > _MAX_EVENT_BYTES:
                raise ModelOutputError("Model stream event is too large")
            data.append(payload)
        elif not line and data:
            payload = "\n".join(data)
            if payload == "[DONE]":
                yield None
                return
            yield as_dict(json.loads(payload))
            data.clear()
            size = 0
    if data:
        payload = "\n".join(data)
        yield None if payload == "[DONE]" else as_dict(json.loads(payload))


def _provider_reference(value: object, key: str | None) -> str | None:
    reference = as_text(value)
    if not _PROVIDER_REFERENCE.fullmatch(reference) or (key and key in reference):
        return None
    return reference


def failure(
    assembly: MessageAssembly,
    options: StreamOptions,
    error: ModelError,
    fields: Mapping[str, Any] | None = None,
    *,
    status: int | None = None,
) -> StreamError:
    message = str(error)
    if options.api_key:
        message = message.replace(options.api_key, "[redacted]")
    reason = "aborted" if options.signal.is_set() else "error"
    fields = fields or {}
    details = as_dict(fields.get("error")) or fields
    code = _provider_reference(details.get("code"), options.api_key) or _provider_reference(
        details.get("type"), options.api_key
    )
    context_limit = _CONTEXT_LIMIT.search(message)
    affordable = _AFFORDABLE.search(message)
    supported_efforts = as_list(details.get("supported_efforts"))
    levels = tuple(level for level in _EFFORTS if level in supported_efforts)
    if not levels and as_text(details.get("param")) in {"reasoning_effort", "reasoning.effort"}:
        supported = re.split(
            r"supported (?:values|efforts)\s*(?:are)?:?", message, flags=re.IGNORECASE
        )[1:]
        if supported:
            names = set(re.findall(r"[A-Za-z]+", supported[0]))
            levels = tuple(level for level in _EFFORTS if level in names)
    if "signature" in message.lower() and "thinking" in message.lower():
        code = "mismatched_signature"
    return StreamError(
        reason,
        assembly.snapshot(reason).model_copy(update={"error_message": message}),
        cause=type(error)(message),
        status_code=status,
        code=code,
        context_window=token_count(details.get("context_window"))
        or (int(context_limit[1].replace(",", "")) if context_limit else None),
        output_limit=token_count(details.get("max_output_tokens"))
        or (int(affordable[1].replace(",", "")) if affordable else None),
        reasoning_levels=levels,
    )


def classify(status: int | None, fields: JsonObject) -> ModelError:
    details = as_dict(fields.get("error")) or fields
    code = as_text(details.get("code")) or as_text(details.get("type"))
    message = (as_text(details.get("message")) or "Model provider refused the request")[:2000]
    if code == "context_length_exceeded" or _CONTEXT_LIMIT.search(message):
        return ContextBudgetError(message)
    if (
        status in (408, 429)
        or (status is not None and status >= 500)
        or code in {"overloaded_error", "server_error"}
    ):
        if code not in {"insufficient_quota", "billing_hard_limit_reached"}:
            return TransientModelError(message)
    return ModelError(message)


class HttpProvider:
    path: str
    request_id_header = "x-request-id"

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    def headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {key}"}

    def payload(
        self, model: AgentRunModel, context: LlmContext, options: StreamOptions
    ) -> JsonObject:
        raise NotImplementedError

    def frames(
        self,
        assembly: MessageAssembly,
        events: AsyncIterator[JsonObject | None],
        options: StreamOptions,
    ) -> AsyncIterator[AssistantMessageEvent]:
        raise NotImplementedError

    async def stream(
        self, model: ModelInfo, context: LlmContext, options: StreamOptions
    ) -> AsyncGenerator[AssistantMessageEvent, None]:
        assembly = MessageAssembly(model)
        try:
            if options.signal.is_set():
                yield failure(assembly, options, ModelError("Operation aborted"))
                return
            if not isinstance(model, AgentRunModel):
                yield failure(assembly, options, ModelError("A hosted offering is required"))
                return
            if not options.api_key:
                yield failure(
                    assembly,
                    options,
                    ModelError("Model credential is unavailable"),
                    {"code": "invalid_api_key"},
                    status=401,
                )
                return
            async with self._client.stream(
                "POST",
                self.path,
                json=self.payload(model, context, options),
                headers=self.headers(options.api_key),
                follow_redirects=False,
            ) as response:
                if options.on_response_headers:
                    options.on_response_headers(response.status_code)
                if options.on_request_id and (
                    identifier := _provider_reference(
                        response.headers.get(self.request_id_header), options.api_key
                    )
                ):
                    await options.on_request_id(identifier)
                if not response.is_success:
                    body = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=4_096):
                        body.extend(chunk[: _MAX_ERROR_BYTES - len(body)])
                        if len(body) >= _MAX_ERROR_BYTES:
                            break
                    try:
                        fields = as_dict(json.loads(body))
                    except (ValueError, UnicodeError):
                        fields = {}
                    yield failure(
                        assembly,
                        options,
                        classify(response.status_code, fields),
                        fields,
                        status=response.status_code,
                    )
                    return
                async for event in self.frames(assembly, sse(response, options), options):
                    yield event
                    if isinstance(event, (StreamDone, StreamError)):
                        return
                yield failure(
                    assembly, options, TransientModelError("Model stream ended before completion")
                )
        except httpx.TimeoutException:
            yield failure(
                assembly, options, TransientModelError("Model provider timed out"), status=408
            )
        except httpx.TransportError:
            yield failure(
                assembly,
                options,
                TransientModelError("Model connection was interrupted"),
                status=503,
            )
        except ModelError as error:
            yield failure(assembly, options, error)
        except (ValueError, TypeError, KeyError):
            yield failure(
                assembly, options, ModelOutputError("Model provider returned an invalid response")
            )
        except Exception:  # noqa: BLE001 - transports return terminal failures to the engine
            yield failure(assembly, options, ModelError("Model transport failed"))
