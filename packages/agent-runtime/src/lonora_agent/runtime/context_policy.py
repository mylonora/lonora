# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/context/runtime-context.ts
# Derived from Rakazo (Apache-2.0): packages/adapters/src/runtime/context/context-selection.ts
"""Shape a model call while protecting the active exchange and its cache prefix."""

import re
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from lonora_contracts.agent_errors import ContextBudgetError, ModelOutputError
from lonora_contracts.agent_messages import (
    AssistantMessage,
    ImageContent,
    Message,
    SystemMessage,
    TextContent,
    ThinkingContent,
    ToolCall,
    ToolResultMessage,
    UserMessage,
    VisibleContent,
)
from lonora_contracts.model_stream import LlmContext, ModelInfo, StreamOptions

from ..prompts.context_prompt import (
    MODEL_CONTEXT_TOO_SMALL_ERROR,
    MODEL_IMAGE_LIMIT_ERROR,
    OMITTED_AFTER_USE,
    OMITTED_BEFORE_USE,
    STALE_PAGE_STATE_NOTE,
    TOOL_IMAGE_REMOVED_NOTE,
)
from .port import AgentRunModel

ContextStrategy = Literal["current", "retrieval", "snapshots", "cache-aware"]
_CASE_BOUNDARY = re.compile(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Za-z])")
_PAGE_TOOLS = frozenset({"browser", "computer", "computer_observe", "browser_snapshot"})
_VERBATIM = frozenset({"read_history", "search_history", "skill_read", "list_agents"})


def estimate_text_tokens(text: str) -> int:
    ascii_chars = sum(ch.isascii() for ch in text)
    other_bytes = len(text.encode()) - ascii_chars
    estimate = (ascii_chars * 3 + other_bytes * 5) // 10 + len(_CASE_BOUNDARY.findall(text)) // 3
    return min(ascii_chars + other_bytes, max(int(bool(text)), estimate))


def estimate_context_tokens(messages: Sequence[Message]) -> int:
    tokens = 0
    for message in messages:
        tokens += 4
        if isinstance(message.content, str):
            tokens += estimate_text_tokens(message.content)
        else:
            for block in message.content:
                if isinstance(block, ImageContent):
                    tokens += 1_024
                elif isinstance(block, TextContent):
                    tokens += estimate_text_tokens(block.text)
                else:
                    tokens += estimate_text_tokens(block.model_dump_json())
        if isinstance(message, SystemMessage):
            tokens += sum(
                estimate_text_tokens(tool.model_dump_json()) for tool in message.tools_added
            )
    return tokens


def _images(message: Message) -> int:
    return (
        sum(isinstance(block, ImageContent) for block in message.content)
        if isinstance(message.content, list)
        else 0
    )


def _first_change(left: Sequence[Message], right: Sequence[Message]) -> int:
    return next(
        (index for index, (a, b) in enumerate(zip(left, right, strict=False)) if a != b),
        min(len(left), len(right)),
    )


def without_thinking_from(messages: Sequence[Message], first: int) -> tuple[Message, ...]:
    kept = list(messages)
    for index in range(first, len(kept)):
        message = kept[index]
        if isinstance(message, AssistantMessage):
            kept[index] = message.model_copy(
                update={
                    "content": [
                        part.model_copy(update={"text_signature": None})
                        if isinstance(part, TextContent)
                        else part.model_copy(update={"thought_signature": None})
                        for part in message.content
                        if not isinstance(part, ThinkingContent)
                    ]
                }
            )
    return tuple(kept)


def rebuild_pays_off(
    kept: int, fresh: int, appends: int, stale_images: int, *, cache_off: bool
) -> bool:
    stale = max(0, kept - fresh)
    return (
        stale_images >= 8
        or (cache_off and stale >= 3_000)
        or (stale >= 16_384 and stale * stale >= 25 * fresh * max(1, appends))
    )


def _prune_tool_results(
    messages: tuple[Message, ...], image_limit: int | None, budget: int
) -> tuple[Message, ...]:
    human_images = sum(_images(message) for message in messages if isinstance(message, UserMessage))
    if image_limit is not None and human_images > image_limit:
        raise ModelOutputError(MODEL_IMAGE_LIMIT_ERROR)
    allowance = 2 if image_limit is None else min(2, image_limit - human_images)
    results_seen = page_states = 0
    newest_tool_step = next(
        (
            index
            for index in reversed(range(len(messages)))
            if isinstance(message := messages[index], AssistantMessage)
            and any(isinstance(block, ToolCall) for block in message.content)
        ),
        len(messages),
    )
    shorten = estimate_context_tokens(messages) > budget * 0.75
    reduced = list(messages)
    for index in reversed(range(len(messages))):
        message = messages[index]
        if not isinstance(message, ToolResultMessage):
            continue
        results_seen += 1
        total_chars = sum(
            len(part.text) for part in message.content if isinstance(part, TextContent)
        )
        page = message.tool_name in _PAGE_TOOLS and total_chars >= 1_000
        page_states += int(page)
        shrink_text = (
            shorten
            and index < newest_tool_step
            and results_seen > 3
            and message.tool_name not in _VERBATIM
            and total_chars > 1_024
        )
        if page and page_states > 3:
            content = [TextContent(text=STALE_PAGE_STATE_NOTE)]
        elif shrink_text:
            content = [TextContent(text=OMITTED_AFTER_USE)]
        else:
            kept: list[VisibleContent] = []
            for part in reversed(message.content):
                if isinstance(part, ImageContent):
                    if not allowance:
                        kept.append(TextContent(text=TOOL_IMAGE_REMOVED_NOTE))
                        continue
                    allowance -= 1
                kept.append(part)
            content = list(reversed(kept))
        reduced[index] = message.model_copy(update={"content": content})
    return tuple(reduced)


def _select(
    messages: tuple[Message, ...], begin_active: int, budget: int, additions: Sequence[UserMessage]
) -> tuple[Message, ...]:
    user_turns = [
        index for index in range(begin_active) if isinstance(messages[index], UserMessage)
    ]
    starts = [0, *user_turns[-8:], begin_active]
    selected = messages
    for start in dict.fromkeys(starts):
        selected = tuple(
            message
            for index, message in enumerate(messages)
            if index >= start or isinstance(message, SystemMessage)
        )
        if estimate_context_tokens(selected) <= budget:
            break
    if estimate_context_tokens(selected) > budget:
        selected = tuple(
            message.model_copy(update={"content": [TextContent(text=OMITTED_BEFORE_USE)]})
            if isinstance(message, ToolResultMessage) and message.tool_name not in _VERBATIM
            else message
            for message in selected
        )
    if estimate_context_tokens(selected) > budget:
        raise ContextBudgetError(MODEL_CONTEXT_TOO_SMALL_ERROR)
    prefix = 0
    while prefix < len(selected) and isinstance(selected[prefix], SystemMessage):
        prefix += 1
    prepared = (*selected[:prefix], *additions, *selected[prefix:])
    return prepared if estimate_context_tokens(prepared) <= budget else selected


class ContextPolicy:
    def __init__(self, strategy: ContextStrategy, additions: Sequence[UserMessage] = ()) -> None:
        self.strategy = strategy
        self.additions = tuple(additions)
        self._source: tuple[Message, ...] = ()
        self._sent: tuple[Message, ...] = ()
        self._model: tuple[str, str, str] | None = None
        self.active_history_length = 0

    def prepare(self, context: LlmContext, model: ModelInfo, options: StreamOptions) -> LlmContext:
        if not isinstance(model, AgentRunModel):
            return context
        source = context.messages
        key = (model.provider, model.api, model.id)
        limit = model.context_window - min(
            options.max_tokens or model.max_tokens, model.context_window // 4
        )
        image_limit = model.max_images_per_prompt
        if self.strategy == "current":
            if estimate_context_tokens(source) > limit:
                raise ContextBudgetError(MODEL_CONTEXT_TOO_SMALL_ERROR)
            if image_limit is not None and sum(map(_images, source)) > image_limit:
                raise ModelOutputError(MODEL_IMAGE_LIMIT_ERROR)
            return context
        same = self._model == key
        unchanged = _first_change(self._source, source)
        can_append = same and unchanged == len(self._source)
        appended = (*self._sent, *source[unchanged:]) if can_append else ()
        fits = (
            bool(appended)
            and estimate_context_tokens(appended) <= limit
            and (image_limit is None or sum(map(_images, appended)) <= image_limit)
        )
        rebuilt = _prune_tool_results(source, image_limit, limit)
        last_user = next(
            (
                index
                for index in reversed(range(len(source)))
                if isinstance(source[index], UserMessage)
            ),
            0,
        )
        begin_active = min(
            last_user, self.active_history_length + int(bool(source and source[0].role == "system"))
        )
        if fits:
            cutoff = max(1, int(limit * 0.75))
            try:
                fresh = _select(rebuilt, begin_active, cutoff, self.additions)
            except ContextBudgetError:
                fresh = appended
            kept_tokens = estimate_context_tokens(appended)
            stale_images = sum(map(_images, appended)) - sum(map(_images, fresh))
            prepared = (
                fresh
                if rebuild_pays_off(
                    kept_tokens,
                    estimate_context_tokens(fresh),
                    len(source) - unchanged,
                    stale_images,
                    cache_off=model.cache_retention_ms == 0,
                )
                else appended
            )
        else:
            prepared = _select(rebuilt, begin_active, limit, self.additions)
        if same:
            prepared = (
                without_thinking_from(prepared, _first_change(self._sent, prepared))
                if prepared != appended
                else prepared
            )
        elif self._sent:
            prepared = without_thinking_from(prepared, 0)
        elif prepared != source:
            prepared = without_thinking_from(prepared, _first_change(source, prepared))
        self._source, self._sent, self._model = source, prepared, key
        return LlmContext(prepared)


@dataclass(frozen=True)
class CacheReuse:
    input_tokens: int
    cached_input_tokens: int


class ContextCacheTracker:
    def __init__(self) -> None:
        self._usage: OrderedDict[tuple[str, str, str], CacheReuse] = OrderedDict()

    def record(self, key: tuple[str, str, str], usage: CacheReuse) -> None:
        self._usage[key] = usage
        self._usage.move_to_end(key)
        if len(self._usage) > 256:
            self._usage.popitem(last=False)

    def last(self, key: tuple[str, str, str]) -> CacheReuse | None:
        return self._usage.get(key)
