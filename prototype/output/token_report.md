# IngatKelas — token report

> TOKEN HARNESS — mock mode, synthetic data; numbers are estimates unless method says provider-reported
> Method: estimate: ceil(chars/4), mock data, fixed 480-char instruction block on both paths

| Path | n | mean | median | min | max |
|---|---:|---:|---:|---:|---:|
| baseline_prompt_stuffing | 36 | 1212.0 | 1212.0 | 1212 | 1212 |
| meko_context_search | 36 | 175.0 | 179.5 | 120 | 242 |

**Mean saving: 85.6%** (precision@k mean: 1.0)

Per-student detail: `token_report.json`. Live numbers must be re-measured on the real datapack and reported as measured, whatever they show.
