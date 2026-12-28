"""Adapter tests: python3 -m unittest discover -s tests -v

No network, no real key: the live client is exercised against a fake
in-process MCP transport. The fake key below is invented for tests and
must never appear in reprs, summaries, or error messages.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingatkelas.agent_mapping import (AGENT_DATAPACK_MAP,  # noqa: E402
                                      agent_mapping_summary,
                                      validate_mapping)
from ingatkelas.meko_client import (EXPECTED_TOOLS, MekoAuthError,  # noqa: E402
                                    MekoConfig, MekoConfigError,
                                    MekoMCPClient, MekoQuotaError,
                                    _hit_score, load_env_file, make_client)
from ingatkelas.memory import MockMeko  # noqa: E402
from ingatkelas.pipeline import public_result, run_demo  # noqa: E402

FAKE_KEY = "mko_tkn_TESTONLY_not_a_real_key"


class FakeMCPTransport:
    """Minimal streamable-HTTP MCP server double (JSON or SSE replies)."""

    def __init__(self, sse: bool = False, status: int = 200):
        self.sse = sse
        self.status = status
        self.requests = []          # (headers, payload)
        self._n = 0

    def __call__(self, url, headers, payload, timeout):
        self.requests.append((dict(headers), payload))
        if self.status != 200:
            return self.status, {}, "denied"
        method = payload.get("method")
        if method == "notifications/initialized":
            return 202, {}, ""
        self._n += 1
        if method == "initialize":
            result = {"protocolVersion": "2025-03-26",
                      "serverInfo": {"name": "fake-meko"}}
        elif method == "tools/list":
            result = {"tools": [{"name": n, "inputSchema": {"type": "object"}}
                                for n in sorted(EXPECTED_TOOLS)]}
        elif method == "tools/call":
            name = payload["params"]["name"]
            args = payload["params"]["arguments"]
            if name == "datapack_list":
                payload_out = {"datapacks": [{"name": "ingatkelas",
                                              "id": "dp-123"}]}
            elif name in ("memory_search", "context_search"):
                payload_out = {"memories": [{
                    "id": "mem-remote-1", "text": "S-07 miskonsepsi M01",
                    "score": 0.9,
                    "metadata": {"owner": "S-07", "kind": "misconception",
                                 "scope": "private", "tags": ["M01"]}}],
                    "knowledge": [], "conversations": []}
            elif name == "knowledgebase_search":
                payload_out = {"results": [{"id": "kb-1", "title": "Heredity",
                                            "text": "dominan", "score": 0.5}]}
            else:
                payload_out = {"id": f"{name}-{self._n}",
                               "conversation_id": f"conv-{self._n}",
                               "message_id": f"msg-{self._n}",
                               "memory_id": f"mem-{self._n}",
                               "document_id": f"kb-{self._n}",
                               "version": args.get("_version")}
            result = {"content": [{"type": "text",
                                   "text": json.dumps(payload_out)}]}
        else:
            result = {}
        body = json.dumps({"jsonrpc": "2.0", "id": payload.get("id"),
                           "result": result})
        if self.sse:
            body = f"event: message\ndata: {body}\n\n"
        return 200, {"Mcp-Session-Id": "sess-1"}, body

    def tool_calls(self):
        return [p["params"]["name"] for _, p in self.requests
                if p.get("method") == "tools/call"]


def live_config(**over):
    env = {"MEKO_MODE": "live", "MEKO_API_KEY": FAKE_KEY,
           "MEKO_DATAPACK_ID": "dp-123"}
    env.update(over)
    return MekoConfig.from_env(env=env)


class TestConfig(unittest.TestCase):
    def test_mock_is_default_without_env(self):
        cfg = MekoConfig.from_env(env={})
        self.assertEqual(cfg.mode, "mock")
        client = make_client(cfg)
        self.assertIsInstance(client, MockMeko)
        self.assertEqual(client.datapack_id, "ingatkelas-mock")

    def test_live_without_key_fails_closed(self):
        with self.assertRaises(MekoConfigError):
            MekoConfig.from_env(env={"MEKO_MODE": "live"})

    def test_bad_mode_rejected(self):
        with self.assertRaises(MekoConfigError):
            MekoConfig.from_env(env={"MEKO_MODE": "sometimes"})

    def test_key_never_in_repr_or_summary(self):
        cfg = live_config()
        self.assertNotIn(FAKE_KEY, repr(cfg))
        self.assertNotIn(FAKE_KEY, json.dumps(cfg.public_summary()))
        self.assertTrue(cfg.public_summary()["api_key_set"])

    def test_env_file_parsing_no_expansion(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / ".env"
            p.write_text('# comment\nMEKO_MODE=live\n'
                         'export MEKO_API_KEY="abc"\nBADLINE\n'
                         'MEKO_DATAPACK_NAME=ingatkelas\n')
            env = load_env_file(p)
        self.assertEqual(env["MEKO_MODE"], "live")
        self.assertEqual(env["MEKO_API_KEY"], "abc")
        self.assertNotIn("BADLINE", env)


class TestLiveClientFakeTransport(unittest.TestCase):
    def test_handshake_headers_and_datapack_routing(self):
        fake = FakeMCPTransport()
        client = MekoMCPClient(live_config(), transport=fake)
        cid = client.conversation_create("Kuis")
        client.conversation_add_message(cid, "S-07", "jawaban")
        methods = [p["method"] for _, p in fake.requests]
        self.assertEqual(methods[:2],
                         ["initialize", "notifications/initialized"])
        headers = fake.requests[0][0]
        self.assertEqual(headers["Authorization"], f"Bearer {FAKE_KEY}")
        self.assertEqual(headers["User-Agent"], "meko-mcp-installer/1.0")
        # session id from initialize is echoed afterwards
        self.assertEqual(fake.requests[2][0].get("Mcp-Session-Id"), "sess-1")
        # every tool call is routed to the datapack
        for _, p in fake.requests:
            if p.get("method") == "tools/call":
                self.assertEqual(p["params"]["arguments"]["datapack_id"],
                                 "dp-123")

    def test_sse_responses_parsed(self):
        client = MekoMCPClient(live_config(),
                               transport=FakeMCPTransport(sse=True))
        hits = client.memory_search("miskonsepsi", owner="S-07")
        self.assertEqual(hits[0]["memory"].id, "mem-remote-1")
        self.assertEqual(hits[0]["memory"].tags, ["M01"])

    def test_auth_error_does_not_leak_key(self):
        client = MekoMCPClient(live_config(),
                               transport=FakeMCPTransport(status=401))
        with self.assertRaises(MekoAuthError) as ctx:
            client.datapack_list()
        self.assertNotIn(FAKE_KEY, str(ctx.exception))

    def test_quota_guard_blocks_before_sending(self):
        fake = FakeMCPTransport()
        client = MekoMCPClient(live_config(MEKO_MAX_LIVE_CALLS="3"),
                               transport=fake)
        client.memory_add("S-01", "misconception", "x")
        client.memory_add("S-02", "misconception", "y")
        with self.assertRaises(MekoQuotaError):
            client.memory_add("S-03", "misconception", "z")
        self.assertEqual(fake.tool_calls(),
                         ["conversation_create", "memory_add", "memory_add"])

    def test_promote_uses_anonymised_collective_not_private(self):
        # Live memory_promote evicts promoted memories from the private
        # store, so the adapter must promote a fresh collective memory,
        # never the private student memories themselves.
        fake = FakeMCPTransport()
        client = MekoMCPClient(live_config(), transport=fake)
        private = client.memory_add("S-07", "misconception", "rahasia S-07")
        collective = client.memory_promote(
            [private.id], "Pola kelas M01 (agregat anonim)", tags=["M01"])
        promote_args = [p["params"]["arguments"] for _, p in fake.requests
                        if p.get("method") == "tools/call"
                        and p["params"]["name"] == "memory_promote"][0]
        self.assertEqual(promote_args["memory_ids"], [collective.id])
        self.assertNotIn(private.id, promote_args["memory_ids"])
        self.assertEqual(collective.promoted_from, [private.id])
        self.assertIn("conversation_id", promote_args)

    def test_knowledge_upload_uses_presigned_shape(self):
        fake = FakeMCPTransport()
        client = MekoMCPClient(live_config(), transport=fake)
        client.knowledgebase_add("Heredity Dasar", "alel dominan ...")
        args = [p["params"]["arguments"] for _, p in fake.requests
                if p.get("method") == "tools/call"
                and p["params"]["name"] == "knowledgebase_upload_document"][0]
        self.assertEqual(args["filename"], "heredity-dasar.md")
        self.assertEqual(args["size"], len("alel dominan ...".encode()))
        self.assertEqual(len(args["content_hash"]), 64)
        self.assertIn("content_head_base64", args)
        self.assertIn("conversation_id", args)

    def test_full_pipeline_over_fake_live_transport(self):
        """The four agents run unchanged against the live adapter."""
        fake = FakeMCPTransport()
        client = MekoMCPClient(live_config(MEKO_MAX_LIVE_CALLS="200"),
                               transport=fake)
        result = public_result(run_demo("S-07", client=client))
        self.assertEqual(result["mode"], "live")
        self.assertTrue(result["label"].startswith("LIVE MODE"))
        self.assertEqual(result["dashboard"]["students_diagnosed"], 10)
        self.assertEqual(
            {p["misconception_id"]
             for p in result["adaptive_questions"]["promoted"]},
            {"M01", "M02", "M03", "M04", "M05"})
        self.assertTrue(result["auditor"]["all_complete"])
        self.assertNotIn(FAKE_KEY, json.dumps(result))
        # quota accounting: every tool call counted exactly once
        self.assertEqual(sum(client.call_counts.values()),
                         len(fake.tool_calls()))


class TestHitScore(unittest.TestCase):
    """Live KB hits did not carry `score` on 23 Des (all landed 0.0)."""

    def test_similarity_style_fields(self):
        self.assertEqual(_hit_score({"score": 0.5}), 0.5)
        self.assertEqual(_hit_score({"similarity": 0.72}), 0.72)
        self.assertEqual(_hit_score({"relevance": 0.3}), 0.3)

    def test_distance_converted(self):
        self.assertAlmostEqual(_hit_score({"distance": 0.25}), 0.75)
        self.assertEqual(_hit_score({"cosine_distance": 1.4}), 0.0)

    def test_nested_metadata_and_unknown(self):
        self.assertEqual(
            _hit_score({"metadata": json.dumps({"similarity": 0.6})}), 0.6)
        self.assertEqual(_hit_score({"text": "no score here"}), 0.0)


class TestAgentMapping(unittest.TestCase):
    def test_invariants_hold(self):
        self.assertEqual(validate_mapping(), [])

    def test_all_agents_share_ingatkelas(self):
        self.assertEqual({s["datapack"] for s in AGENT_DATAPACK_MAP.values()},
                         {"ingatkelas"})
        summary = agent_mapping_summary("mock")
        self.assertEqual(summary["datapack"], "ingatkelas-mock")
        self.assertEqual(set(summary["agents"]),
                         {"diagnosis", "tutor_socratic",
                          "question_maker", "auditor"})


if __name__ == "__main__":
    unittest.main()
