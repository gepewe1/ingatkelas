"""Four deterministic agents sharing ONE datapack (mock or live).

Crucial design point for Best Shared Memory: agents never pass student
data to each other directly. Each agent is constructed with only the
shared memory layer; whatever it knows about a student it retrieved from
the datapack. The tutor in particular is a brand-new session/object —
it proves "never diagnose twice" by opening with the stored
misconception it found via context_search, not by being handed it.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from .data import BY_ID, MISCONCEPTIONS
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # agents depend on the interface, never a concrete client
    from .meko_client import MekoClient


def detect_misconceptions(answer_text: str) -> list[dict]:
    low = answer_text.lower()
    found = []
    for m in MISCONCEPTIONS:
        if any(all(part in low for part in group) for group in m["patterns"]):
            found.append(m)
    return found


class DiagnosisAgent:
    name = "diagnosis"

    def __init__(self, memory: "MekoClient"):
        self.mem = memory

    def run(self, answers: list[dict]) -> dict:
        cid = self.mem.conversation_create("Kuis diagnostik Biologi XII (sintetis)")
        diagnosed, clean = [], []
        for row in answers:
            mid = self.mem.conversation_add_message(
                cid, row["student"], f"{row['question']} -> {row['answer']}")
            found = detect_misconceptions(row["answer"])
            if not found:
                clean.append(row["student"])
                continue
            for m in found:
                mem = self.mem.memory_add(
                    owner=row["student"], kind="misconception",
                    text=(f"{row['student']} menunjukkan miskonsepsi {m['id']} "
                          f"({m['topic']}): {m['label']}. "
                          f"Konsep benar: {m['correct']}"),
                    tags=[m["id"], m["topic"], "miskonsepsi"],
                    source_refs=[mid])
                self.mem.table_upsert_misconception(m["id"], m["topic"], m["label"])
                self.mem.trace(self.name, "diagnose",
                               f"{row['student']}: {m['id']} {m['label']}",
                               refs=[mid, mem.id])
                diagnosed.append({"student": row["student"],
                                  "misconception_id": m["id"],
                                  "memory_id": mem.id, "message_id": mid})
        return {"conversation_id": cid, "diagnosed": diagnosed, "clean": clean}


class SocraticTutorAgent:
    """A NEW session. Knows nothing except what context_search returns."""

    name = "tutor_socratic"

    def __init__(self, memory: "MekoClient"):
        self.mem = memory

    def open_session(self, student: str) -> dict:
        query = f"{student} miskonsepsi heredity evolusi"
        ctx = self.mem.context_search(query, owner=student, top_k=5)
        hits = [h for h in ctx["memories"] if h["memory"].kind == "misconception"]
        cid = self.mem.conversation_create(f"Sesi tutor Socratic {student} (baru)")
        if not hits:
            opener = (f"Halo {student}, kita mulai dari topik yang ingin kamu "
                      f"dalami hari ini — belum ada catatan miskonsepsi untukmu.")
            self.mem.conversation_add_message(cid, "tutor", opener)
            self.mem.trace(self.name, "open_session_no_memory", opener, refs=[cid])
            return {"student": student, "conversation_id": cid, "opener": opener,
                    "retrieved": [], "rediagnosed": False}
        top = hits[0]["memory"]
        mid_tag = next((t for t in top.tags if t in BY_ID), None)
        question = BY_ID[mid_tag]["socratic"][0] if mid_tag else ""
        opener = (f"Halo {student}, sesi lalu kamu sempat beranggapan: "
                  f"\"{BY_ID[mid_tag]['label'] if mid_tag else top.text}\" "
                  f"Kita bedah pelan-pelan ya. {question}")
        msg = self.mem.conversation_add_message(cid, "tutor", opener)
        self.mem.trace(self.name, "open_session_from_shared_memory",
                       f"Retrieved {top.id} (score {hits[0]['score']}) for "
                       f"{student}; no re-diagnosis performed.",
                       refs=[top.id, msg])
        return {"student": student, "conversation_id": cid, "opener": opener,
                "retrieved": [{"memory_id": h["memory"].id, "score": h["score"],
                               "misconception_id": next(
                                   (t for t in h["memory"].tags if t in BY_ID), None)}
                              for h in hits],
                "rediagnosed": False}


class AdaptiveQuestionAgent:
    name = "question_maker"

    def __init__(self, memory: "MekoClient", promote_threshold: int = 2):
        self.mem = memory
        self.threshold = promote_threshold

    def run(self) -> dict:
        # 1) Aggregate private memories; promote recurring patterns (>=N
        #    distinct students) to anonymised Collective Memory.
        by_misc: dict[str, list] = defaultdict(list)
        for m in self.mem.list_memories(scope="private",
                                        kind="misconception"):
            tag = next((t for t in m.tags if t in BY_ID), None)
            if tag:
                by_misc[tag].append(m)
        promoted = []
        for misc_id, mems in sorted(by_misc.items()):
            students = {m.owner for m in mems}
            if len(students) < self.threshold:
                continue
            info = BY_ID[misc_id]
            collective = self.mem.memory_promote(
                [m.id for m in mems],
                collective_text=(
                    f"Pola kelas {misc_id} ({info['topic']}): {info['label']} — "
                    f"muncul pada {len(students)} siswa (agregat anonim). "
                    f"Konsep benar: {info['correct']}"),
                tags=[misc_id, info["topic"], "collective"])
            self.mem.trace(self.name, "promote_to_collective",
                           f"{misc_id} promoted from {len(mems)} private "
                           f"memories / {len(students)} students (anonymised).",
                           refs=[collective.id, *collective.promoted_from])
            promoted.append({"misconception_id": misc_id,
                             "collective_memory_id": collective.id,
                             "student_count": len(students)})

        # 2) Build remedial set from collective patterns + knowledge base.
        questions = []
        for p in promoted:
            info = BY_ID[p["misconception_id"]]
            kb = self.mem.knowledgebase_search(
                f"{info['topic']} {info['label']}", top_k=1)
            q = dict(info["remedial"])
            q.update({"misconception_id": info["id"],
                      "collective_memory_id": p["collective_memory_id"],
                      "knowledge_ref": kb[0]["doc"]["id"] if kb else None,
                      "knowledge_score": kb[0]["score"] if kb else 0.0})
            questions.append(q)
        v1 = self.mem.artifact_put("remedial_set", {"questions": questions})
        self.mem.trace(self.name, "artifact_v1",
                       f"Remedial set v1: {len(questions)} questions from "
                       f"collective patterns.", refs=[p["collective_memory_id"]
                                                      for p in promoted])

        # 3) v2: add difficulty tier + teacher note (shows versioning).
        questions_v2 = [dict(q, difficulty="remedial-1",
                             teacher_note="Bahasa dulu di sesi tutor, baru "
                                          "dikerjakan mandiri.")
                        for q in questions]
        v2 = self.mem.artifact_put("remedial_set", {"questions": questions_v2})
        self.mem.trace(self.name, "artifact_v2",
                       "Remedial set v2 adds difficulty tier + teacher note.",
                       refs=[])
        return {"promoted": promoted,
                "artifact": {"name": "remedial_set",
                             "versions": [v1["version"], v2["version"]],
                             "latest": v2}}


class TeacherAuditorAgent:
    name = "auditor"

    def __init__(self, memory: "MekoClient"):
        self.mem = memory

    def explain(self, student: str) -> dict:
        """Answer 'why did this student get this remedial?' from traces only."""
        private = self.mem.list_memories(owner=student,
                                         kind="misconception")
        chain, lines = [], []
        artifact = self.mem.artifact_get("remedial_set")
        questions = artifact["content"]["questions"] if artifact else []
        for m in private:
            misc_id = next((t for t in m.tags if t in BY_ID), None)
            collective = next((c for c in self.mem.list_memories(
                                   scope="collective")
                               if m.id in c.promoted_from), None)
            question = next((q for q in questions
                             if q["misconception_id"] == misc_id), None)
            answer_refs = list(m.source_refs)
            chain.append({
                "student": student, "misconception_id": misc_id,
                "answer_message_refs": answer_refs,
                "private_memory_id": m.id,
                "collective_memory_id": collective.id if collective else None,
                "remedial_question": question["stem"] if question else None,
                "artifact_version": artifact["version"] if artifact else None,
                "complete": bool(answer_refs and collective and question),
            })
            lines.append(
                f"{student} -> jawaban kuis {answer_refs} -> memory privat "
                f"{m.id} ({misc_id}: {BY_ID[misc_id]['label'] if misc_id else '?'})"
                + (f" -> pola kolektif {collective.id}" if collective
                   else " -> (belum ter-promote: pola belum mencapai ambang kelas)")
                + (f" -> soal remedial artifact v{artifact['version']}: "
                   f"\"{question['stem']}\"" if question else
                   " -> (belum ada soal remedial untuk pola ini)"))
        result = {"student": student, "chain": chain,
                  "explanation": "\n".join(lines) or
                  f"Tidak ada miskonsepsi tercatat untuk {student}.",
                  "all_complete": bool(chain) and all(c["complete"] for c in chain)}
        self.mem.trace(self.name, "audit_explanation",
                       f"Explained remedial for {student}: "
                       f"{len(chain)} chain(s), complete={result['all_complete']}.",
                       refs=[c["private_memory_id"] for c in chain])
        return result


def misconception_counter(memory: "MekoClient") -> Counter:
    return Counter(next((t for t in m.tags if t in BY_ID), "?")
                   for m in memory.list_memories(kind="misconception"))
