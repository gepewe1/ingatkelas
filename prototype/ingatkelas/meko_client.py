"""Meko client interface + adapter (mock default, live MCP opt-in).

Design contract (see ../STATUS.md, ../PLAN.md, ../MEKO_ACTIVATION.md):

* **Mock is the default.** With no environment set, ``make_client()``
  returns the local :class:`~ingatkelas.memory.MockMeko`. No account, no
  API key, no network, $0. This is the mode judges run and the mode UI
  iteration uses, so free-tier quota is never burned while developing.
* **Live is explicit and fail-closed.** ``MEKO_MODE=live`` without
  ``MEKO_API_KEY`` raises :class:`MekoConfigError`; it never silently
  falls back to mock (a demo must never *look* live while being mock)
  and never guesses a key. Creating the key is Yuga's step; this module
  only reads it from the environment / a local ``.env`` file.
* **The key never leaks.** It is excluded from ``repr``, from
  :meth:`MekoConfig.public_summary`, from error messages (server text is
  scrubbed), and from every file this project writes.
* **Quota guard.** Free-tier allowances are lifetime (STATUS.md:
  conservative plan = 500 conversation turns, 500 searches/type). The
  live client counts every tool call and refuses to exceed
  ``MEKO_MAX_LIVE_CALLS`` (default 60, roughly one seed + one recorded
  demo) unless a human raises it deliberately.
* **Tool schemas are discovered, not assumed.** Tool *names* below come
  from STATUS.md (verified against Meko docs 20 Des 2026); argument
  *shapes* are best-effort and centralised in the ``_args_*`` builders.
  Activation step 1 is ``check_meko.py --live``, which calls
  ``tools/list`` and snapshots the real schemas so any mismatch is fixed
  in one place before seeding. Do not seed before that snapshot exists.

Agents depend only on the :class:`MekoClient` protocol, so swapping
mock <-> live changes one factory call in ``pipeline.py`` and nothing in
agent logic.
"""
from __future__ import annotations

import base64
import hashlib
import itertools
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol, runtime_checkable

from .memory import Memory, MockMeko, Trace

DEFAULT_MCP_URL = "https://mcp.mekodata.ai/mcp"   # STATUS.md, verified 20 Des
DEFAULT_DATAPACK_NAME = "ingatkelas"              # datapack created 20 Des
USER_AGENT = "meko-mcp-installer/1.0"             # required header, STATUS.md
MCP_PROTOCOL_VERSION = "2025-03-26"

# Tool names verified in STATUS.md. Argument shapes: see module docstring.
# Verified against the live tools/list snapshot 22 Des 2026
# (output/meko_tools_schema.json, 49 tools) and live probe 23 Des 2026.
EXPECTED_TOOLS = frozenset({
    "datapack_list", "datapack_describe",
    "conversation_create", "conversation_add_message",
    "memory_add", "memory_search", "memory_promote", "memory_get_all",
    "knowledgebase_search", "knowledgebase_upload_document",
    "context_search",
    "artifact_put", "artifact_get",
})
AGENT_ID = "ingatkelas"  # one shared agent identity; per-agent story is
# carried in conversation titles/metadata, memory_search is cross-agent.


class MekoError(RuntimeError):
    """Base error; messages are scrubbed of the API key before raising."""


class MekoConfigError(MekoError):
    """Live mode requested without the configuration it requires."""


class MekoAuthError(MekoError):
    """401/403 from the MCP endpoint (bad/revoked key or no access)."""


class MekoQuotaError(MekoError):
    """Local call budget exhausted; raised *before* the call is sent."""


def _scrub(text: str, secret: str | None) -> str:
    if secret:
        text = text.replace(secret, "<redacted>")
    # Belt and braces: redact anything that looks like a Meko key.
    return re.sub(r"mko_tkn_[A-Za-z0-9_\-]+", "<redacted>", text)


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

@dataclass
class MekoConfig:
    mode: str = "mock"                       # "mock" | "live"
    api_key: str | None = field(default=None, repr=False)
    datapack_id: str | None = None           # UUID from portal / datapack_list
    datapack_name: str = DEFAULT_DATAPACK_NAME
    mcp_url: str = DEFAULT_MCP_URL
    max_live_calls: int = 60
    timeout_s: float = 30.0

    def validate(self) -> "MekoConfig":
        if self.mode not in ("mock", "live"):
            raise MekoConfigError(
                f"MEKO_MODE must be 'mock' or 'live', got {self.mode!r}")
        if self.max_live_calls < 1:
            raise MekoConfigError("MEKO_MAX_LIVE_CALLS must be >= 1")
        if self.mode == "live":
            if not self.api_key:
                raise MekoConfigError(
                    "MEKO_MODE=live but MEKO_API_KEY is not set. Create the "
                    "key in the Meko portal (Settings > API Keys) and put it "
                    "in the local .env — see MEKO_ACTIVATION.md. Refusing to "
                    "fall back to mock silently.")
            if not self.mcp_url.startswith("https://"):
                raise MekoConfigError(
                    "MEKO_MCP_URL must be https:// in live mode (the API key "
                    "travels in the Authorization header).")
        return self

    def public_summary(self) -> dict:
        """Safe to print/log/commit: never contains the key."""
        return {
            "mode": self.mode,
            "datapack_name": self.datapack_name,
            "datapack_id_set": bool(self.datapack_id),
            "mcp_url": self.mcp_url,
            "api_key_set": bool(self.api_key),
            "max_live_calls": self.max_live_calls,
        }

    @classmethod
    def from_env(cls, env: dict | None = None,
                 env_file: str | Path | None = None) -> "MekoConfig":
        """Build from environment, optionally pre-loaded from a .env file.

        Real environment variables win over the file. The file is only
        read when explicitly passed (or when a ``.env`` sits next to the
        prototype root and ``env_file`` is the default sentinel) — tests
        pass an explicit dict and never touch the developer's .env.
        """
        merged: dict[str, str] = {}
        if env is None:
            if env_file is None:
                candidate = Path(__file__).resolve().parent.parent / ".env"
                env_file = candidate if candidate.exists() else None
            if env_file is not None:
                merged.update(load_env_file(env_file))
            merged.update({k: v for k, v in os.environ.items()
                           if k.startswith("MEKO_")})
        else:
            merged.update(env)
        return cls(
            mode=(merged.get("MEKO_MODE") or "mock").strip().lower(),
            api_key=(merged.get("MEKO_API_KEY") or "").strip() or None,
            datapack_id=(merged.get("MEKO_DATAPACK_ID") or "").strip() or None,
            datapack_name=(merged.get("MEKO_DATAPACK_NAME")
                           or DEFAULT_DATAPACK_NAME).strip(),
            mcp_url=(merged.get("MEKO_MCP_URL") or DEFAULT_MCP_URL).strip(),
            max_live_calls=int(merged.get("MEKO_MAX_LIVE_CALLS") or 60),
            timeout_s=float(merged.get("MEKO_TIMEOUT_S") or 30),
        ).validate()


def load_env_file(path: str | Path) -> dict[str, str]:
    """Minimal .env parser (KEY=value, # comments, optional quotes).

    Deliberately no shell expansion and no ``export`` execution: a .env
    file must never be able to run code.
    """
    out: dict[str, str] = {}
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, sep, value = line.partition("=")
        if not sep:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key.strip()] = value
    return out


# --------------------------------------------------------------------------
# Client interface the agents depend on
# --------------------------------------------------------------------------

@runtime_checkable
class MekoClient(Protocol):
    """Everything the four agents + pipeline + metrics may call.

    ``MockMeko`` (local) and ``MekoMCPClient`` (live) both satisfy this.
    ``list_memories`` exists so agents never reach into a concrete
    client's storage: mock filters its list, live answers from its
    session mirror (see MekoMCPClient docstring for the limitation).
    """

    datapack_id: str
    mode: str
    call_counts: dict
    traces: list

    def trace(self, agent: str, action: str, detail: str,
              refs=None) -> Trace: ...
    def conversation_create(self, title: str) -> str: ...
    def conversation_add_message(self, cid: str, role: str,
                                 text: str) -> str: ...
    def memory_add(self, owner: str, kind: str, text: str, tags=None,
                   source_refs=None, scope: str = "private") -> Memory: ...
    def memory_search(self, query: str, owner: str | None = None,
                      scope: str | None = None,
                      top_k: int = 5) -> list[dict]: ...
    def memory_promote(self, memory_ids: list[str], collective_text: str,
                       tags=None) -> Memory: ...
    def list_memories(self, owner: str | None = None,
                      scope: str | None = None,
                      kind: str | None = None) -> list[Memory]: ...
    def knowledgebase_add(self, title: str, text: str) -> str: ...
    def knowledgebase_search(self, query: str,
                             top_k: int = 3) -> list[dict]: ...
    def context_search(self, query: str, owner: str | None = None,
                       top_k: int = 5) -> dict: ...
    def artifact_put(self, name: str, content: dict) -> dict: ...
    def artifact_get(self, name: str,
                     version: int | None = None) -> dict | None: ...
    def table_upsert_misconception(self, misconception_id: str, topic: str,
                                   label: str) -> None: ...
    def table_misconception_frequency(self) -> list[dict]: ...
    def snapshot_sizes(self) -> dict: ...


def make_client(config: MekoConfig | None = None, *,
                transport: "Transport | None" = None) -> MekoClient:
    """Factory: mock unless live was explicitly configured + key present."""
    config = (config or MekoConfig.from_env()).validate()
    if config.mode == "mock":
        client = MockMeko(datapack_id=f"{config.datapack_name}-mock")
        client.mode = "mock"  # type: ignore[attr-defined]
        return client
    return MekoMCPClient(config, transport=transport)


# --------------------------------------------------------------------------
# Live MCP client (streamable HTTP, JSON-RPC 2.0, stdlib only)
# --------------------------------------------------------------------------

# transport(url, headers, payload, timeout) -> (status, headers, body_text)
Transport = Callable[[str, dict, dict, float], "tuple[int, dict, str]"]


def _urllib_transport(url: str, headers: dict, payload: dict,
                      timeout: float) -> tuple[int, dict, str]:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={**headers, "Content-Type": "application/json",
                 "Accept": "application/json, text/event-stream"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return (resp.status, dict(resp.headers.items()),
                    resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:  # 4xx/5xx still carry a body
        return (exc.code, dict(exc.headers.items()) if exc.headers else {},
                exc.read().decode("utf-8", "replace"))


def _parse_rpc_body(body: str, want_id) -> dict:
    """Accept a plain JSON body or an SSE stream of ``data:`` lines."""
    body = body.strip()
    if not body:
        return {}
    candidates = []
    if body.startswith("{"):
        candidates.append(body)
    else:
        candidates.extend(line[5:].strip() for line in body.splitlines()
                          if line.startswith("data:"))
    parsed = []
    for cand in candidates:
        try:
            parsed.append(json.loads(cand))
        except json.JSONDecodeError:
            continue
    for msg in parsed:                       # exact id match wins
        if isinstance(msg, dict) and msg.get("id") == want_id:
            return msg
    for msg in reversed(parsed):             # else last result/error frame
        if isinstance(msg, dict) and ("result" in msg or "error" in msg):
            return msg
    raise MekoError("Unparseable MCP response body (no JSON-RPC frame).")


def _tool_result_payload(result: dict) -> dict:
    """Normalise an MCP tools/call result to a plain dict (best effort).

    Handles structuredContent and text content containing JSON; anything
    else is preserved under ``_text`` so nothing is silently dropped.
    """
    if not isinstance(result, dict):
        return {"_raw": result}
    if isinstance(result.get("structuredContent"), dict):
        return result["structuredContent"]
    texts = [c.get("text", "") for c in result.get("content", [])
             if isinstance(c, dict) and c.get("type") == "text"]
    for text in texts:
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(parsed, dict):
            return parsed
        return {"_value": parsed}  # e.g. datapack_list returns a JSON array
    return {"_text": "\n".join(texts)} if texts else dict(result)


def _find_id(out, keys):
    if isinstance(out, list):
        for item in out:
            found = _find_id(item, keys)
            if found:
                return found
    if isinstance(out, dict):
        for k in keys:
            if out.get(k):
                return out[k]
        for v in out.values():
            found = _find_id(v, keys)
            if found:
                return found
    return None


def _first_list(out, keys) -> list:
    if isinstance(out, dict):
        for k in keys:
            if isinstance(out.get(k), list):
                return out[k]
    return []


def _hit_score(hit: dict) -> float:
    """Relevance in [0, 1] from a live search hit, whatever it calls it.

    The 23 Des live seed returned knowledge hits whose score field was
    not ``score``/``relevance`` (every ``knowledge_score`` landed 0.0),
    and the tool descriptions talk about vector *distance* floors, so
    accept similarity-style fields directly and convert a distance
    (0 = identical) to ``1 - distance``. Nested ``metadata`` is checked
    too. Unknown shape stays an honest 0.0, never invented.
    """
    sources = [hit]
    meta = hit.get("metadata")
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except json.JSONDecodeError:
            meta = None
    if isinstance(meta, dict):
        sources.append(meta)
    for src in sources:
        for key in ("score", "relevance", "similarity", "cosine",
                    "cosine_similarity", "rank_score", "hybrid_score"):
            value = src.get(key)
            if isinstance(value, (int, float)):
                return max(0.0, min(1.0, float(value)))
    for src in sources:
        for key in ("distance", "cosine_distance", "vector_distance"):
            value = src.get(key)
            if isinstance(value, (int, float)):
                return max(0.0, min(1.0, 1.0 - float(value)))
    return 0.0


def _post_presigned(url: str, fields: dict, filename: str,
                    data: bytes) -> None:
    """Multipart POST to a presigned S3 URL: fields in order, file last.
    No auth header: the presigned fields are the credential."""
    boundary = "----ingatkelas" + hashlib.sha256(data).hexdigest()[:16]
    body = b""
    for key, value in fields.items():
        body += (f"--{boundary}\r\nContent-Disposition: form-data; "
                 f'name="{key}"\r\n\r\n{value}\r\n').encode()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; "
             f'name="file"; filename="{filename}"\r\n'
             "Content-Type: text/markdown\r\n\r\n").encode()
    body += data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            if resp.status >= 300:
                raise MekoError(f"presigned upload HTTP {resp.status}")
    except urllib.error.HTTPError as exc:
        raise MekoError(
            f"presigned upload HTTP {exc.code}: "
            f"{exc.read().decode('utf-8', 'replace')[:300]}") from exc
    except Exception as exc:  # timeout/DNS/proxy: S3 host unreachable
        raise MekoError(f"presigned upload unreachable: {exc}") from exc


class MekoMCPClient:
    """Live adapter: same surface as MockMeko, backed by Meko Cloud MCP.

    Session mirror: memories/artifacts/traces created *through this
    client instance* are mirrored locally so ``list_memories``,
    ``artifact_get`` versioning, the frequency table and the auditor
    chain work exactly as in mock mode during a seed+demo run.
    Limitation (documented, not hidden): memories that already existed
    in the datapack before this process started are visible via
    ``memory_search``/``context_search`` but are not enumerated by
    ``list_memories`` until searched. The demo seeds and runs in one
    process, so this does not affect it; a future multi-process run
    should enumerate via the real list tool once its schema is captured
    by the preflight snapshot.
    """

    mode = "live"

    def __init__(self, config: MekoConfig,
                 transport: Transport | None = None):
        self.config = config.validate()
        if config.mode != "live":  # factory guards this; direct use too
            raise MekoConfigError("MekoMCPClient requires MEKO_MODE=live")
        self._transport = transport or _urllib_transport
        # datapack_id selects the datapack per call (STATUS.md); the name
        # is accepted as a fallback until preflight resolves the UUID.
        self.datapack_id = config.datapack_id or config.datapack_name
        self.call_counts: dict[str, int] = {}
        self.traces: list[Trace] = []
        self._mirror_memories: list[Memory] = []
        self._mirror_artifacts: dict[str, list[dict]] = {}
        self._mirror_knowledge: list[dict] = []
        self._table: dict[str, dict] = {}
        self._conv_chars = 0
        self._ids = itertools.count(1)
        self._rpc_id = itertools.count(1)
        self._current_conversation_id: str | None = None
        self._artifact_hashes: dict[str, str] = {}
        self._session_id: str | None = None
        self._initialised = False
        self._live_calls = 0

    # -- plumbing ---------------------------------------------------------
    def _headers(self) -> dict:
        headers = {"Authorization": f"Bearer {self.config.api_key}",
                   "User-Agent": USER_AGENT}
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    def _rpc(self, method: str, params: dict | None = None,
             *, notification: bool = False) -> dict:
        rpc_id = None if notification else next(self._rpc_id)
        payload: dict = {"jsonrpc": "2.0", "method": method}
        if rpc_id is not None:
            payload["id"] = rpc_id
        if params is not None:
            payload["params"] = params
        try:
            status, headers, body = self._transport(
                self.config.mcp_url, self._headers(), payload,
                self.config.timeout_s)
        except MekoError:
            raise
        except Exception as exc:  # DNS/TLS/timeout: no key in message
            raise MekoError(_scrub(
                f"MCP transport failure on {method}: {exc}",
                self.config.api_key)) from exc
        for key, value in headers.items():
            if key.lower() == "mcp-session-id":
                self._session_id = value
        if status in (401, 403):
            raise MekoAuthError(
                f"MCP endpoint returned {status} on {method}: API key "
                "rejected or lacking access. Check the key in the portal "
                "(Settings > API Keys); do not paste it into chat/repo.")
        if status >= 400:
            raise MekoError(_scrub(
                f"MCP endpoint returned {status} on {method}: "
                f"{body[:300]}", self.config.api_key))
        if notification or not body.strip():
            return {}
        msg = _parse_rpc_body(body, rpc_id)
        if "error" in msg:
            raise MekoError(_scrub(
                f"MCP error on {method}: {json.dumps(msg['error'])[:300]}",
                self.config.api_key))
        return msg.get("result") or {}

    def _ensure_initialised(self) -> None:
        if self._initialised:
            return
        self._rpc("initialize", {
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "ingatkelas", "version": "0.2.0"},
        })
        self._rpc("notifications/initialized", {}, notification=True)
        self._initialised = True

    def call_tool(self, name: str, arguments: dict) -> dict:
        """One quota-counted tools/call. Budget checked *before* sending."""
        if self._live_calls >= self.config.max_live_calls:
            raise MekoQuotaError(
                f"Live call budget exhausted ({self.config.max_live_calls} "
                f"calls this process; last tool would be {name}). Free-tier "
                "allowance is lifetime — raise MEKO_MAX_LIVE_CALLS only "
                "deliberately, after checking remaining quota in the portal.")
        self._ensure_initialised()
        self._live_calls += 1
        self.call_counts[name] = self.call_counts.get(name, 0) + 1
        result = self._rpc("tools/call",
                           {"name": name, "arguments": arguments})
        payload = _tool_result_payload(result)
        if (isinstance(result, dict) and result.get("isError")) or (
                isinstance(payload, dict) and payload.get("error")):
            raise MekoError(_scrub(
                f"Meko tool {name} returned an error: "
                f"{json.dumps(payload)[:300]}",
                self.config.api_key))
        return payload

    def list_tools(self) -> list[dict]:
        """tools/list — the preflight schema snapshot source (1 RPC)."""
        self._ensure_initialised()
        result = self._rpc("tools/list", {})
        tools = result.get("tools") if isinstance(result, dict) else None
        return tools if isinstance(tools, list) else []

    def _ensure_conversation(self) -> str:
        """Most tools require conversation_id for trace nesting (live
        schema 22 Des; omitting it returns conversation_id_required)."""
        if not self._current_conversation_id:
            self.conversation_create("IngatKelas system (trace nesting)")
        return self._current_conversation_id  # type: ignore[return-value]

    def _conv(self, args: dict) -> dict:
        return {"conversation_id": self._ensure_conversation(),
                "agent_id": AGENT_ID, **self._dp(args)}

    def datapack_list(self, query: str | None = None) -> dict:
        args: dict = {}
        if query:
            args["query"] = query
        return self.call_tool("datapack_list", self._conv(args))

    def resolve_datapack(self) -> str:
        """Resolve datapack name -> UUID via datapack_list (1 tool call
        plus the trace-nesting conversation if none exists yet)."""
        out = self.datapack_list(query=self.config.datapack_name)
        rows = out.get("_value") or out.get("datapacks") or []
        for row in rows:
            if isinstance(row, dict) and row.get(
                    "datapack_name") == self.config.datapack_name:
                self.datapack_id = str(row["datapack_id"])
                return self.datapack_id
        raise MekoError(
            f"datapack {self.config.datapack_name!r} not found in "
            "datapack_list; check the portal account/name.")

    # -- argument builders (single place to fix after schema snapshot) ----
    def _dp(self, args: dict) -> dict:
        return {"datapack_id": self.datapack_id, **args}

    # -- traces (local mirror; server-side traces are Meko's own) ---------
    def trace(self, agent: str, action: str, detail: str,
              refs=None) -> Trace:
        t = Trace(f"trace-{next(self._ids):04d}", agent, action, detail,
                  list(refs or []))
        self.traces.append(t)
        return t

    # -- conversations ------------------------------------------------------
    def conversation_create(self, title: str) -> str:
        out = self.call_tool("conversation_create", self._dp({
            "agent_id": AGENT_ID, "title": title,
            "metadata": json.dumps({"app": "ingatkelas"})}))
        cid = out.get("conversation_id") or out.get("id")
        if not cid:
            raise MekoError(f"conversation_create returned no id: "
                            f"{json.dumps(out)[:200]}")
        self._current_conversation_id = str(cid)
        self._conv_chars += len(title)
        return str(cid)

    def conversation_add_message(self, cid: str, role: str,
                                 text: str) -> str:
        # Live schema: a message is an (input, output) turn pair.
        if role == "tutor":
            turn = {"input": "(sesi tutor Socratic dibuka)",
                    "output": text}
        else:
            turn = {"input": text,
                    "output": f"Jawaban {role} tercatat untuk diagnosis."}
        out = self.call_tool("conversation_add_message", self._dp({
            "conversation_id": cid, "agent_id": AGENT_ID, **turn,
            "metadata": json.dumps({"role": role})}))
        self._current_conversation_id = cid
        self._conv_chars += len(text)
        return str(out.get("message_id") or out.get("id")
                   or f"msg-live-{next(self._ids):04d}")

    # -- memory -------------------------------------------------------------
    def memory_add(self, owner: str, kind: str, text: str, tags=None,
                   source_refs=None, scope: str = "private") -> Memory:
        out = self.call_tool("memory_add", self._conv({
            "text": text,
            # Live schema: metadata is a JSON *string*.
            "metadata": json.dumps(
                {"owner": owner, "kind": kind, "scope": scope,
                 "tags": list(tags or []),
                 "source_refs": list(source_refs or [])}),
        }))
        mem_id = _find_id(out, ("memory_id", "id"))
        if not mem_id:
            raise MekoError(f"memory_add returned no id: "
                            f"{json.dumps(out)[:200]}")
        mem = Memory(str(mem_id),
                     self.datapack_id, scope, owner, kind, text,
                     list(tags or []), list(source_refs or []))
        self._mirror_memories.append(mem)
        return mem

    def _normalise_memory_hit(self, hit) -> dict | None:
        if not isinstance(hit, dict):
            return None
        text = (hit.get("text") or hit.get("memory") or hit.get("data")
                or hit.get("content") or "")
        meta = hit.get("metadata")
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except json.JSONDecodeError:
                meta = {}
        if not isinstance(meta, dict):
            meta = {}
        if not meta.get("owner"):
            # Enrich (never invent a hit): if this live hit is a memory
            # this process created, recover its owner/tags from the mirror.
            mirror = next((m for m in self._mirror_memories
                           if m.id == str(hit.get("memory_id")
                                          or hit.get("id"))
                           or (text and m.text == text)), None)
            if mirror is not None:
                meta = {"owner": mirror.owner, "kind": mirror.kind,
                        "scope": mirror.scope, "tags": mirror.tags,
                        "source_refs": mirror.source_refs}
        mem = Memory(
            str(hit.get("memory_id") or hit.get("id") or "mem-unknown"),
            self.datapack_id,
            str(meta.get("scope") or hit.get("scope") or "private"),
            str(meta.get("owner") or hit.get("owner") or "unknown"),
            str(meta.get("kind") or hit.get("kind") or "memory"),
            str(text),
            list(meta.get("tags") or hit.get("tags") or []),
            list(meta.get("source_refs") or []))
        return {"memory": mem, "score": _hit_score(hit)}

    def memory_search(self, query: str, owner: str | None = None,
                      scope: str | None = None,
                      top_k: int = 5) -> list[dict]:
        out = self.call_tool("memory_search",
                             self._conv({"query": query, "limit": top_k}))
        raw = _first_list(out, ("memories", "results", "_value"))
        hits = [h for h in (self._normalise_memory_hit(r) for r in raw) if h]
        if owner is not None:
            hits = [h for h in hits if h["memory"].owner == owner]
        if scope is not None:
            hits = [h for h in hits if h["memory"].scope == scope]
        return hits[:top_k]

    def memory_promote(self, memory_ids: list[str], collective_text: str,
                       tags=None) -> Memory:
        # Live memory_promote MOVES memories into shared knowledge and
        # evicts them from the private store (tool description, 22 Des
        # snapshot). Promoting the private student memories directly
        # would destroy the per-student audit chain and leak identity
        # into shared knowledge. So: store ONE anonymised collective
        # memory first, then promote that. Private memories stay private.
        mem = self.memory_add(owner="class", kind="collective_pattern",
                              text=collective_text, tags=tags,
                              scope="collective")
        self.call_tool("memory_promote", self._conv({
            "memory_ids": [mem.id]}))
        mem.promoted_from = list(memory_ids)
        return mem

    def list_memories(self, owner: str | None = None,
                      scope: str | None = None,
                      kind: str | None = None) -> list[Memory]:
        return [m for m in self._mirror_memories
                if (owner is None or m.owner == owner)
                and (scope is None or m.scope == scope)
                and (kind is None or m.kind == kind)]

    # -- knowledge base -------------------------------------------------------
    def knowledgebase_add(self, title: str, text: str) -> str:
        """Seed one knowledge doc via presigned S3 upload (live schema:
        filename/size/content_hash/content_head_base64 -> url+fields,
        then multipart POST with file last; indexing is async)."""
        data = text.encode("utf-8")
        filename = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower()
        filename = f"{filename or 'knowledge'}.md"
        out = self.call_tool("knowledgebase_upload_document", self._conv({
            "filename": filename, "size": len(data),
            "content_hash": hashlib.sha256(data).hexdigest(),
            "content_head_base64": base64.b64encode(data[:3072]).decode(),
        }))
        url, fields = out.get("url"), out.get("fields")
        if url and isinstance(fields, dict):
            _post_presigned(url, fields, filename, data)
        kid = str(out.get("document_id") or out.get("key")
                  or out.get("id") or filename)
        self._mirror_knowledge.append({"id": kid, "title": title,
                                       "text": text})
        return kid

    def knowledgebase_search(self, query: str, top_k: int = 3) -> list[dict]:
        out = self.call_tool("knowledgebase_search",
                             self._conv({"query": query, "limit": top_k}))
        raw = _first_list(out, ("results", "documents", "chunks", "_value"))
        hits = []
        for r in raw:
            if isinstance(r, dict):
                hits.append({
                    "doc": {"id": str(r.get("document_id") or r.get("id")
                                      or r.get("key") or "?"),
                            "title": str(r.get("title") or r.get("filename")
                                         or ""),
                            "text": str(r.get("text") or r.get("content")
                                        or r.get("chunk") or "")},
                    "score": _hit_score(r)})
        return hits[:top_k]

    def context_search(self, query: str, owner: str | None = None,
                       top_k: int = 5) -> dict:
        out = self.call_tool("context_search",
                             self._conv({"query": query, "limit": top_k}))
        mem_raw = _first_list(out, ("memories", "memory", "memory_results"))
        if not mem_raw and isinstance(out.get("results"), dict):
            mem_raw = _first_list(out["results"], ("memories", "memory"))
        hits = [h for h in (self._normalise_memory_hit(r) for r in mem_raw) if h]
        if owner is not None:
            hits = [h for h in hits if h["memory"].owner == owner]
        kb_raw = _first_list(out, ("knowledge", "knowledgebase",
                                   "knowledge_base", "knowledge_results"))
        knowledge = [{"doc": {"id": str(r.get("document_id") or r.get("id")
                                        or "?"),
                              "title": str(r.get("title") or ""),
                              "text": str(r.get("text") or r.get("content")
                                          or r.get("chunk") or "")},
                      "score": _hit_score(r)}
                     for r in kb_raw if isinstance(r, dict)]
        conv_raw = _first_list(out, ("conversations", "conversation",
                                     "conversation_results"))
        conversations = [{"conversation_id": r.get("conversation_id"),
                          "message_id": r.get("message_id") or r.get("id"),
                          "text": str(r.get("text") or r.get("content") or ""),
                          "score": _hit_score(r)}
                         for r in conv_raw if isinstance(r, dict)]
        return {"memories": hits[:top_k], "knowledge": knowledge[:3],
                "conversations": conversations[:top_k]}

    # -- artifacts ------------------------------------------------------------
    def artifact_put(self, name: str, content: dict) -> dict:
        # Live schema: filename + content_base64 + content_type.
        # Same bytes twice is idempotent server-side; versioning here is
        # the session mirror's count, labelled as such in reports.
        data = json.dumps(content, ensure_ascii=False,
                          indent=2).encode("utf-8")
        out = self.call_tool("artifact_put", self._conv({
            "filename": f"{name}.json",
            "content_base64": base64.b64encode(data).decode(),
            "content_type": "application/json"}))
        versions = self._mirror_artifacts.setdefault(name, [])
        entry = {"name": name,
                 "version": len(versions) + 1,
                 "content_hash": out.get("content_hash") or out.get("hash"),
                 "content": content}
        if entry["content_hash"]:
            self._artifact_hashes[name] = str(entry["content_hash"])
        versions.append(entry)
        return entry

    def artifact_get(self, name: str,
                     version: int | None = None) -> dict | None:
        versions = self._mirror_artifacts.get(name, [])
        if versions:  # session mirror first: no quota spent re-reading
            if version is None:
                return versions[-1]
            return next((v for v in versions if v["version"] == version), None)
        content_hash = self._artifact_hashes.get(name)
        if not content_hash:
            return None  # live artifact_get is by content_hash only
        out = self.call_tool("artifact_get",
                             self._conv({"content_hash": content_hash}))
        if not out or out.get("_text") == "":
            return None
        content = out.get("content")
        if isinstance(content, str):
            try:
                content = json.loads(content)
            except json.JSONDecodeError:
                content = {"_text": content}
        return {"name": name, "version": int(out.get("version") or 1),
                "content": content or {}}

    # -- frequency table --------------------------------------------------------
    # Postgres-in-datapack SQL access is a separate endpoint whose shape is
    # not yet verified (STATUS.md); until preflight confirms it, the table
    # is maintained in the session mirror and labelled as such in reports.
    # It is never silently presented as a live SQL result.
    def table_upsert_misconception(self, misconception_id: str, topic: str,
                                   label: str) -> None:
        row = self._table.setdefault(
            misconception_id,
            {"misconception_id": misconception_id, "topic": topic,
             "label": label, "student_count": 0})
        row["student_count"] += 1

    def table_misconception_frequency(self) -> list[dict]:
        return sorted(self._table.values(),
                      key=lambda r: (-r["student_count"],
                                     r["misconception_id"]))

    def snapshot_sizes(self) -> dict:
        mem = sum(len(m.text) for m in self._mirror_memories)
        kb = sum(len(d["text"]) for d in self._mirror_knowledge)
        return {"conversation_chars": self._conv_chars, "memory_chars": mem,
                "knowledge_chars": kb,
                "total_chars": self._conv_chars + mem + kb}
