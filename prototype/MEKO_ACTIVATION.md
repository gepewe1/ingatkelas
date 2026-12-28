# Aktivasi Meko live IngatKelas — instruksi saat API key dibuat Yuga

Status prep (21 Des 2026): adapter, mapping 4 agen, token harness, dan
preflight **selesai dan ter-test lokal tanpa API key** (30 test, mock
default). Yang tersisa hanya langkah yang memang milik Yuga: membuat
API key. Muse tidak membuat akun/key, tidak submit apa pun.

Datapack `ingatkelas` sudah dibuat 20 Des (FREE, masih kosong).
Register HackerEarth selesai. Deadline submit internal 16 Jan 2027
(jam tutup resmi 18 Jan masih diskrepansi 14:59 vs 01:00 WIB — belum
terverifikasi, internal 16 Jan aman untuk keduanya).

## Prinsip keamanan (tidak bisa ditawar)

- API key **tidak pernah** ditempel di chat, repo, frontend, atau file
  selain `.env` lokal (gitignored). Key ditampilkan portal sekali.
- Mode default selalu **mock** (offline, $0). Live hanya bila
  `MEKO_MODE=live` + key ada; tanpa key program **menolak jalan**
  (fail-closed), tidak diam-diam pura-pura live.
- Kuota free bersifat lifetime (rencana konservatif pricing page:
  500 conversation turns, 500 searches/tipe, 5.000 memory adds).
  Satu run pipeline live penuh = **±41 tool call** (13 turn percakapan,
  6 search, 11 memory_add, 5 promote, 2 upload knowledge, 2 artifact —
  dihitung dari fake-transport test). Budget guard default 60 call/
  proses; jangan naikkan tanpa cek sisa kuota di portal.

## Langkah Yuga (±5 menit, sekali)

1. Buka portal Meko, login Google yuga.wijaya94 (akun yang membuat
   datapack `ingatkelas`).
2. **Settings > API Keys > Generate API key**, nama mis.
   `ingatkelas-demo`. Salin key (`mko_tkn_...`) — hanya tampil sekali.
3. Simpan key langsung ke `.env` lokal, jangan lewat chat:
   ```bash
   cd prototype
   cp .env.example .env
   # edit .env: MEKO_MODE=live dan MEKO_API_KEY=<key dari portal>
   ```
   Bila Muse yang menjalankan mesinnya, serahkan key hanya lewat
   jalur aman yang disepakati saat itu (bukan chat/repo).
4. (Opsional) Isi `MEKO_DATAPACK_ID` dengan UUID datapack dari portal.
   Bila kosong, adapter memilih datapack dengan nama `ingatkelas`;
   preflight di bawah memverifikasi nama itu terlihat.

## Langkah verifikasi (Muse, setelah key ada di .env)

```bash
cd prototype
python3 check_meko.py            # mock check dulu: wiring lokal OK
python3 check_meko.py --live     # initialize + tools/list + datapack_list
```

`--live` hanya menghabiskan **1 tool call** (`datapack_list`) dan
menulis snapshot skema tool asli ke `output/meko_tools_schema.json`
(tanpa secret). Syarat lanjut seed:

- [ ] Semua tool yang diharapkan ada (daftar di `EXPECTED_TOOLS`,
      `ingatkelas/meko_client.py`). Bila ada yang hilang/berbeda nama
      — terutama tool upload knowledge, yang bentuk argumennya paling
      belum terverifikasi — perbaiki mapping di `meko_client.py`
      (satu tempat: method `knowledgebase_add` + builder `_dp`)
      berdasarkan snapshot, jalankan test, baru seed.
- [ ] `datapack 'ingatkelas' FOUND` pada output preflight.
- [ ] Sisa kuota free di portal cukup untuk ±41 call.

## Seed + demo live (satu proses, sekali jalan)

```bash
python3 run_demo.py --mode live --student S-07
```

Satu run ini sekaligus seed (2 dokumen knowledge + 12 jawaban
sintetis + memory diagnosis) dan menjalankan 4 agen sampai audit,
lalu menulis `output/demo_result.json` berlabel LIVE. **Jangan
jalankan berulang untuk iterasi** — iterasi UI/logika tetap di mock;
run live berikutnya hanya untuk rekaman video final, dan memory_add
yang sama akan tersimpan dua kali (tidak ada dedup), jadi catat
berapa kali live run sudah dilakukan di `../STATUS.md`.

Setelah run live pertama:

1. Bandingkan hasil live vs mock (diagnosis, promote, rantai audit).
2. Ukur token apa adanya: angka mock (baseline 1.612 vs 242 di
   pipeline; harness 12 siswa mean 1.212 vs 175, hemat ~85,6%,
   precision@k 1,0 — semua **estimasi chars/4**) diganti/didampingi
   pengukuran live; bila ada panggilan LLM, catat `usage` provider
   via `record_provider_usage` (label `provider-reported`, tidak
   dicampur dengan estimasi).
3. Dashboard publik (GitHub Pages) tetap mock berlabel jelas; demo
   live jalan lokal untuk video <5 menit.
4. Push repo `gepewe1/ingatkelas`, README final, submit HackerEarth
   ≤16 Jan 2027 — hanya atas instruksi Yuga.

## Troubleshooting

| Gejala | Arti / tindakan |
|---|---|
| `MEKO_MODE=live but MEKO_API_KEY is not set` | `.env` belum terisi / mode belum live. Belum ada yang terkirim ke mana pun. |
| HTTP 401/403 (`MekoAuthError`) | Key salah/revoked/tidak punya akses datapack. Buat key baru di portal, ganti di `.env`. Jangan tempel key lama/baru di chat untuk "dicek". |
| Tool hilang di preflight | Nama tool berubah dari docs. Perbaiki mapping dari snapshot skema; jangan seed dulu. |
| `datapack 'ingatkelas' NOT FOUND` | Login akun Google yang salah, atau nama datapack beda. Cek portal; sesuaikan `MEKO_DATAPACK_NAME`/`MEKO_DATAPACK_ID`. |
| `Live call budget exhausted` | Guard 60 call tercapai. Cek sisa kuota portal dulu; naikkan `MEKO_MAX_LIVE_CALLS` hanya dengan sadar. |
| Hasil live beda dari mock | Wajar untuk skor relevansi (hybrid search asli vs keyword mock). Catat apa adanya; jangan poles angka. |

## Yang sengaja belum dikerjakan

- Tabel frekuensi masih mirror lokal di mode live (endpoint SQL
  Postgres-in-datapack belum terverifikasi bentuknya); tidak pernah
  diklaim sebagai hasil SQL live. Verifikasi saat preflight/portal.
- `list_memories` live hanya mengenumerasi memory yang dibuat proses
  ini (session mirror); memory lama di datapack terlihat lewat
  search. Demo seed+run satu proses tidak terpengaruh.
- Tidak ada installer MCP, akun baru, key baru, push, atau submit
  dalam prep ini.
