"""Token measurement harness: baseline prompt-stuffing vs Meko retrieval.

Honest-labelling rules (the reason this module exists):

* Every number carries its ``method``. The default counter is a
  chars/4 **estimate** on synthetic mock data — never presented as
  measured LLM usage.
* If a real tokenizer is available (``tiktoken`` already installed —
  this project never installs it, $0/stdlib), pass it in and the method
  string says so. If a live LLM call later returns provider ``usage``,
  record it via :func:`record_provider_usage`; those rows are labelled
  ``provider-reported`` and are never averaged together with estimates.
* The comparison is apples-to-apples: identical instruction block on
  both paths; baseline = whole datapack history stuffed into the
  prompt; Meko path = only what ``context_search`` actually returned
  for that student. Relevance is reported alongside size (a small but
  wrong context is not a win): precision@k against the student's true
  misconception tags from the synthetic ground truth.

Run it: ``python3 measure_tokens.py [--students S-01,S-07] [--repeats 3]``
Writes ``output/token_report.json`` + ``output/token_report.md``.
"""
from __future__ import annotations

import json
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .data import BY_ID
from .metrics import INSTRUCTION_CHARS, est_tokens

TokenCounter = Callable[[str], int]


def chars4_counter(text: str) -> int:
    return est_tokens(len(text))


def tiktoken_counter(model: str = "gpt-4o-mini") -> TokenCounter | None:
    """Real BPE counter iff tiktoken is already installed; else None."""
    try:
        import tiktoken  # type: ignore
    except ImportError:
        return None
    enc = tiktoken.encoding_for_model(model)
    return lambda text: len(enc.encode(text))


@dataclass
class Measurement:
    student: str
    path: str                 # "baseline_prompt_stuffing" | "meko_context_search"
    tokens: int
    chars: int
    method: str
    retrieved_ids: list
    precision_at_k: float | None

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def _instruction_block() -> str:
    # Same fixed overhead both paths (metrics.INSTRUCTION_CHARS chars).
    return "x" * INSTRUCTION_CHARS


def measure_student(memory, student: str,
                    counter: TokenCounter = chars4_counter,
                    method: str = "estimate: ceil(chars/4), mock data",
                    top_k: int = 5) -> list[Measurement]:
    """Measure both paths for one tutor-session opening.

    ``memory`` must already be seeded + diagnosed (pipeline state).
    Ground truth for precision: the student's private misconception
    tags in the datapack.
    """
    sizes = memory.snapshot_sizes()
    baseline_chars = INSTRUCTION_CHARS + sizes["total_chars"]
    baseline_text = _instruction_block() + "y" * sizes["total_chars"]

    ctx = memory.context_search(
        f"{student} miskonsepsi heredity evolusi", owner=student,
        top_k=top_k)
    hits = ctx["memories"]
    retrieved_text = "".join(h["memory"].text for h in hits)
    meko_chars = INSTRUCTION_CHARS + len(retrieved_text)
    meko_text = _instruction_block() + retrieved_text

    truth = {t for m in memory.list_memories(owner=student,
                                             kind="misconception")
             for t in m.tags if t in BY_ID}
    retrieved_tags = [next((t for t in h["memory"].tags if t in BY_ID), None)
                      for h in hits]
    precision = (round(sum(1 for t in retrieved_tags if t in truth)
                       / len(retrieved_tags), 4)
                 if retrieved_tags else None)

    return [
        Measurement(student, "baseline_prompt_stuffing",
                    counter(baseline_text), baseline_chars, method,
                    [], None),
        Measurement(student, "meko_context_search",
                    counter(meko_text), meko_chars, method,
                    [h["memory"].id for h in hits], precision),
    ]


def summarise(measurements: list[Measurement]) -> dict:
    by_path: dict[str, list[int]] = {}
    for m in measurements:
        by_path.setdefault(m.path, []).append(m.tokens)
    summary = {}
    for path, values in sorted(by_path.items()):
        summary[path] = {
            "n": len(values),
            "mean_tokens": round(statistics.fmean(values), 1),
            "median_tokens": statistics.median(values),
            "min_tokens": min(values), "max_tokens": max(values),
        }
    base = summary.get("baseline_prompt_stuffing", {}).get("mean_tokens")
    meko = summary.get("meko_context_search", {}).get("mean_tokens")
    if base and meko is not None:
        summary["mean_saving_percent"] = round(100 * (1 - meko / base), 1)
    precisions = [m.precision_at_k for m in measurements
                  if m.precision_at_k is not None]
    if precisions:
        summary["mean_precision_at_k"] = round(
            statistics.fmean(precisions), 4)
    return summary


def record_provider_usage(rows: list[dict], *, student: str, path: str,
                          usage: dict) -> dict:
    """Append a provider-reported usage row (live LLM runs only).

    Kept in a separate list from estimates by the caller; the method
    label makes mixing them up impossible in the report.
    """
    row = {"student": student, "path": path,
           "method": "provider-reported usage (live LLM call)",
           "prompt_tokens": usage.get("prompt_tokens"),
           "completion_tokens": usage.get("completion_tokens"),
           "total_tokens": usage.get("total_tokens")}
    rows.append(row)
    return row


def run_harness(students: list[str], repeats: int = 1,
                counter: TokenCounter | None = None,
                method: str | None = None) -> dict:
    """Seed+diagnose once (mock), then measure each student x repeats.

    Note: each measurement performs one context_search on the mock
    client (free, local). In a live run this would spend search quota —
    repeats>1 live is therefore refused by measure_tokens.py, not here,
    so the harness stays usable in tests with a fake transport.
    """
    from .agents import DiagnosisAgent
    from .data import KNOWLEDGE_DOCS, STUDENT_ANSWERS
    from .meko_client import make_client

    if counter is None:
        counter = chars4_counter
    if method is None:
        method = ("estimate: ceil(chars/4), mock data, fixed "
                  f"{INSTRUCTION_CHARS}-char instruction block on both paths")
    mem = make_client()  # mock default; harness never goes live itself
    for doc in KNOWLEDGE_DOCS:
        mem.knowledgebase_add(doc["title"], doc["text"])
    DiagnosisAgent(mem).run(STUDENT_ANSWERS)

    measurements: list[Measurement] = []
    for _ in range(repeats):
        for student in students:
            measurements.extend(measure_student(mem, student, counter,
                                                method or ""))
    return {
        "label": "TOKEN HARNESS — mock mode, synthetic data; numbers are "
                 "estimates unless method says provider-reported",
        "mode": getattr(mem, "mode", "mock"),
        "datapack_id": mem.datapack_id,
        "students": students, "repeats": repeats,
        "method": method,
        "state": "datapack seeded + diagnosed, measured at tutor-session "
                 "opening (before promote/questions) — the moment the "
                 "baseline would have to stuff the whole class history",
        "measurements": [m.as_dict() for m in measurements],
        "summary": summarise(measurements),
        "provider_usage_rows": [],
        "mock_call_counts": dict(mem.call_counts),
    }


def render_markdown(report: dict) -> str:
    s = report["summary"]
    lines = [
        "# IngatKelas — token report",
        "",
        f"> {report['label']}",
        f"> Method: {report['method']}",
        "",
        "| Path | n | mean | median | min | max |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for path in ("baseline_prompt_stuffing", "meko_context_search"):
        if path in s:
            r = s[path]
            lines.append(f"| {path} | {r['n']} | {r['mean_tokens']} | "
                         f"{r['median_tokens']} | {r['min_tokens']} | "
                         f"{r['max_tokens']} |")
    if "mean_saving_percent" in s:
        lines += ["", f"**Mean saving: {s['mean_saving_percent']}%** "
                      f"(precision@k mean: "
                      f"{s.get('mean_precision_at_k', 'n/a')})"]
    lines += ["", "Per-student detail: `token_report.json`. Live numbers "
                  "must be re-measured on the real datapack and reported "
                  "as measured, whatever they show."]
    return "\n".join(lines) + "\n"


def write_report(report: dict, out_dir: str | Path) -> tuple[Path, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "token_report.json"
    md_path = out / "token_report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path
