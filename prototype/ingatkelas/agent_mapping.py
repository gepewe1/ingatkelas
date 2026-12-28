"""Mapping: four agents -> one shared Meko datapack ``ingatkelas``.

This is the single source of truth for *who may read/write what* in the
datapack. It is data, not just documentation: the pipeline embeds it in
every demo result, the dashboard/README render from it, and tests assert
the invariants that make the Best Shared Memory story true:

* all four agents share exactly ONE datapack (``ingatkelas`` live,
  ``ingatkelas-mock`` offline) — sharing is the point, per-agent
  datapacks would defeat it;
* agents never hand student data to each other directly — every
  cross-agent fact travels through a datapack tool listed here;
* only the question agent promotes private -> collective, and what it
  promotes is anonymised (no student ids in collective text);
* the auditor is read-only over memories/artifacts (it writes only its
  own decision trace), so an audit can never rewrite the evidence.
"""
from __future__ import annotations

DATAPACK_NAME = "ingatkelas"        # live datapack created 20 Des 2026
DATAPACK_NAME_MOCK = "ingatkelas-mock"

AGENT_DATAPACK_MAP: dict[str, dict] = {
    "diagnosis": {
        "label": "Agen Diagnosa",
        "datapack": DATAPACK_NAME,
        "role": "Analisis jawaban kuis sintetis; simpan miskonsepsi "
                "sebagai memory privat per siswa (pseudonim).",
        "writes": ["conversation_create", "conversation_add_message",
                   "memory_add (scope=private, owner=S-xx)",
                   "table:misconception_counts (upsert)"],
        "reads": [],
        "privacy": "Satu-satunya penulis memory privat per siswa; "
                   "data sintetis/pseudonim, tanpa PII asli.",
    },
    "tutor_socratic": {
        "label": "Agen Tutor Socratic",
        "datapack": DATAPACK_NAME,
        "role": "Sesi baru; membuka dari miskonsepsi yang ditemukan "
                "context_search — tanpa diagnosis ulang.",
        "writes": ["conversation_create", "conversation_add_message"],
        "reads": ["context_search (memory+knowledge+conversations, "
                  "dibatasi owner=siswa hero)"],
        "privacy": "Hanya membaca memory siswa yang sedang ditutor; "
                   "tidak pernah menerima data siswa dari agen lain.",
    },
    "question_maker": {
        "label": "Agen Pembuat Soal Adaptif",
        "datapack": DATAPACK_NAME,
        "role": "Promote pola berulang (>=2 siswa) ke Collective Memory "
                "anonim; buat soal remedial dari pola kolektif + "
                "knowledge base; simpan artifact berversi.",
        "writes": ["memory_promote (private -> collective, anonim)",
                   "artifact_put remedial_set (v1 -> v2)"],
        "reads": ["list_memories (agregasi privat)",
                  "knowledgebase_search"],
        "privacy": "Teks kolektif tanpa ID siswa; provenance hanya di "
                   "promoted_from untuk auditor.",
    },
    "auditor": {
        "label": "Agen Auditor Guru",
        "datapack": DATAPACK_NAME,
        "role": "Jawab 'kenapa siswa X dapat remedial ini?' <2 menit "
                "dari decision trace: jawaban -> memory privat -> pola "
                "kolektif -> soal artifact.",
        "writes": ["trace (keputusan auditnya sendiri saja)"],
        "reads": ["list_memories (privat siswa + kolektif)",
                  "artifact_get remedial_set"],
        "privacy": "Read-only atas bukti; audit tidak bisa mengubah "
                   "memory/artifact yang diaudit.",
    },
}

# Pipeline-level (non-agent) datapack use, kept separate so the agent
# mapping above stays a clean four-row story for judges.
SYSTEM_DATAPACK_USE = {
    "seed": ["knowledgebase upload: knowledge/heredity.md + evolusi.md "
             "(sekali, saat aktivasi live)"],
    "dashboard": ["table:misconception_counts (frekuensi per topik)"],
}


def agent_mapping_summary(mode: str = "mock") -> dict:
    """JSON-safe summary embedded in demo results (deterministic)."""
    datapack = DATAPACK_NAME if mode == "live" else DATAPACK_NAME_MOCK
    return {
        "datapack": datapack,
        "mode": mode,
        "agents": {name: {**spec, "datapack": datapack}
                   for name, spec in AGENT_DATAPACK_MAP.items()},
        "system": SYSTEM_DATAPACK_USE,
        "invariant": "Empat agen berbagi satu datapack; tidak ada "
                     "pertukaran data siswa antar-agen di luar datapack.",
    }


def validate_mapping() -> list[str]:
    """Return invariant violations (empty list = mapping is sound)."""
    problems = []
    if set(AGENT_DATAPACK_MAP) != {"diagnosis", "tutor_socratic",
                                   "question_maker", "auditor"}:
        problems.append("mapping must contain exactly the four agents")
    datapacks = {s["datapack"] for s in AGENT_DATAPACK_MAP.values()}
    if datapacks != {DATAPACK_NAME}:
        problems.append(f"agents must share one datapack, got {datapacks}")
    promoters = [n for n, s in AGENT_DATAPACK_MAP.items()
                 if any("memory_promote" in w for w in s["writes"])]
    if promoters != ["question_maker"]:
        problems.append(f"only question_maker may promote, got {promoters}")
    auditor_writes = AGENT_DATAPACK_MAP["auditor"]["writes"]
    if any(not w.startswith("trace") for w in auditor_writes):
        problems.append("auditor must be read-only except its own trace")
    return problems
