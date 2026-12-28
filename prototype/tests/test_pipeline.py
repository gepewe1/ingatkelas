"""Mock-mode tests: python3 -m unittest discover -s tests -v"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingatkelas.agents import SocraticTutorAgent, detect_misconceptions  # noqa: E402
from ingatkelas.memory import MockMeko  # noqa: E402
from ingatkelas.pipeline import public_result, run_demo  # noqa: E402
from ingatkelas.server import render_dashboard  # noqa: E402


class TestDetection(unittest.TestCase):
    def test_hero_answer_has_two_misconceptions(self):
        found = detect_misconceptions(
            "Alel dominan itu yang paling banyak ditemukan, jadi pada "
            "Aa x Aa semua dominan karena A adalah yang lebih umum.")
        self.assertEqual([m["id"] for m in found], ["M01", "M02"])

    def test_correct_answer_is_clean(self):
        self.assertEqual(detect_misconceptions(
            "Dominan artinya muncul pada heterozigot; Aa x Aa = 3:1."), [])


class TestMockMeko(unittest.TestCase):
    def test_promote_anonymises_student_ids(self):
        mem = MockMeko()
        a = mem.memory_add("S-01", "misconception", "S-01 miskonsepsi M01")
        b = mem.memory_add("S-07", "misconception", "S-07 miskonsepsi M01")
        c = mem.memory_promote([a.id, b.id], "Pola kelas M01 (agregat anonim)")
        self.assertEqual(c.scope, "collective")
        self.assertEqual(c.owner, "class")
        self.assertNotIn("S-01", c.text)
        self.assertNotIn("S-07", c.text)
        self.assertEqual(c.promoted_from, [a.id, b.id])

    def test_artifact_versioning(self):
        mem = MockMeko()
        self.assertEqual(mem.artifact_put("x", {"n": 1})["version"], 1)
        self.assertEqual(mem.artifact_put("x", {"n": 2})["version"], 2)
        self.assertEqual(mem.artifact_get("x")["content"]["n"], 2)
        self.assertEqual(mem.artifact_get("x", version=1)["content"]["n"], 1)

    def test_context_search_scoped_to_owner(self):
        mem = MockMeko()
        mem.memory_add("S-01", "misconception", "S-01 miskonsepsi heredity dominan")
        mem.memory_add("S-02", "misconception", "S-02 miskonsepsi heredity dominan")
        hits = mem.context_search("miskonsepsi heredity", owner="S-01")["memories"]
        self.assertEqual([h["memory"].owner for h in hits], ["S-01"])


class TestPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run_demo("S-07")

    def test_diagnosis_counts(self):
        d = self.r["dashboard"]
        self.assertEqual(d["students_total"], 12)
        self.assertEqual(d["students_clean"], ["S-08", "S-10"])
        self.assertEqual(d["students_diagnosed"], 10)

    def test_tutor_new_session_uses_shared_memory_no_rediagnosis(self):
        t = self.r["tutor_new_session"]
        self.assertFalse(t["rediagnosed"])
        self.assertTrue(t["retrieved"])
        self.assertIn("golongan darah O", t["opener"])  # M01 Socratic opener

    def test_tutor_for_unknown_student_does_not_invent_memory(self):
        mem = self.r["_memory"]
        fresh = SocraticTutorAgent(mem).open_session("S-99")
        self.assertEqual(fresh["retrieved"], [])

    def test_promotion_threshold_and_questions(self):
        promoted = {p["misconception_id"]
                    for p in self.r["adaptive_questions"]["promoted"]}
        # M06 appears once -> stays private; recurring patterns promote.
        self.assertEqual(promoted, {"M01", "M02", "M03", "M04", "M05"})
        self.assertEqual(self.r["adaptive_questions"]["artifact_versions"], [1, 2])
        self.assertEqual(len(self.r["adaptive_questions"]["questions"]), 5)

    def test_auditor_chain_complete_for_hero(self):
        a = self.r["auditor"]
        self.assertTrue(a["all_complete"])
        self.assertEqual(len(a["chain"]), 2)  # M01 + M02
        for c in a["chain"]:
            self.assertTrue(c["answer_message_refs"])
            self.assertTrue(c["collective_memory_id"])
            self.assertTrue(c["remedial_question"])

    def test_token_metrics_saving_positive_and_labelled_mock(self):
        tm = self.r["token_metrics"]
        self.assertGreater(tm["baseline_prompt_stuffing_tokens"],
                           tm["meko_context_search_tokens"])
        self.assertGreater(tm["estimated_saving_percent"], 0)
        self.assertIn("estimate", tm["method"])

    def test_deterministic_and_json_serialisable(self):
        again = public_result(run_demo("S-07"))
        self.assertEqual(json.dumps(again, sort_keys=True, ensure_ascii=False),
                         json.dumps(public_result(self.r), sort_keys=True,
                                    ensure_ascii=False))

    def test_dashboard_renders_all_four_agents(self):
        page = render_dashboard(public_result(self.r))
        for needle in ["MOCK MODE", "Agen Diagnosa", "Tutor Socratic",
                       "Pembuat Soal Adaptif", "Auditor Guru",
                       "Decision traces", "S-07"]:
            self.assertIn(needle, page)


if __name__ == "__main__":
    unittest.main()
