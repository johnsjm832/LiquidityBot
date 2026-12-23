"""Private read-only historical research snapshot. No broker or filesystem routes."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def snapshot():
    data = json.loads(Path(__file__).with_name('adaptive_results.json').read_text())
    rows = []
    for symbol in ('QQQ', 'SPY', 'BTC'):
        item = data[symbol]
        rows.append(f"<tr><th>{symbol}</th><td>{item['original/R']:+.2f}R</td>"
                    f"<td>{item['adaptive/R']:+.2f}R</td><td>{item['adaptive/n']:d}</td></tr>")
    return ("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>LiquidityBot | Research</title><style>
body{background:#101b26;color:#edf5fa;font:16px system-ui;margin:8vh auto;padding:1rem;max-width:46rem}
small{color:#68e2c0;letter-spacing:.12em}table{width:100%;border-collapse:collapse}
td,th{text-align:right;border-bottom:1px solid #365064;padding:1em .25em}
th:first-child{text-align:left}p{color:#b7c9db;line-height:1.6}
</style><small>LIQUIDITYBOT / BUILD 15</small><h1>Strategy comparison</h1>
<p>September 2025 – May 2026 · Historical simulations only<br>No live data or order execution</p>
<table><thead><tr><th>Asset</th><th>Original</th><th>Adaptive</th><th>Adaptive trades</th></tr></thead>
<tbody>""" + ''.join(rows) + """</tbody></table>
<p>Net results in units of initial trade risk (R). Both strategies use the same eligible
mornings per asset. No adaptive strategy qualified for trading.</p></html>""").encode()


class Handler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.respond(False)

    def do_GET(self):
        self.respond(True)

    def respond(self, body):
        if self.path == '/healthz':
            content, mime = b'{"status":"ok","mode":"offline"}', 'application/json'
        elif self.path == '/':
            content, mime = self.server.page, 'text/html; charset=utf-8'
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if body:
            self.wfile.write(content)


def server(port):
    page = snapshot()
    httpd = ThreadingHTTPServer(('0.0.0.0', port), Handler)
    httpd.page = page
    return httpd


if __name__ == '__main__':
    with server(int(os.environ.get('PORT', '8080'))) as app:
        print('LiquidityBot historical snapshot ready on port', app.server_port)
        app.serve_forever()
