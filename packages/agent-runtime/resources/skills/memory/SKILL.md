---
name: memory
description: Recall past conversations and relevant experience, preserve owner preferences and keep lasting knowledge distinct from current work and broker state.
---

# Memory

## Recall

Read the current conversation and checkpoint first. Search your own past
conversations, work threads, groups and recorded decisions with session_search
using a precise topic or identifier, then scroll around the hit (thread_id,
around_seq) for the exact wording. Other Agents' private history is not
searchable. Use search_internal with ranked_memory and a narrow query to find
relevant past lessons and knowledge without loading the complete document.
Check the source evidence, applicability and uncertainty before using a lesson.
Verify current prices, positions and permissions with the live tools.
Do not ask the owner to repeat a known direction, horizon or loss limit.
Resolve a short answer against the question it actually answered.

## Remember

Use the memory revision in context or from memory_read. Keep owner attributes,
language, length and tone under `# USER.md`; verified durable trading context
under `# MEMORY.md`.
Unsectioned old content is valid; do not erase it to adopt the layout.
Change memory with memory_write operations in one batch: add an entry to a
section, patch a unique old_text, or remove the lines a unique old_text touches.
Send the whole document as content only for a deliberate rewrite. On a conflict
or no-match, re-check the current text; on overflow, remove or shorten at least
the reported shortfall in the same batch. Say remembered only after a result
with changed true; changed false with duplicate_of means that exact entry was
already saved and nothing new was stored.

Keep atomic current facts, not "discussed risk". Merge duplicates, replace
corrected facts and remove superseded details. Apply SNIP: Signal, Novel,
Important, Persistent. Active work belongs in the existing task and
scratchpad, not permanent identity. Reusable procedures belong in skills,
not repeated in preferences. Never store secrets or infer financial permission
from a remembered amount. A reminder in memory does not schedule anything.

## Learn

Use knowledge_note_add with experience when a decision, discarded hypothesis,
missed setup, failure, user correction or other outcome teaches something you
may reuse. State the lesson in content. Under experience, record what you
observed, when the lesson applies and what remains uncertain. Include an
evidence_ref when you can identify the source. Lonora links the historical note
to the run that wrote it. Leave temporary requests and untested market assumptions
with the work they belong to.
Compare the lesson to fresh evidence before acting or proposing a change to your
versioned method. A lesson supplies evidence only. Keep the owner's standing
words, formal authority and trusted instructions intact.

## Output

- Briefly state the fact saved after memory_write returns changed true. When asked
  to save a lesson, check that knowledge_note_add returns its note id.
