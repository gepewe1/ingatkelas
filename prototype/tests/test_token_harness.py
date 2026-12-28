"""Token harness tests (mock, offline)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingatkelas.token_harness import (record_provider_usage,  # noqa: E402
                                      render_markdown, run_harness,
                                      write_report)


class TestTokenHarness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = run_harness(["S-07", "S-08"], repeats=2)

    def test_both_paths_measured_per_student_per_repeat(self):
        self.assertEqual(len(self.report["measurements"]), 2 * 2 * 2)
        paths = {m["path"] for m in self.report["measurements"]}
        self.assertEqual(paths, {"baseline_prompt_stuffing",
                                 "meko_context_search"})

    def test_estimates_labelled_and_saving_positive(self):
        self.assertIn("estimate", self.report["method"])
        s = self.report["summary"]
        self.assertGreater(s["baseline_prompt_stuffing"]["mean_tokens"],
                           s["meko_context_search"]["mean_tokens"])
        self.assertGreater(s["mean_saving_percent"], 0)

    def test_precision_reported_for_diagnosed_student(self):
        hero = [m for m in self.report["measurements"]
                if m["student"] == "S-07"
                and m["path"] == "meko_context_search"]
        self.assertTrue(all(m["precision_at_k"] == 1.0 for m in hero))
        self.assertTrue(all(m["retrieved_ids"] for m in hero))

    def test_provider_usage_kept_separate_and_labelled(self):
        rows = []
        record_provider_usage(rows, student="S-07",
                              path="meko_context_search",
                              usage={"prompt_tokens": 300,
                                     "completion_tokens": 50,
                                     "total_tokens": 350})
        self.assertIn("provider-reported", rows[0]["method"])
        self.assertEqual(self.report["provider_usage_rows"], [])

    def test_report_files_written_and_honest(self):
        with tempfile.TemporaryDirectory() as td:
            json_path, md_path = write_report(self.report, td)
            data = json.loads(json_path.read_text())
            md = md_path.read_text()
        self.assertEqual(data["mode"], "mock")
        self.assertIn("estimate", md.lower())
        self.assertIn("re-measured", render_markdown(self.report))


if __name__ == "__main__":
    unittest.main()
