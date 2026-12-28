# IngatKelas — the class that never forgets a misconception

ContextCon entry (Meko shared memory), Theme 07 Best Auditability —
"Show Your Work", also entered for Best Use of Shared Memory.

Four agents — **Diagnosis**, **Socratic Tutor**, **Adaptive Question
Maker** and **Teacher Auditor** — share one Meko datapack per class.
A misconception found in one session is remembered in every later
session, promoted anonymously when the whole class shares it, turned
into targeted remedial questions, and every remedial decision can be
audited back to the student's original answer in under two minutes.

- **Demo (mock, clearly labelled):** https://gepewe1.github.io/ingatkelas/
  — renders the offline mock run; identical pipeline, synthetic
  pseudonymous students (S-01…S-12), no real PII.
- **Live evidence:** the datapack `ingatkelas` was seeded once on
  Meko Cloud (free tier) on 23 Dec 2026 — 47 tool calls, 10/12
  students diagnosed, 5 patterns promoted to Collective Memory, tutor
  retrieval relevance 0.686 / 0.672 with zero re-diagnosis, complete
  audit chain, 21 decision traces. Recorded result:
  `prototype/output/live_demo_result.json`. Do not re-seed: free-tier
  quota is lifetime.

## Reproduce at $0 (no login, no API key)

Python 3.10+ stdlib only, no dependencies.

```bash
cd prototype
python3 run_demo.py                          # full four-agent story
python3 -m ingatkelas.server --port 8765     # teacher dashboard
#   http://127.0.0.1:8765/                   dashboard HTML
#   http://127.0.0.1:8765/api/demo           pipeline result JSON
python3 -m unittest discover -s tests -v     # 35 tests
python3 measure_tokens.py --repeats 3        # token harness
```

Mock mode is the default and runs fully offline. Live mode is
fail-closed without a key and quota-guarded
(`MEKO_MAX_LIVE_CALLS`); see `prototype/MEKO_ACTIVATION.md` and
`prototype/.env.example` (template only — never commit a real key).

## How Meko is used

- **Conversations:** quiz + tutor turns, trace-nested
  (`conversation_id` on every tool call).
- **Memory:** private per-student misconceptions → anonymised
  collective patterns via `memory_promote`. Live promote moves a
  memory out of the private store, so IngatKelas promotes a fresh
  anonymised class pattern instead — collective learning never
  exposes or destroys the per-student record.
- **Knowledge base:** two self-written Grade-12 biology documents
  (`prototype/knowledge/`), hybrid `knowledgebase_search` grounding
  the remedial questions.
- **`context_search`:** one parallel retrieval (memory + knowledge +
  conversations) powers the tutor's cold open in a brand-new session.
- **Artifacts:** versioned `remedial_set` v1 → v2.
- **Decision traces:** 21 recorded steps; the auditor's chain is IDs,
  not generated text.
- **Sharing:** four agents, one datapack, no side channels; only the
  question maker promotes, the auditor is read-only.

## Token efficiency (labelled honestly)

Baseline prompt-stuffing of the class history vs one
`context_search`: an estimated 1,620 vs 242 tokens (~85% saving) on
the live data — a chars/4 estimate with the method labelled in
`prototype/ingatkelas/metrics.py`, not a provider-reported figure.

## Honest limitations

- Agents are deterministic/rule-based by design ($0, reproducible);
  an LLM is optional bring-your-own-key, never claimed as free.
- Token figures are labelled chars/4 estimates, not provider usage.
- The misconception-frequency table is a local mirror until the
  datapack SQL/Postgres endpoint is verified live.
- The public demo is mock mode (labelled); the live datapack run is
  shown from its recorded result to protect lifetime free quota.

## Layout

```
index.html        public mock demo (GitHub Pages)
prototype/        code, tests, knowledge docs, recorded results
  ingatkelas/     agents, pipeline, Meko client, dashboard server
  output/         demo_result.json (mock), live_demo_result.json (live)
  tests/          35 unit tests
```

License: MIT (see `LICENSE`).
