"""Stdlib-only dashboard server (no dependencies, $0).

    python3 -m ingatkelas.server [--port 8765]
    GET /          -> HTML dashboard (runs the mock pipeline fresh)
    GET /api/demo  -> same result as JSON
    GET /api/health-> {"status": "ok", "mode": "mock"}
"""
from __future__ import annotations

import argparse
import html
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from .pipeline import public_result, run_demo


def render_dashboard(r: dict) -> str:
    e = html.escape
    freq = "".join(
        f"<tr><td>{e(x['misconception_id'])}</td><td>{e(x['topic'])}</td>"
        f"<td>{e(x['label'])}</td><td>{x['student_count']}</td></tr>"
        for x in r["dashboard"]["misconception_frequency"])
    collective = "".join(f"<li>{e(c['text'])}</li>"
                         for c in r["dashboard"]["collective_patterns"])
    questions = "".join(
        f"<li><b>{e(q['misconception_id'])}</b> {e(q['stem'])} "
        f"<i>(kunci {e(q['key'])}; {e(q['rationale'])})</i></li>"
        for q in r["adaptive_questions"]["questions"])
    traces = "".join(
        f"<tr><td>{e(t['id'])}</td><td>{e(t['agent'])}</td>"
        f"<td>{e(t['action'])}</td><td>{e(t['detail'])}</td></tr>"
        for t in r["decision_traces"])
    tm = r["token_metrics"]
    return f"""<!DOCTYPE html>
<html lang="id"><head><meta charset="utf-8">
<title>IngatKelas — dashboard guru (mock)</title>
<style>body{{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;
padding:0 1rem;line-height:1.5}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #ccc;padding:.35rem .5rem;text-align:left}}
.banner{{background:#fff3cd;border:1px solid #e0c36a;padding:.6rem 1rem}}
.bar{{background:#e9ecef;height:1.2rem}}.bar>div{{background:#2b7bbb;height:100%}}
</style></head><body>
<h1>IngatKelas — kelas yang tidak pernah lupa miskonsepsi siswanya</h1>
<p class="banner"><b>{e(r['label'])}</b><br>
Datapack: <code>{e(r['datapack_id'])}</code> · siswa sintetis:
{r['dashboard']['students_total']} · terdiagnosis:
{r['dashboard']['students_diagnosed']} · bersih:
{e(', '.join(r['dashboard']['students_clean']))}</p>

<h2>1 · Agen Diagnosa — frekuensi miskonsepsi (tabel mock-Postgres)</h2>
<table><tr><th>ID</th><th>Topik</th><th>Miskonsepsi</th><th>Siswa</th></tr>
{freq}</table>

<h2>2 · Agen Tutor Socratic — sesi baru, tanpa diagnosis ulang</h2>
<p>{e(r['tutor_new_session']['opener'])}</p>
<p><small>Retrieved dari shared memory:
{e(json.dumps(r['tutor_new_session']['retrieved']))} ·
rediagnosed: {r['tutor_new_session']['rediagnosed']}</small></p>

<h2>3 · Agen Pembuat Soal Adaptif — Collective Memory + artifact
remedial_set v{e(str(r['adaptive_questions']['artifact_versions']))}</h2>
<ul>{collective}</ul><ol>{questions}</ol>

<h2>4 · Agen Auditor Guru — kenapa {e(r['hero_student'])} dapat remedial ini?</h2>
<pre>{e(r['auditor']['explanation'])}</pre>

<h2>Metrik token (mock, estimasi)</h2>
<p>Baseline prompt-stuffing: <b>{tm['baseline_prompt_stuffing_tokens']}</b>
token · context_search: <b>{tm['meko_context_search_tokens']}</b> token ·
estimasi hemat <b>{tm['estimated_saving_percent']}%</b><br>
<small>{e(tm['method'])}</small></p>
<div class="bar"><div style="width:{tm['estimated_saving_percent']}%"></div></div>

<h2>Decision traces</h2>
<table><tr><th>ID</th><th>Agen</th><th>Aksi</th><th>Detail</th></tr>{traces}</table>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 (stdlib API)
        if self.path == "/api/health":
            self._send(200, b'{"status":"ok","mode":"mock"}', "application/json")
        elif self.path == "/api/demo":
            body = json.dumps(public_result(run_demo()),
                              ensure_ascii=False, indent=2).encode()
            self._send(200, body, "application/json; charset=utf-8")
        elif self.path == "/":
            self._send(200, render_dashboard(public_result(run_demo())).encode(),
                       "text/html; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")

    def log_message(self, *args) -> None:  # keep demo output clean
        pass


def main() -> None:
    ap = argparse.ArgumentParser(description="IngatKelas mock dashboard")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    print(f"IngatKelas mock dashboard: http://127.0.0.1:{args.port}/ "
          f"(Ctrl-C to stop)")
    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
