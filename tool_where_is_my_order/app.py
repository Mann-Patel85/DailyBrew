# app.py: Where Is My Order, a small internal web tool (Python standard library only).
#
#   python app.py          then open http://127.0.0.1:8000
import json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import core

HOST, PORT = "127.0.0.1", 8000
PAGE = os.path.join(core.HERE, "index.html")


def api_search(params):
    orders, tickets = core.load_orders(), core.load_tickets()
    matched_by, phone, rows = core.search(params.get("q", [""])[0], orders)
    if not rows:
        return {"found": False}
    open_count = sum(1 for t in core.open_tickets(tickets) if t["customer_phone"] == phone)
    return {"found": True, "matched_by": matched_by, "phone": phone,
            "customer_name": rows[0]["customer_name"], "open_tickets": open_count,
            "orders": [dict(o, delayed=core.is_delayed(o)) for o in rows]}


def api_tickets(_):
    return {"tickets": core.ticket_queue(core.load_orders(), core.load_tickets())}


def api_flags(_):
    orders, tickets = core.load_orders(), core.load_tickets()
    names = {o["customer_phone"]: o["customer_name"] for o in orders}
    multi = core.multi_ticket_customers(tickets)
    return {
        "delay_days": core.DELAY_DAYS,
        "delayed_orders": core.delayed_orders(orders),
        "multi_ticket_customers": [
            {"phone": p, "customer_name": names.get(p, ""), "open_tickets": n,
             "tickets": [t for t in core.newest_first(core.open_tickets(tickets))
                         if t["customer_phone"] == p]}
            for p, n in sorted(multi.items(), key=lambda kv: -kv[1])],
    }


ROUTES = {"/api/search": api_search, "/api/tickets": api_tickets, "/api/flags": api_flags}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            self._send(200, "text/html; charset=utf-8", open(PAGE, "rb").read())
        elif url.path in ROUTES:
            try:
                body = json.dumps(ROUTES[url.path](parse_qs(url.query)), ensure_ascii=False)
                self._send(200, "application/json; charset=utf-8", body.encode("utf-8"))
            except Exception as e:
                self._send(500, "application/json", json.dumps({"error": str(e)}).encode())
        else:
            self._send(404, "text/plain", b"Not found")

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):   # keep the console quiet
        pass


if __name__ == "__main__":
    print(f"Where Is My Order running at http://{HOST}:{PORT}  (Ctrl+C to stop)")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
