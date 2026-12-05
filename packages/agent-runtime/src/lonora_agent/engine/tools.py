# Derived from @earendil-works/pi-agent-core 1.7.0 (MIT): dist/agent-loop.js
# Derived from @earendil-works/pi-ai 1.7.0 (MIT): dist/utils/validation.js
"""Validate and execute a model's batch of registered tools."""

import asyncio
import json
import math
from collections.abc import Awaitable, Callable, Iterator, Sequence
from copy import deepcopy
from dataclasses import dataclass
from time import perf_counter
from typing import Any, cast

from jsonschema import Draft202012Validator, ValidationError, validators
from lonora_contracts.agent_errors import sanitize_sensitive_text
from lonora_contracts.agent_messages import (
    AssistantMessage,
    Message,
    TextContent,
    ToolCall,
    ToolDecl,
    ToolResultMessage,
    VisibleContent,
)
from lonora_contracts.agent_runtime import ExecutionMode
from referencing import Registry
from referencing.exceptions import Unresolvable

from .events import (
    Emit,
    MessageEnd,
    MessageStart,
    ToolExecutionEnd,
    ToolExecutionStart,
    ToolExecutionUpdate,
)
from .messages import now_ms

ToolArgs = dict[str, Any]
ToolUpdate = Callable[[Any], Awaitable[None]]


@dataclass(frozen=True)
class AgentToolResult:
    content: list[VisibleContent]
    details: Any = None
    is_error: bool = False
    terminate: bool = False


@dataclass(frozen=True)
class AgentTool:
    name: str
    label: str
    description: str
    parameters: ToolArgs
    execute: Callable[[str, ToolArgs, asyncio.Event, ToolUpdate], Awaitable[AgentToolResult]]
    execution_mode: ExecutionMode = "parallel"
    prepare_arguments: Callable[[ToolArgs], ToolArgs] | None = None

    def declaration(self) -> ToolDecl:
        return ToolDecl(
            name=self.name, description=self.description, parameters=deepcopy(self.parameters)
        )


class ToolArgumentError(ValueError):
    pass


def _reference_keyword(
    keyword: str,
) -> Callable[[Draft202012Validator, str, Any, Any], Iterator[ValidationError]]:
    check = Draft202012Validator.VALIDATORS[keyword]

    def validate(
        validator: Draft202012Validator, reference: str, value: Any, schema: Any
    ) -> Iterator[ValidationError]:
        try:
            yield from check(validator, reference, value, schema) or ()
        except Unresolvable:
            yield ValidationError("Unresolvable schema reference")

    return validate


_ToolValidator = cast(
    type[Draft202012Validator],
    validators.extend(  # pyright: ignore[reportUnknownMemberType]
        Draft202012Validator, {key: _reference_keyword(key) for key in ("$ref", "$dynamicRef")}
    ),
)


def _local_schema(schema: Any, reference: str) -> Any:
    if reference == "#":
        return schema
    if not reference.startswith("#/"):
        return None
    for token in reference[2:].split("/"):
        if not isinstance(schema, dict):
            return None
        schema = cast(ToolArgs, schema).get(token.replace("~1", "/").replace("~0", "~"))
    return schema


def _is_valid(validator: Draft202012Validator, schema: Any, value: Any) -> bool:
    return validator.evolve(schema=schema).is_valid(value)  # pyright: ignore[reportUnknownMemberType]


def _coerce(
    value: Any,
    schema: Any,
    validator: Draft202012Validator,
    root: ToolArgs,
    refs: frozenset[tuple[int, str]] = frozenset(),
) -> Any:
    if not isinstance(schema, dict):
        return value
    shape = cast(ToolArgs, schema)
    ref = shape.get("$ref")
    if isinstance(ref, str) and (id(value), ref) not in refs:
        value = _coerce(value, _local_schema(root, ref), validator, root, refs | {(id(value), ref)})
    for member in shape.get("allOf", ()):
        value = _coerce(value, member, validator, root, refs)
    for keyword in ("anyOf", "oneOf"):
        branches = shape.get(keyword, ())
        if branches and not any(_is_valid(validator, branch, value) for branch in branches):
            for branch in branches:
                candidate = _coerce(value, branch, validator, root, refs)
                if _is_valid(validator, branch, candidate):
                    value = candidate
                    break
    raw_types = shape.get("type", ())
    types = (raw_types,) if isinstance(raw_types, str) else raw_types
    if types and not any(validator.is_type(value, kind) for kind in types):
        value = _coerce_scalar(value, types)
    if isinstance(value, dict):
        properties = shape.get("properties", {})
        required = shape.get("required", ())
        fields: ToolArgs = {}
        for name, item in cast(ToolArgs, value).items():
            field_schema = properties.get(name)
            if name in properties and item is None and name not in required:
                if not _is_valid(validator, field_schema, None):
                    continue
            fields[name] = _coerce(item, field_schema, validator, root, refs)
        return fields
    if isinstance(value, list):
        prefix = shape.get("prefixItems", ())
        return [
            _coerce(
                item, prefix[i] if i < len(prefix) else shape.get("items"), validator, root, refs
            )
            for i, item in enumerate(cast(list[Any], value))
        ]
    return value


def _coerce_scalar(value: Any, types: Sequence[str]) -> Any:
    for kind in types:
        if kind == "array" and value is not None:
            return [value]
        if isinstance(value, str):
            if kind == "boolean" and value in ("true", "false"):
                return value == "true"
            if kind in ("integer", "number"):
                try:
                    number = json.loads(value)
                except ValueError:
                    continue
                if type(number) is int:
                    return number
                if type(number) is float and math.isfinite(number):
                    if kind == "number":
                        return number
                    if number.is_integer():
                        return int(number)
    return value


def validate_tool_arguments(tool: AgentTool, call: ToolCall) -> ToolArgs:
    if call.arguments_error:
        raise ToolArgumentError(f'Invalid arguments for tool "{call.name}": {call.arguments_error}')
    arguments = deepcopy(call.arguments)
    if tool.prepare_arguments:
        arguments = tool.prepare_arguments(arguments)
    if tool.parameters.get("type") != "object":
        raise ToolArgumentError(f'Tool "{tool.name}" requires an object parameter schema')
    # An MCP schema can refer to local definitions. It cannot initiate a network read.
    _ToolValidator.check_schema(tool.parameters)
    validator = _ToolValidator(
        tool.parameters,
        registry=Registry[Any](),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )
    try:
        coerced = _coerce(arguments, tool.parameters, validator, tool.parameters)
        errors: list[ValidationError] = list(validator.iter_errors(coerced))  # pyright: ignore[reportUnknownMemberType]
    except RecursionError as error:
        raise ToolArgumentError(f'Tool "{tool.name}" has a recursive parameter schema') from error
    if not errors:
        return cast(ToolArgs, coerced)
    formatted = "\n".join(
        f"  - {'.'.join(map(str, error.absolute_path)) or 'root'}: {error.message}"
        for error in errors
    )
    raise ToolArgumentError(
        f'Validation failed for tool "{tool.name}":\n{formatted}\n\n'
        f"Received arguments:\n{json.dumps(arguments, indent=2, ensure_ascii=False)}"
    )


@dataclass(frozen=True)
class ToolInvocation:
    assistant: AssistantMessage
    call: ToolCall
    args: ToolArgs
    messages: Sequence[Message]


@dataclass(frozen=True)
class ToolBlock:
    reason: str = "Tool execution was blocked"
    terminate: bool = False


BeforeToolCall = Callable[[ToolInvocation, asyncio.Event], Awaitable[ToolBlock | None]]
AfterToolCall = Callable[
    [ToolInvocation, AgentToolResult, asyncio.Event], Awaitable[AgentToolResult | None]
]


@dataclass(frozen=True)
class _Prepared:
    tool: AgentTool
    invocation: ToolInvocation


@dataclass(frozen=True)
class _Finalized:
    call: ToolCall
    result: AgentToolResult
    duration_ms: int | None = None


@dataclass(frozen=True)
class ToolBatch:
    messages: tuple[ToolResultMessage, ...]
    terminate: bool = False


def _error(text: str, *, terminate: bool = False) -> AgentToolResult:
    return AgentToolResult(
        [TextContent(text=sanitize_sensitive_text(text))],
        details={},
        is_error=True,
        terminate=terminate,
    )


async def _prepare(
    tool: AgentTool | None,
    assistant: AssistantMessage,
    call: ToolCall,
    messages: Sequence[Message],
    signal: asyncio.Event,
    emit: Emit,
    before: BeforeToolCall | None,
) -> _Prepared | _Finalized:
    await emit(ToolExecutionStart(call.id, call.name, deepcopy(call.arguments)))
    if signal.is_set():
        return _Finalized(call, _error("Operation aborted"))
    if tool is None:
        return _Finalized(call, _error(f"Tool {call.name} not found"))
    try:
        args = validate_tool_arguments(tool, call)
        invocation = ToolInvocation(assistant, call, args, tuple(messages))
        blocked = await before(invocation, signal) if before else None
        if blocked is not None:
            return _Finalized(call, _error(blocked.reason, terminate=blocked.terminate))
    except Exception as error:  # noqa: BLE001 - malformed arguments become tool results
        return _Finalized(call, _error(str(error)))
    return _Prepared(tool, invocation)


async def _execute(
    prepared: _Prepared | _Finalized, signal: asyncio.Event, emit: Emit, after: AfterToolCall | None
) -> _Finalized:
    if isinstance(prepared, _Finalized):
        return prepared
    invocation = prepared.invocation
    call = invocation.call
    if signal.is_set():
        return _Finalized(call, _error("Operation aborted"))

    accepting_updates = True

    async def update(partial: Any) -> None:
        if accepting_updates:
            await emit(ToolExecutionUpdate(call.id, call.name, deepcopy(invocation.args), partial))

    started = perf_counter()
    try:
        result = await prepared.tool.execute(call.id, invocation.args, signal, update)
    except Exception as error:  # noqa: BLE001 - a failed action is reported to the model
        result = _error(str(error))
    finally:
        accepting_updates = False
    duration = round((perf_counter() - started) * 1_000)
    if after:
        try:
            result = await after(invocation, result, signal) or result
        except Exception as error:  # noqa: BLE001 - the hook is part of the tool result
            result = _error(str(error))
    return _Finalized(call, result, duration)


async def _record(result: _Finalized, messages: list[Message], emit: Emit) -> ToolResultMessage:
    call, tool_result = result.call, result.result
    await emit(
        ToolExecutionEnd(call.id, call.name, tool_result, tool_result.is_error, result.duration_ms)
    )
    message = ToolResultMessage(
        tool_call_id=call.id,
        tool_name=call.name,
        content=tool_result.content,
        details=tool_result.details,
        is_error=tool_result.is_error,
        timestamp=now_ms(),
    )
    await emit(MessageStart(message))
    messages.append(message)
    await emit(MessageEnd(message))
    return message


async def execute_tool_calls(
    assistant: AssistantMessage,
    calls: Sequence[ToolCall],
    tools: Sequence[AgentTool],
    messages: list[Message],
    signal: asyncio.Event,
    emit: Emit,
    *,
    execution_mode: ExecutionMode,
    before: BeforeToolCall | None = None,
    after: AfterToolCall | None = None,
) -> ToolBatch:
    registered = {tool.name: tool for tool in tools}

    async def prepare(call: ToolCall) -> _Prepared | _Finalized:
        return await _prepare(
            registered.get(call.name), assistant, call, messages, signal, emit, before
        )

    sequential = execution_mode == "sequential" or any(
        tool.execution_mode == "sequential" for call in calls if (tool := registered.get(call.name))
    )
    results: list[_Finalized] = []
    recorded: list[ToolResultMessage] = []
    if sequential:
        for call in calls:
            result = await _execute(await prepare(call), signal, emit, after)
            results.append(result)
            recorded.append(await _record(result, messages, emit))
    else:
        prepared = [await prepare(call) for call in calls]
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(_execute(item, signal, emit, after)) for item in prepared]
        results = [task.result() for task in tasks]
        recorded = [await _record(result, messages, emit) for result in results]
    return ToolBatch(
        tuple(recorded), bool(results) and all(item.result.terminate for item in results)
    )


async def fail_truncated_calls(
    calls: Sequence[ToolCall], messages: list[Message], emit: Emit
) -> ToolBatch:
    recorded: list[ToolResultMessage] = []
    for call in calls:
        await emit(ToolExecutionStart(call.id, call.name, deepcopy(call.arguments)))
        result = _error(
            f'Tool call "{call.name}" was not executed: the response hit the output token limit, '
            "so its arguments may be truncated. Re-issue the tool call with complete arguments."
        )
        recorded.append(await _record(_Finalized(call, result), messages, emit))
    return ToolBatch(tuple(recorded))
