"""Loopback-only synthetic stewardship dashboard; standard library HTTP server."""
from __future__ import annotations
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import sqlite3
from urllib.parse import urlsplit

from .pipeline import ROOT
from .stewardship import ACTORS, Stewardship, WorkflowError

WEB = Path(__file__).resolve().parent / "web"
ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
           "/styles.css": ("styles.css", "text/css; charset=utf-8"),
           "/app.js": ("app.js", "text/javascript; charset=utf-8")}


def make_server(ledger: Path, review_db: Path, port: int = 8765):
    store = Stewardship(ledger, review_db)
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        server_version = "DataTrustDemo/0.3"
        sys_version = ""

        def send_body(self, status, content, mime="application/json; charset=utf-8"):
            if not isinstance(content, bytes):
                content = json.dumps(content, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(content)

        def permitted_host(self):
            port = self.server.server_port
            return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def handle_error(self, exc):
            if isinstance(exc, WorkflowError):
                self.send_body(exc.status, {"error": str(exc)})
            elif isinstance(exc, (ValueError, json.JSONDecodeError)):
                self.send_body(400, {"error": "Invalid request"})
            elif isinstance(exc, (sqlite3.Error, OSError)):
                self.send_body(500, {"error": "Local database or asset operation failed"})
            else:
                raise exc

        def do_GET(self):
            if not self.permitted_host():
                self.send_body(403, {"error": "Loopback host required"})
                return
            path = urlsplit(self.path).path
            try:
                if path in ASSETS:
                    filename, mime = ASSETS[path]
                    self.send_body(200, (WEB/filename).read_bytes(), mime)
                elif path == "/api/session":
                    self.send_body(200, {"token":token,"actors":ACTORS,"synthetic_demo":True})
                elif path == "/api/batches":
                    self.send_body(200, store.batches())
                elif path.startswith("/api/batches/"):
                    self.send_body(200, store.batch(path.removeprefix("/api/batches/")))
                else:
                    self.send_body(404, {"error":"Not found"})
            except (WorkflowError, ValueError, sqlite3.Error, OSError) as exc:
                self.handle_error(exc)

        def do_POST(self):
            expected = f"http://{self.headers.get('Host')}"
            provided = self.headers.get("X-DataTrust-Token", "")
            if (not self.permitted_host() or self.headers.get("Origin") != expected
                or not provided.isascii() or not secrets.compare_digest(provided,token)):
                self.send_body(403, {"error":"Same-origin demo session token required"})
                return
            if self.headers.get("Content-Type","").split(";")[0] != "application/json":
                self.send_body(415, {"error":"JSON request required"})
                return
            try:
                length = int(self.headers.get("Content-Length","0"))
                if not 0 < length <= 8192:
                    self.send_body(413, {"error":"Request body must be 1–8192 bytes"})
                    return
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload,dict):
                    raise ValueError("Object required")
                path = urlsplit(self.path).path
                if path == "/api/proposals":
                    self.send_body(201,store.submit(payload))
                elif path.startswith("/api/proposals/") and path.endswith("/review"):
                    pid = path[len("/api/proposals/"):-len("/review")]
                    self.send_body(200,store.review(pid,payload))
                else:
                    self.send_body(404,{"error":"Not found"})
            except (WorkflowError, ValueError, sqlite3.Error, OSError) as exc:
                self.handle_error(exc)

        def log_message(self, fmt, *args):
            # Avoid logging source record identifiers or request payloads.
            pass

    return ThreadingHTTPServer(("127.0.0.1",port), Handler)


def main():
    parser = argparse.ArgumentParser(description="Synthetic DataTrust stewardship dashboard (local demo only)")
    parser.add_argument("--db",type=Path,default=ROOT/"run/ledger.sqlite")
    parser.add_argument("--reviews",type=Path,default=ROOT/"run/stewardship.sqlite")
    parser.add_argument("--port",type=int,default=8765)
    args=parser.parse_args()
    try:
        with make_server(args.db,args.reviews,args.port) as server:
            print(f"DataTrust dashboard: http://127.0.0.1:{server.server_port}",flush=True)
            print("Synthetic demonstration only. Demo roles are not authenticated. No ETL write access.",flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (WorkflowError,OSError,sqlite3.Error,ValueError) as exc:
        print(f"Dashboard failed: {exc}")
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
