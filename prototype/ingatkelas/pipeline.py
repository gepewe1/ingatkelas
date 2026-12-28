"""End-to-end demo pipeline: seed -> diagnose -> tutor (new session)
-> promote + adaptive questions -> audit -> dashboard data + metrics.

Client selection: mock by default (``make_client()`` with no env). Live
only when the caller passes a live-configured client/config — the
pipeline itself never reads a key and never decides to go live.
"""
from __future__ import annotations

from .agent_mapping import agent_mapping_summary
from .agents import (AdaptiveQuestionAgent, DiagnosisAgent,
                     SocraticTutorAgent, TeacherAuditorAgent)
from .data import KNOWLEDGE_DOCS, STUDENT_ANSWERS
from .meko_client import MekoClient, MekoConfig, MekoError, make_client
from .metrics import token_comparison

HERO_STUDENT = "S-07"  # demo story student from PLAN.md


def run_demo(hero: str = HERO_STUDENT, *,
             client: MekoClient | None = None,
             config: MekoConfig | None = None) -> dict:
    mem = client if client is not None else make_client(config)
    mode = getattr(mem, "mode", "mock")
    knowledge_seed = []
    for doc in KNOWLEDGE_DOCS:
        try:
            kid = mem.knowledgebase_add(doc["title"], doc["text"])
            knowledge_seed.append({"title": doc["title"], "status": "ok",
                                   "id": kid})
        except MekoError as exc:
            # Honest degradation, never silent: e.g. presigned S3 upload
            # unreachable from this network. Demo continues on shared
            # memory; knowledge_ref will be null until docs are uploaded
            # via the Meko Cloud UI.
            knowledge_seed.append({"title": doc["title"],
                                   "status": "failed", "error": str(exc)[:200]})
    mem.trace("system", "seed_knowledge",
              f"Knowledge seed: {knowledge_seed}")

    diagnosis = DiagnosisAgent(mem).run(STUDENT_ANSWERS)
    # Tutor is a fresh object/session: shared memory is its only source.
    tutor = SocraticTutorAgent(mem).open_session(hero)
    questions = AdaptiveQuestionAgent(mem).run()
    audit = TeacherAuditorAgent(mem).explain(hero)
    metrics = token_comparison(mem, tutor)

    label = ("MOCK MODE — synthetic data, local memory layer, "
             "no Meko account/API key/network used" if mode == "mock" else
             "LIVE MODE — synthetic data, Meko Cloud datapack "
             f"'{mem.datapack_id}' via MCP")
    return {
        "label": label,
        "mode": mode,
        "datapack_id": mem.datapack_id,
        "agent_mapping": agent_mapping_summary(mode),
        "knowledge_seed": knowledge_seed,
        "hero_student": hero,
        "diagnosis": diagnosis,
        "tutor_new_session": tutor,
        "adaptive_questions": {
            "promoted": questions["promoted"],
            "artifact_name": questions["artifact"]["name"],
            "artifact_versions": questions["artifact"]["versions"],
            "questions": questions["artifact"]["latest"]["content"]["questions"],
        },
        "auditor": audit,
        "dashboard": {
            "misconception_frequency": mem.table_misconception_frequency(),
            "students_total": len(STUDENT_ANSWERS),
            "students_diagnosed": len({d["student"]
                                       for d in diagnosis["diagnosed"]}),
            "students_clean": diagnosis["clean"],
            "collective_patterns": [
                {"id": m.id, "text": m.text, "tags": m.tags}
                for m in mem.list_memories(scope="collective")],
        },
        "token_metrics": metrics,
        "decision_traces": [
            {"id": t.id, "agent": t.agent, "action": t.action,
             "detail": t.detail, "refs": t.refs} for t in mem.traces],
        "_memory": mem,  # internal handle for server/tests; stripped in JSON
    }


def public_result(result: dict) -> dict:
    return {k: v for k, v in result.items() if not k.startswith("_")}
