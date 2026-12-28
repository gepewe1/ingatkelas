#!/usr/bin/env python3
"""Token measurement harness CLI (mock mode, $0, no network).

    python3 measure_tokens.py [--students S-01,S-07,S-12] [--repeats 3]
                              [--tokenizer chars4|tiktoken]

Writes output/token_report.json + .md. Numbers are labelled estimates
unless a real tokenizer is already installed and selected. This CLI
never goes live: live token numbers come from the recorded demo run
(provider usage), recorded separately — see MEKO_ACTIVATION.md.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ingatkelas.token_harness import (chars4_counter, run_harness,
                                      tiktoken_counter, write_report)

ALL_STUDENTS = [f"S-{i:02d}" for i in range(1, 13)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--students", default=",".join(ALL_STUDENTS),
                    help="comma-separated pseudonyms (default: all 12)")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--tokenizer", choices=["chars4", "tiktoken"],
                    default="chars4")
    args = ap.parse_args()
    if args.repeats < 1:
        ap.error("--repeats must be >= 1")

    counter, method = chars4_counter, None
    if args.tokenizer == "tiktoken":
        counter = tiktoken_counter()
        if counter is None:
            print("tiktoken is not installed; refusing to install anything "
                  "($0/stdlib rule). Re-run with --tokenizer chars4.",
                  file=sys.stderr)
            return 2
        method = "tiktoken BPE count (gpt-4o-mini encoding), mock data"

    students = [s.strip() for s in args.students.split(",") if s.strip()]
    report = run_harness(students, repeats=args.repeats,
                         counter=counter, method=method)
    json_path, md_path = write_report(
        report, Path(__file__).parent / "output")
    s = report["summary"]
    print(report["label"])
    print(f"Method: {report['method']}")
    for path in ("baseline_prompt_stuffing", "meko_context_search"):
        r = s[path]
        print(f"  {path}: mean {r['mean_tokens']} tokens "
              f"(n={r['n']}, median {r['median_tokens']})")
    print(f"  mean saving {s.get('mean_saving_percent')}% · "
          f"precision@k {s.get('mean_precision_at_k')}")
    print(f"Wrote {json_path} and {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
