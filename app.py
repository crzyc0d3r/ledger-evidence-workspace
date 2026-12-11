"""Loopback preview for the ledger evidence workspace."""

from __future__ import annotations

import argparse
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from urllib.parse import parse_qs, urlencode, urlsplit

from finance import Ledger

STYLE = """
:root{color-scheme:light;--ink:#29223e;--purple:#5c3794;--paper:#fff;--canvas:#f2f0f8;--line:#dcd5eb;--muted:#645c74}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:var(--canvas);font:16px/1.55 'Segoe UI',sans-serif}
header{background:var(--purple);color:white;padding:20px max(24px,calc((100vw - 1140px)/2));display:flex;gap:24px;justify-content:space-between;align-items:center}
header a{color:white}header strong{font-size:20px}main{max-width:1140px;margin:38px auto;padding:0 24px}h1{font-size:40px;line-height:1.15;font-weight:650;letter-spacing:-1px;max-width:700px;margin:0 0 16px}
h2{font-size:23px;margin:0 0 12px}p{max-width:75ch}.muted{color:var(--muted)}.intro{margin-bottom:28px}.layout{display:grid;grid-template-columns:300px 1fr;gap:30px;align-items:start}
aside{padding:24px;background:#e7e0f2;border-left:5px solid var(--purple)}label{display:block;font-weight:600;margin-bottom:6px}input,select,button{font:inherit;width:100%;padding:10px 12px;border:1px solid #9c8daf;border-radius:4px;color:var(--ink);background:white}
input,select{margin-bottom:16px}button{background:var(--purple);color:white;border-color:var(--purple);font-weight:600;cursor:pointer}a{color:#58318c}a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #c77b0b;outline-offset:3px}
.paper{background:var(--paper);border:1px solid var(--line);padding:28px;min-width:0}.statement{width:100%;border-collapse:collapse;margin:18px 0}.statement td,.statement th{padding:12px 8px;border-bottom:1px solid var(--line);text-align:left}.statement td:last-child{text-align:right;font-variant-numeric:tabular-nums}.statement tr:last-child{font-weight:700;border-top:2px solid var(--purple)}
.answer{border-left:5px solid var(--purple);padding:10px 18px;background:#f4f0fa;margin:18px 0}.answer strong{font-size:28px;display:block}.table-wrap{overflow:auto}table.evidence{width:100%;border-collapse:collapse;font-size:14px}table.evidence td,table.evidence th{padding:11px 10px;text-align:left;border-bottom:1px solid var(--line);white-space:nowrap}table.evidence td.number{text-align:right;font-variant-numeric:tabular-nums}caption{text-align:left;font-weight:600;margin:12px 0}details{margin-top:24px}summary{cursor:pointer;font-weight:600}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f6f3fb;padding:18px;font:15px/1.7 'Segoe UI',sans-serif}.error{border-left:5px solid #a83b3b;background:#fff2f2;padding:16px}footer{margin:28px 0;color:var(--muted);font-size:14px}.tag{display:inline-block;border:1px solid #c4b5da;padding:3px 8px;font-size:13px}
@media(max-width:800px){.layout{grid-template-columns:1fr}h1{font-size:32px}header{align-items:flex-start;flex-direction:column;gap:4px}.paper{padding:18px}main{margin-top:24px}}
"""


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def shell(title: str, content: str) -> str:
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} | Ledger evidence</title><style>{STYLE}</style></head><body>
    <header><strong>Ledger evidence workspace</strong><a href="/">Northbank Studio's books</a></header><main>{content}<footer>Invented USD books for a read-only local demonstration. Figures are computed from ledger entries. Source pages are text fixtures.</footer></main></body></html>'''


def evidence_table(rows: list[dict], title: str) -> str:
    rendered = "".join(f'''<tr><td>{esc(row['entry_id'])}</td><td>{esc(row['date'])}</td><td>{esc(row['account'])}</td><td class="number">{esc(row['debit'])}</td><td class="number">{esc(row['credit'])}</td><td><a href="{esc(row['source_url'])}">{esc(row['document'])}, page {row['page']}</a></td></tr>''' for row in rows)
    return f'''<div class="table-wrap"><table class="evidence"><caption>{esc(title)}</caption><thead><tr><th scope="col">Journal</th><th scope="col">Date</th><th scope="col">Account</th><th scope="col">Debit USD</th><th scope="col">Credit USD</th><th scope="col">Source</th></tr></thead><tbody>{rendered or '<tr><td colspan="6">No contributing accounts in this period.</td></tr>'}</tbody></table></div>'''


def workspace(ledger: Ledger, query: dict[str, str], error: str | None = None) -> str:
    question = query.get("q", "profit")
    start, end = query.get("start", "2026-11-01"), query.get("end", "2026-11-30")
    options = ''.join(f'<option value="{key}"{" selected" if question == key else ""}>{label}</option>' for key, label in [("profit", "What was profit?"), ("revenue", "What was revenue?"), ("expenses", "What were expenses?")])
    form = f'''<aside><h2>Ask the books</h2><form method="get" action="/"><label for="q">Question</label><select id="q" name="q">{options}</select><label for="start">From</label><input id="start" name="start" type="date" required value="{esc(start)}"><label for="end">Through</label><input id="end" name="end" type="date" required value="{esc(end)}"><button>Calculate and trace</button></form><p class="muted">Available entries: {ledger.first} through {ledger.last}. The selected dates are inclusive.</p><p class="muted">Supported questions use fixed calculation rules. No language model is connected.</p></aside>'''
    if error:
        paper = f'<section class="paper"><h2>Check your question</h2><p class="error">{esc(error)}</p></section>'
    else:
        answer = ledger.answer(question, start, end)
        total_rows = ''.join(f'<tr><th scope="row">{name.title()}</th><td>USD {answer["totals"][name]}</td></tr>' for name in ("revenue", "expenses", "profit"))
        api = '/api/answer?' + urlencode({"q": question, "start": start, "end": end})
        paper = f'''<section class="paper"><span class="tag">Computed from synthetic ledger</span><h2 style="margin-top:16px">{esc(answer['start'])} through {esc(answer['end'])}</h2><table class="statement"><caption>Profit and loss</caption><tbody>{total_rows}</tbody></table><div class="answer">{esc(answer['metric'].title())}<strong>USD {esc(answer['amount'])}</strong><span>{esc(answer['formula'])}</span></div><p>Follow each contributing account to its source page. Refunds reduce revenue; cash counterpart lines appear in the full journals below.</p>{evidence_table(answer['evidence'], 'Contributing ledger lines')}<details><summary>Inspect complete balanced journals</summary>{evidence_table(answer['journals'], 'Both sides of the cited journals')}</details><p><a href="{esc(api)}">Open the calculation and evidence as JSON</a></p></section>'''
    return shell("Ask the books", f'<div class="intro"><h1>Every figure has a paper trail.</h1><p>Ask a focused question about Northbank Studio, inspect the arithmetic, and open the records behind the answer.</p></div><div class="layout">{form}{paper}</div>')


def make_handler(ledger: Ledger):
    class Handler(BaseHTTPRequestHandler):
        def send_body(self, status: int, body: str, content_type: str = "text/html; charset=utf-8") -> None:
            encoded = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self) -> None:
            request = urlsplit(self.path)
            if len(request.query) > 4096:
                self.send_body(400, shell("Question too long", "<p>Use a shorter question and date range.</p>"))
                return
            try:
                parsed = parse_qs(request.query, keep_blank_values=True, max_num_fields=10)
                if any(len(values) != 1 for values in parsed.values()):
                    raise ValueError("Each query field must occur once.")
                query = {key: values[0] for key, values in parsed.items()}
                if set(query) - {"q", "start", "end"}:
                    raise ValueError("Use only q, start and end query fields.")
            except ValueError as exc:
                self.send_body(400, shell("Invalid request", f'<p class="error">{esc(exc)}</p>'))
                return
            if request.path == "/health":
                self.send_body(200, json.dumps({"status": "ok", "ledger_lines": len(ledger.lines)}), "application/json")
            elif request.path == "/favicon.ico":
                self.send_body(204, "", "image/x-icon")
            elif request.path == "/":
                try:
                    self.send_body(200, workspace(ledger, query))
                except ValueError as exc:
                    self.send_body(400, workspace(ledger, query, str(exc)))
            elif request.path == "/api/answer":
                try:
                    answer = ledger.answer(query.get("q", "profit"), query.get("start"), query.get("end"))
                    self.send_body(200, json.dumps(answer, indent=2), "application/json")
                except ValueError as exc:
                    self.send_body(400, json.dumps({"error": str(exc)}), "application/json")
            elif match := re.fullmatch(r"/documents/([A-Za-z0-9-]+)/([1-9]\d{0,3})", request.path):
                document, page = match.group(1), int(match.group(2))
                try:
                    text = ledger.document_page(document, page)
                    self.send_body(200, shell(f"{document}, page {page}", f'<p><a href="/">Back to the books</a></p><section class="paper"><h1>{esc(document)}</h1><h2>Page {page}</h2><pre>{esc(text)}</pre><p class="muted">This source is supplied text, not OCR output. It is an invented source page.</p></section>'))
                except ValueError as exc:
                    self.send_body(404, shell("Source not found", f'<p>{esc(exc)}</p>'))
            else:
                self.send_body(404, shell("Page not found", '<p>Page not found. <a href="/">Open the books</a>.</p>'))

    return Handler


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8905)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(Ledger()))
    print(f"Ledger evidence workspace: http://127.0.0.1:{args.port}/", flush=True)
    server.serve_forever()
