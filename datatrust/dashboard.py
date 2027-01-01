"""Local synthetic stewardship dashboard; optional explicitly isolated container interface."""
from __future__ import annotations
import argparse
from collections import deque
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import sqlite3
from urllib.parse import urlsplit

from .pipeline import ROOT
from .decisions import DecisionStore
from .stewardship import ACTORS, Stewardship, WorkflowError

WEB = Path(__file__).resolve().parent / "web"
ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
           "/styles.css": ("styles.css", "text/css; charset=utf-8"),
           "/app.js": ("app.js", "text/javascript; charset=utf-8")}


def make_server(ledger: Path, review_db: Path, port: int = 8765, *, container_mode: bool = False):
    store = Stewardship(ledger, review_db)
    decisions = DecisionStore(store)
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        server_version = "DataTrustDemo/0.6"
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
                elif path == "/healthz":
                    ready = bool(store.batches())
                    with store.reviews() as review:
                        review.execute("SELECT COUNT(*) FROM proposals").fetchone()
                    self.send_body(200 if ready else 503, {"ready":ready,"synthetic_demo":True})
                elif path == "/api/operations":
                    from .ops import health,read_json
                    state = ledger.resolve().parent
                    if not (state/"status.json").is_file():
                        self.send_body(200, {"managed":False,"events":[]})
                    else:
                        status = read_json(state/"status.json")
                        try:
                            readiness = health(state,int(os.environ.get("DATATRUST_INTERVAL_SECONDS","300"))*2+60)
                        except (ValueError,RuntimeError,KeyError,TypeError,sqlite3.Error,OSError):
                            readiness = {"healthy":False,"reason":"operational_evidence_invalid"}
                        events=[]
                        if (state/"events.jsonl").is_file():
                            with (state/"events.jsonl").open(encoding="utf-8") as log:
                                for line in deque(log,maxlen=15):
                                    try: events.append(json.loads(line))
                                    except ValueError: continue
                        self.send_body(200,{"managed":True,"status":status,"health":readiness,"events":events})
                elif path == "/api/challenge":
                    from .challenge import prompt, reference, score
                    from .decisions import tradeoffs
                    target = reference()
                    self.send_body(200, {"prompt":prompt(),"reference":target,"reference_report":score(json.dumps(target)),
                                         "tradeoffs":tradeoffs()})
                elif path == "/api/advisory":
                    from .advisory import prompt, reference_response, evaluate_response
                    reference = reference_response()
                    self.send_body(200, {"prompt":prompt(),"reference":reference,
                                         "reference_report":evaluate_response(json.dumps(reference))})
                elif path == "/api/session":
                    self.send_body(200, {"token":token,"actors":ACTORS,"synthetic_demo":True})
                elif path == "/api/batches":
                    self.send_body(200, store.batches())
                elif path.startswith("/api/batches/"):
                    batch_id=path.removeprefix("/api/batches/")
                    batch=store.batch(batch_id)
                    batch["engineering_decisions"]=decisions.list(batch_id)
                    self.send_body(200,batch)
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
                limit = 32768 if urlsplit(self.path).path == "/api/decisions" else 16384 if urlsplit(self.path).path in ("/api/advisory/evaluate","/api/challenge/score") else 8192
                if not 0 < length <= limit:
                    self.send_body(413, {"error":f"Request body must be 1–{limit} bytes"})
                    return
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload,dict):
                    raise ValueError("Object required")
                path = urlsplit(self.path).path
                if path == "/api/decisions":
                    self.send_body(201,decisions.submit(payload))
                elif path.startswith("/api/decisions/") and path.endswith("/review"):
                    rid=path[len("/api/decisions/"):-len("/review")]
                    self.send_body(200,decisions.review(rid,payload))
                elif path == "/api/challenge/score":
                    from .challenge import score
                    if set(payload)!={"response"}:
                        raise WorkflowError("Only a structured challenge response is accepted")
                    try:
                        result=score(payload["response"])
                    except (ValueError,UnicodeError) as exc:
                        raise WorkflowError(str(exc)) from exc
                    self.send_body(200,result)
                elif path == "/api/advisory/evaluate":
                    from .advisory import evaluate_response
                    if set(payload) != {"response"}:
                        raise WorkflowError("Only a structured response is accepted")
                    try:
                        result = evaluate_response(payload["response"])
                    except (ValueError, UnicodeError) as exc:
                        raise WorkflowError(str(exc)) from exc
                    self.send_body(200,result)
                elif path == "/api/proposals":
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

    # Only Compose should opt into the container interface; publish to host loopback.
    return ThreadingHTTPServer(("0.0.0.0" if container_mode else "127.0.0.1",port), Handler)


def main():
    parser = argparse.ArgumentParser(description="Synthetic DataTrust stewardship dashboard (local demo only)")
    parser.add_argument("--db",type=Path,default=ROOT/"run/ledger.sqlite")
    parser.add_argument("--reviews",type=Path,default=ROOT/"run/stewardship.sqlite")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--container-mode",action="store_true",help="Internal container interface ONLY; publish host port to 127.0.0.1")
    args=parser.parse_args()
    try:
        with make_server(args.db,args.reviews,args.port,container_mode=args.container_mode) as server:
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
