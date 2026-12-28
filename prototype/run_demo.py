#!/usr/bin/env python3
"""Run the full pipeline, print the demo story, write JSON output.

    python3 run_demo.py [--student S-07]              # mock (default, $0)
    python3 run_demo.py --mode live                   # needs .env key;
                                                      # see MEKO_ACTIVATION.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ingatkelas.meko_client import MekoConfig, MekoError
from ingatkelas.pipeline import public_result, run_demo


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--student", default="S-07")
    ap.add_argument("--mode", choices=["mock", "live"], default="mock",
                    help="mock = offline default; live = Meko Cloud via "
                         ".env (fail-closed without a key)")
    args = ap.parse_args()
    if args.mode == "live":
        config = MekoConfig.from_env()  # reads local .env if present
        if config.mode != "live":
            raise SystemExit(
                "--mode live but MEKO_MODE is not 'live' in env/.env. "
                "Follow MEKO_ACTIVATION.md; nothing was sent anywhere.")
        try:
            result = run_demo(args.student, config=config)
        except MekoError as exc:
            raise SystemExit(f"live run failed: {exc}") from exc
    else:
        # Explicit empty-env config: mock even if a stray .env exists,
        # so the default demo can never spend quota by accident.
        result = run_demo(args.student,
                          config=MekoConfig.from_env(env={}))
    r = public_result(result)

    print(r["label"])
    print(f"\n[1] Diagnosa: {r['dashboard']['students_diagnosed']}/"
          f"{r['dashboard']['students_total']} siswa terdiagnosis; "
          f"bersih: {', '.join(r['dashboard']['students_clean'])}")
    for row in r["dashboard"]["misconception_frequency"]:
        print(f"    {row['misconception_id']} ({row['topic']}) "
              f"x{row['student_count']}: {row['label']}")
    print(f"\n[2] Tutor sesi baru untuk {args.student} "
          f"(rediagnosed={r['tutor_new_session']['rediagnosed']}):")
    print(f"    {r['tutor_new_session']['opener']}")
    print(f"\n[3] Promote ke Collective Memory: "
          f"{[p['misconception_id'] for p in r['adaptive_questions']['promoted']]}"
          f" -> artifact remedial_set "
          f"v{r['adaptive_questions']['artifact_versions']} "
          f"({len(r['adaptive_questions']['questions'])} soal)")
    print(f"\n[4] Auditor — kenapa {args.student} dapat remedial ini?")
    for line in r["auditor"]["explanation"].splitlines():
        print(f"    {line}")
    tm = r["token_metrics"]
    print(f"\nToken (estimate, {r['mode']} data): baseline "
          f"{tm['baseline_prompt_stuffing_tokens']} vs context_search "
          f"{tm['meko_context_search_tokens']} "
          f"(hemat ~{tm['estimated_saving_percent']}%)")
    print(f"Decision traces: {len(r['decision_traces'])} langkah tercatat.")

    out = Path(__file__).parent / "output" / "demo_result.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nJSON: {out}")


if __name__ == "__main__":
    main()
