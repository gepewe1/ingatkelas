# IngatKelas — prototipe mock-first (ContextCon)

**IngatKelas: kelas yang tidak pernah lupa miskonsepsi siswanya.**
Empat agen berbagi satu datapack kelas (Biologi XII, data sintetis
pseudonim S-01..S-12, tanpa PII asli):

1. **Agen Diagnosa** — menganalisis jawaban kuis, menyimpan miskonsepsi
   sebagai memory privat per siswa + tabel frekuensi (mock-Postgres).
2. **Agen Tutor Socratic** — sesi/objek baru; hanya tahu miskonsepsi
   siswa dari `context_search` ke shared memory, tanpa diagnosis ulang.
3. **Agen Pembuat Soal Adaptif** — pola yang muncul pada ≥2 siswa
   di-promote jadi Collective Memory anonim, lalu soal remedial dibuat
   dari pola kolektif + knowledge base, disimpan sebagai artifact
   berversi (`remedial_set` v1 → v2).
4. **Agen Auditor Guru** — menjawab "kenapa S-07 dapat remedial ini?"
   dari decision trace: jawaban kuis → memory privat → pola kolektif →
   soal artifact v2.

Target: Best Use of Shared Memory (tema 07 Show Your Work). Konsep dan
rubrik lengkap: `../PLAN.md`. Status/deadline: `../STATUS.md`
(deadline pakai yang paling awal: 18 Jan 2027 00:30 WIB; submit
internal 16 Jan 2027). **Live seed selesai sekali 23 Des 2026** —
hasilnya `output/live_demo_result.json`; jangan seed ulang (kuota
free lifetime). Bahan submit: `../SUBMISSION.md`, `../VIDEO-SCRIPT.md`,
`../IngatKelas-ContextCon.pptx`.

## Mode mock (yang jalan sekarang, $0)

Tanpa akun, tanpa login, tanpa API key, tanpa network, tanpa dependensi
(Python 3.10+ stdlib saja). Memory layer lokal (`ingatkelas/memory.py`)
meniru bentuk API datapack Meko; agen deterministik/rule-based.

```bash
cd prototype
python3 run_demo.py                 # cerita demo + output/demo_result.json
python3 run_demo.py --student S-03  # ganti siswa hero
python3 check_meko.py               # preflight mock (tanpa key/network)
python3 measure_tokens.py --repeats 3   # token harness -> output/token_report.*
python3 -m unittest discover -s tests -v   # 35 test
python3 -m ingatkelas.server --port 8765   # dashboard guru
#   http://127.0.0.1:8765/          dashboard HTML
#   http://127.0.0.1:8765/api/demo  hasil pipeline JSON
#   http://127.0.0.1:8765/api/health
```

Hasil mock saat ini (21 Des 2026): 10/12 siswa terdiagnosis (S-08, S-10
bersih), 5 pola ter-promote ke Collective Memory (M01–M05; M06 muncul
1× tetap privat), 5 soal remedial artifact v1→v2, rantai audit S-07
lengkap (M01+M02), 21 decision traces. Metrik token **estimasi mock**
(chars/4, bukan pengukuran LLM): baseline prompt-stuffing 1.612 token
vs `context_search` 242 token (~85% hemat) — metode di
`ingatkelas/metrics.py`, angka asli wajib diukur ulang di run live.

## Integrasi Meko (live seed selesai 23 Des 2026, sekali saja)

Agen hanya bergantung pada interface `MekoClient`
(`ingatkelas/meko_client.py`): `MockMeko` lokal (default) dan
`MekoMCPClient` live (MCP streamable-HTTP JSON-RPC ke
`https://mcp.mekodata.ai/mcp`, header `Authorization: Bearer …` +
`User-Agent: meko-mcp-installer/1.0`, `datapack_id` di tiap tool call)
bisa ditukar tanpa mengubah logika agen — terbukti test pipeline penuh
di atas fake MCP transport. Mapping 4 agen -> satu datapack
`ingatkelas` (siapa baca/tulis apa, invarian privasi) ada sebagai data
di `ingatkelas/agent_mapping.py` dan ikut di setiap hasil demo.

- **Mock default, live fail-closed:** tanpa env = mock offline $0.
  `MEKO_MODE=live` tanpa `MEKO_API_KEY` = error, bukan fallback diam-
  diam. Key tidak pernah muncul di repr/log/error/output.
- **Quota guard:** live client menghitung tool call dan menolak lewat
  `MEKO_MAX_LIVE_CALLS` (default 60; satu pipeline live penuh ±41 call)
  sebelum call dikirim — kuota free lifetime tidak terbakar iterasi.
- **Env:** `cp .env.example .env` (template tanpa secret, `.env`
  gitignored). Instruksi aktivasi langkah-demi-langkah untuk Yuga:
  `MEKO_ACTIVATION.md`.
- **Preflight:** `python3 check_meko.py` (mock, tanpa network) /
  `python3 check_meko.py --live` (1 tool call: snapshot skema
  `tools/list` + verifikasi datapack `ingatkelas` terlihat). Skema
  terverifikasi live 22–23 Des (snapshot `output/meko_tools_schema.json`,
  49 tools); adapter sudah disesuaikan ke skema asli, termasuk parser
  skor hit (`_hit_score`: similarity/distance, 28 Des).
- **Token harness:** `python3 measure_tokens.py --repeats 3` ->
  `output/token_report.{json,md}`. Mock 12 siswa: baseline mean 1.212
  vs context_search mean 175 token (hemat ~85,6%, precision@k 1,0),
  **estimasi chars/4** berlabel jelas; angka live diukur ulang apa
  adanya (provider usage dicatat terpisah, tidak dicampur estimasi).
- Dashboard publik tetap mock berlabel; demo live lokal untuk video.
  Push repo + submit hanya atas instruksi Yuga.

| Interface (`MekoClient`) | Meko asli (MCP) |
|---|---|
| `conversation_create/add_message` | tool yang sama; ekstraksi memory otomatis |
| `memory_add` / `memory_search` | tool yang sama, `datapack_id` datapack `ingatkelas` |
| `memory_promote` | `memory_promote` private -> Collective Memory |
| `knowledgebase_add/search` | upload `knowledge/*.md` (≤5 MB/file) + `knowledgebase_search` |
| `context_search` | `context_search` (memory+knowledge+conversations) |
| `artifact_put/get` | tool yang sama, berversi |
| tabel frekuensi | mirror lokal sampai endpoint SQL Postgres terverifikasi |
| `traces` lokal | decision traces Meko + trace lokal agen |

LLM bersifat opsional bring-your-own-key; inti demo deterministik agar
$0 dan reproduksibel. Tidak ada klaim LLM gratis.

## Struktur

```
prototype/
  run_demo.py            CLI cerita demo (--mode mock|live)
  check_meko.py          preflight mock / --live (snapshot skema tool)
  measure_tokens.py      CLI token harness
  MEKO_ACTIVATION.md     instruksi aktivasi saat key dibuat Yuga
  .env.example           template env tanpa secret (.env gitignored)
  ingatkelas/
    meko_client.py       interface MekoClient + config/factory + adapter
                         MCP live (quota guard, redaksi key)
    agent_mapping.py     mapping 4 agen -> datapack ingatkelas + invarian
    token_harness.py     pengukuran token baseline vs context_search
    memory.py            MockMeko (datapack lokal: memory/conversation/
                         knowledge/artifact/trace/tabel frekuensi)
    data.py              bank miskonsepsi + 12 siswa sintetis + KB
    agents.py            4 agen (diagnosa, tutor, soal, auditor)
    metrics.py           estimasi token baseline vs context_search
    pipeline.py          run_demo() end-to-end
    server.py            dashboard stdlib (HTML + /api/demo)
  knowledge/*.md         materi Biologi XII buatan sendiri (seed KB nanti)
  tests/                 35 test (pipeline + adapter fake-transport
                         + token harness)
  output/                demo_result.json, token_report.{json,md}
```
