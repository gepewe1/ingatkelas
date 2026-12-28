"""Mock Meko memory layer (local, $0, no network, no API key).

This mirrors the *shape* of the real Meko datapack API documented in
../../STATUS.md so the four agents can later swap this class for a real
MCP client without changing agent logic:

    MockMeko method            -> real Meko MCP tool
    -------------------------     --------------------------
    datapack_create            -> datapack_create / datapack_list
    conversation_create        -> conversation_create
    conversation_add_message   -> conversation_add_message
    memory_add                 -> memory_add
    memory_search              -> memory_search
    memory_promote             -> memory_promote (private -> collective)
    knowledgebase_add/search   -> knowledgebase upload / knowledgebase_search
    context_search             -> context_search (memory+knowledge+conversations)
    artifact_put / artifact_get-> artifact_put / artifact_get (versioned)
    table_* (misconception_*)  -> Postgres table inside the datapack (SQL)
    traces                     -> decision traces

Everything is in-memory and deterministic: ids are sequential, search is
keyword-overlap scoring. That is intentional for mock mode — the demo must
be reproducible offline and must never burn free-tier quota while iterating.
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"yang", "dan", "di", "ke", "dari", "ini", "itu", "adalah", "untuk",
         "dengan", "pada", "tidak", "akan", "atau", "juga", "the", "a", "of"}


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 2}


def relevance(query: str, text: str) -> float:
    """Keyword-overlap score in [0, 1]. Mock stand-in for hybrid search."""
    q, t = _tokens(query), _tokens(text)
    if not q or not t:
        return 0.0
    return round(len(q & t) / len(q), 4)


@dataclass
class Memory:
    id: str
    datapack_id: str
    scope: str            # "private" | "collective"
    owner: str            # pseudonymous student id, or "class" when collective
    kind: str             # e.g. "misconception"
    text: str
    tags: list[str] = field(default_factory=list)
    source_refs: list[str] = field(default_factory=list)  # conversation/message ids
    promoted_from: list[str] = field(default_factory=list)


@dataclass
class Trace:
    id: str
    agent: str
    action: str
    detail: str
    refs: list[str] = field(default_factory=list)  # ids this step depends on


class MockMeko:
    """One datapack = one class. Agents share ONLY through this object.

    Satisfies the ``MekoClient`` protocol in meko_client.py; it is the
    default client (mock mode) and the offline mode judges run.
    """

    mode = "mock"

    def __init__(self, datapack_id: str = "ingatkelas-mock"):
        self.datapack_id = datapack_id
        self.memories: list[Memory] = []
        self.conversations: dict[str, list[dict]] = {}
        self.knowledge: list[dict] = []
        self.artifacts: dict[str, list[dict]] = {}   # name -> [v1, v2, ...]
        self.traces: list[Trace] = []
        # Mock "Postgres inside the datapack": misconception frequency table.
        self.table_misconception_counts: dict[str, dict] = {}
        self._ids = itertools.count(1)
        self.call_counts: dict[str, int] = {}

    # -- internals ---------------------------------------------------------
    def _next(self, prefix: str) -> str:
        return f"{prefix}-{next(self._ids):04d}"

    def _count(self, op: str) -> None:
        self.call_counts[op] = self.call_counts.get(op, 0) + 1

    def trace(self, agent: str, action: str, detail: str, refs=None) -> Trace:
        t = Trace(self._next("trace"), agent, action, detail, list(refs or []))
        self.traces.append(t)
        return t

    # -- conversations ------------------------------------------------------
    def conversation_create(self, title: str) -> str:
        self._count("conversation_create")
        cid = self._next("conv")
        self.conversations[cid] = [{"role": "system", "text": title}]
        return cid

    def conversation_add_message(self, cid: str, role: str, text: str) -> str:
        self._count("conversation_add_message")
        mid = self._next("msg")
        self.conversations.setdefault(cid, []).append(
            {"id": mid, "role": role, "text": text})
        return mid

    # -- memory -------------------------------------------------------------
    def memory_add(self, owner: str, kind: str, text: str,
                   tags=None, source_refs=None, scope: str = "private") -> Memory:
        self._count("memory_add")
        m = Memory(self._next("mem"), self.datapack_id, scope, owner, kind,
                   text, list(tags or []), list(source_refs or []))
        self.memories.append(m)
        return m

    def memory_search(self, query: str, owner: str | None = None,
                      scope: str | None = None, top_k: int = 5) -> list[dict]:
        self._count("memory_search")
        hits = []
        for m in self.memories:
            if owner is not None and m.owner != owner:
                continue
            if scope is not None and m.scope != scope:
                continue
            score = relevance(query, m.text + " " + " ".join(m.tags))
            if score > 0:
                hits.append({"memory": m, "score": score})
        hits.sort(key=lambda h: (-h["score"], h["memory"].id))
        return hits[:top_k]

    def memory_promote(self, memory_ids: list[str], collective_text: str,
                       tags=None) -> Memory:
        """Private memories -> one anonymised Collective Memory entry.

        The collective entry deliberately carries NO student ids: only the
        aggregated pattern. Provenance (which private memories fed it) is
        kept in promoted_from for the auditor, not in the shared text.
        """
        self._count("memory_promote")
        m = self.memory_add(owner="class", kind="collective_pattern",
                            text=collective_text, tags=tags, scope="collective")
        m.promoted_from = list(memory_ids)
        return m

    def list_memories(self, owner: str | None = None,
                      scope: str | None = None,
                      kind: str | None = None) -> list[Memory]:
        """Enumerate memories (interface method; agents must not read
        ``self.memories`` directly — the live client has no such list)."""
        return [m for m in self.memories
                if (owner is None or m.owner == owner)
                and (scope is None or m.scope == scope)
                and (kind is None or m.kind == kind)]

    # -- knowledge base -------------------------------------------------------
    def knowledgebase_add(self, title: str, text: str) -> str:
        self._count("knowledgebase_add")
        kid = self._next("kb")
        self.knowledge.append({"id": kid, "title": title, "text": text})
        return kid

    def knowledgebase_search(self, query: str, top_k: int = 3) -> list[dict]:
        self._count("knowledgebase_search")
        hits = [{"doc": d, "score": relevance(query, d["title"] + " " + d["text"])}
                for d in self.knowledge]
        hits = [h for h in hits if h["score"] > 0]
        hits.sort(key=lambda h: (-h["score"], h["doc"]["id"]))
        return hits[:top_k]

    # -- unified context search ------------------------------------------------
    def context_search(self, query: str, owner: str | None = None,
                       top_k: int = 5) -> dict:
        """Memory + knowledge + conversations in parallel (mock: sequential)."""
        self._count("context_search")
        conv_hits = []
        for cid, msgs in self.conversations.items():
            for msg in msgs:
                score = relevance(query, msg.get("text", ""))
                if score > 0:
                    conv_hits.append({"conversation_id": cid,
                                      "message_id": msg.get("id"),
                                      "text": msg["text"], "score": score})
        conv_hits.sort(key=lambda h: (-h["score"], h["message_id"] or ""))
        return {
            "memories": self.memory_search(query, owner=owner, top_k=top_k),
            "knowledge": self.knowledgebase_search(query, top_k=3),
            "conversations": conv_hits[:top_k],
        }

    # -- artifacts (versioned) ---------------------------------------------------
    def artifact_put(self, name: str, content: dict) -> dict:
        self._count("artifact_put")
        versions = self.artifacts.setdefault(name, [])
        entry = {"name": name, "version": len(versions) + 1, "content": content}
        versions.append(entry)
        return entry

    def artifact_get(self, name: str, version: int | None = None) -> dict | None:
        self._count("artifact_get")
        versions = self.artifacts.get(name, [])
        if not versions:
            return None
        if version is None:
            return versions[-1]
        return next((v for v in versions if v["version"] == version), None)

    # -- mock Postgres table ------------------------------------------------------
    def table_upsert_misconception(self, misconception_id: str, topic: str,
                                   label: str) -> None:
        self._count("sql_upsert")
        row = self.table_misconception_counts.setdefault(
            misconception_id,
            {"misconception_id": misconception_id, "topic": topic,
             "label": label, "student_count": 0})
        row["student_count"] += 1

    def table_misconception_frequency(self) -> list[dict]:
        """SELECT ... ORDER BY student_count DESC (mock)."""
        self._count("sql_select")
        return sorted(self.table_misconception_counts.values(),
                      key=lambda r: (-r["student_count"], r["misconception_id"]))

    # -- serialisation helpers ------------------------------------------------------
    def snapshot_sizes(self) -> dict:
        """Character sizes used by the token-metrics baseline (see metrics.py)."""
        conv = sum(len(m.get("text", ""))
                   for msgs in self.conversations.values() for m in msgs)
        mem = sum(len(m.text) for m in self.memories)
        kb = sum(len(d["text"]) for d in self.knowledge)
        return {"conversation_chars": conv, "memory_chars": mem,
                "knowledge_chars": kb, "total_chars": conv + mem + kb}
