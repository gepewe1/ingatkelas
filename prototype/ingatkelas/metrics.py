"""Mock token metrics: prompt-stuffing baseline vs context_search.

Honest labelling: these are ESTIMATES from a chars/4 heuristic on mock
data, not measured LLM usage. The point of the prototype is the method
and the plumbing; real numbers come from the live Meko run in January
and must be reported as measured there, whatever they show.

Baseline  = a stateless tutor session that must stuff the whole class
            history (all conversations + memories + knowledge) into its
            prompt to know what S-07 got wrong.
Meko path = only the top-k snippets context_search actually returned
            for that student, plus the same fixed instruction overhead.
"""
from __future__ import annotations

import math

INSTRUCTION_CHARS = 480  # fixed system/instruction block, both paths


def est_tokens(chars: int) -> int:
    return math.ceil(chars / 4)


def token_comparison(memory, tutor_result: dict) -> dict:
    sizes = memory.snapshot_sizes()
    baseline_chars = INSTRUCTION_CHARS + sizes["total_chars"]

    retrieved_ids = {r["memory_id"] for r in tutor_result.get("retrieved", [])}
    retrieved_chars = sum(len(m.text) for m in memory.list_memories()
                          if m.id in retrieved_ids)
    meko_chars = INSTRUCTION_CHARS + retrieved_chars

    baseline, meko = est_tokens(baseline_chars), est_tokens(meko_chars)
    saving = round(100 * (1 - meko / baseline), 1) if baseline else 0.0
    return {
        "method": "estimate: ceil(chars/4), mock data, fixed 480-char "
                  "instruction block on both paths",
        "baseline_prompt_stuffing_tokens": baseline,
        "meko_context_search_tokens": meko,
        "estimated_saving_percent": saving,
        "retrieved_memory_ids": sorted(retrieved_ids),
        "datapack_sizes": sizes,
        "mock_call_counts": dict(memory.call_counts),
    }
