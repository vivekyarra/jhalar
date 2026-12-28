"""Loopback-only, dependency-light HTTP entry point for the real demo engine."""
from __future__ import annotations

import argparse
import json
import os
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

from .network import Network
from .fixtures import DEMO_CHAT

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
MAX_BODY = 64 * 1024
MAX_CHAT = 12_000
ATTACKS = {"impersonation", "fake-reviews", "fake_reviews", "sybil",
           "bad-work", "bad_work", "frame", "framing", "framing-one",
           "framing-two", "frame-one", "frame-two", "defense",
           "reader", "calculator", "settler", "replay", "all"}
ROLES = {None, "reader", "calculator", "settler"}
KINDS = {None,"auto","skip","move","reverse","skip_payment","move_200",
         "reverse_payment","frame","accomplice"}

class RequestError(ValueError):
    pass

def unique_object(pairs):
    obj = {}
    for key,value in pairs:
        if key in obj:
            raise RequestError("Duplicate JSON field")
        obj[key] = value
    return obj

def boolean(data: dict, name: str, default: bool) -> bool:
    value = data.get(name, default)
    if type(value) is not bool:
        raise RequestError(f"{name} must be boolean")
    return value

class App:
    """One local network, independent attack sandboxes, serialized mutations."""
    def __init__(self, seed: int = 42):
        self.seed = seed
        self.network = Network(seed=seed)
        self.lock = threading.RLock()

    def control(self, route: str, data: dict):
        """Stop and resume. Runs without the job lock, so it works while agents are busy."""
        if set(data) - {"agent_id"}:
            raise RequestError("Unknown request field")
        agent = data.get("agent_id")
        if agent is not None and not isinstance(agent, str):
            raise RequestError("agent_id must be text")
        network = self.network
        return network.stop(agent) if route == "/api/stop" else network.resume(agent)

    def dispatch(self, route: str, data: dict):
        if route in ("/api/stop", "/api/resume"):
            return self.control(route, data)
        with self.lock:
            if route == "/api/run":
                allowed = {"chat", "sabotage_role", "sabotage_kind", "liars",
                           "force_inspect", "defense", "complain", "defer_inspect", "slow"}
                if set(data) - allowed:
                    raise RequestError("Unknown request field")
                chat = data.get("chat", DEMO_CHAT)
                if not isinstance(chat, str) or not chat.strip() or len(chat) > MAX_CHAT:
                    raise RequestError("Chat must be nonempty text, at most 12000 characters")
                role = data.get("sabotage_role")
                kind = data.get("sabotage_kind")
                if role == "" or role == "none":
                    role = None
                if kind == "":
                    kind = None
                if not isinstance(role, (str,type(None))) or role not in ROLES:
                    raise RequestError("Invalid sabotage role")
                if not isinstance(kind, (str,type(None))) or kind not in KINDS:
                    raise RequestError("Invalid sabotage mode")
                liars = data.get("liars", 0)
                if type(liars) is not int or liars not in (0,1,2,3):
                    raise RequestError("liars must be 0, 1, 2, or 3")
                args = dict(sabotage_role=role, sabotage_kind={"auto":None,"skip_payment":"skip","move_200":"move","reverse_payment":"reverse"}.get(kind,kind),
                            liars=liars, force_inspect=boolean(data,"force_inspect",True),
                            defense=boolean(data,"defense",True), complain=boolean(data,"complain",False),
                            defer_inspect=boolean(data,"defer_inspect",False))
                self.network.pace_seconds = 0.8 if boolean(data,"slow",False) else 0.0
                try:
                    return self.network.run(chat, **args)
                finally:
                    self.network.pace_seconds = 0.0
            if route == "/api/inspect":
                if set(data) - {"job_id","defense","complain"}:
                    raise RequestError("Unknown request field")
                job = data.get("job_id")
                if not isinstance(job, str) or not job or len(job) > 128:
                    raise RequestError("A valid job_id is required")
                return self.network.inspect(job,defense=(boolean(data,"defense",True) if "defense" in data else None),
                                            complain=boolean(data,"complain",True))
            if route == "/api/attack":
                if set(data) != {"name"} or not isinstance(data["name"],str) or data["name"] not in ATTACKS:
                    raise RequestError("Unknown attack")
                from .attacks import run_attack
                # Isolated attack network: do not alter the judge demo's reputation.
                return run_attack({"replay":"impersonation","frame-one":"framing","frame-two":"framing","framing-one":"framing","framing-two":"framing"}.get(data["name"],data["name"]))
            if route == "/api/reset":
                if data:
                    raise RequestError("Reset takes an empty object")
                self.network = Network(seed=self.seed)
                return {"ok":True}
            raise KeyError(route)

def make_server(host="127.0.0.1", port=8000, *, seed=42, quiet=False):
    if host not in ("127.0.0.1","localhost"):
        raise ValueError("Demo server binds loopback only; do not expose the sabotage interface")
    app = App(seed)

    class Handler(BaseHTTPRequestHandler):
        server_version = "JHALAR/1"
        def log_message(self, fmt, *args):
            if not quiet:
                super().log_message(fmt,*args)

        def reply(self,status,body,mime):
            self.send_response(status)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(body)

        def json(self,status,data):
            body = json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8")
            self.reply(status,body,"application/json; charset=utf-8")

        def local(self):
            # Reject DNS rebinding and browser cross-origin mutation attempts.
            port = self.server.server_address[1]
            hosts = {f"127.0.0.1:{port}",f"localhost:{port}"}
            hostname = self.headers.get("Host","")
            if hostname not in hosts:
                self.json(403,{"error":"Untrusted Host"})
                return False
            origin = self.headers.get("Origin")
            if origin and origin not in {f"http://{h}" for h in hosts}:
                self.json(403,{"error":"Cross-origin request blocked"})
                return False
            return True

        def do_GET(self):
            if not self.local(): return
            path = urlsplit(self.path).path
            if path in ("/","/index.html","/styles.css","/app.js"):
                leaf = "index.html" if path in ("/","/index.html") else path[1:]
                file = WEB / leaf
                if not file.is_file():
                    return self.json(404,{"error":"Missing frontend asset"})
                mime = {"index.html":"text/html","styles.css":"text/css","app.js":"text/javascript"}[leaf]
                return self.reply(200,file.read_bytes(),mime+"; charset=utf-8")
            if path == "/favicon.ico":
                return self.reply(204,b"","image/x-icon")
            if path == "/api/health":
                return self.json(200,{"status":"ready","engine":"real","live_model_opt_in":os.environ.get("JHALAR_LIVE")=="1"})
            if path == "/api/sample":
                examples = [{"id":"demo","label":"Classic trip","chat":DEMO_CHAT}]
                source = ROOT / "data" / "llm_chats.json"
                if source.is_file():
                    rows = json.loads(source.read_text(encoding="utf-8-sig"))
                    examples += [{"id":r["id"],"label":("Recorded model · " + r["id"]),"chat":r["chat"]} for r in rows if r["id"] in {"L01","L11","L12","L14"}]
                return self.json(200,{"chat":DEMO_CHAT,"money_unit":"paise","examples":examples})
            if path == "/api/agents":
                # Read without the job lock, so the directory and stop buttons stay usable during a job.
                return self.json(200,{"agents":app.network.list_agents(),"control":app.network.control()})
            if path == "/api/export":
                q = parse_qs(urlsplit(self.path).query)
                ids = q.get("job_id", [])
                if len(ids) != 1 or len(ids[0]) > 128:
                    return self.json(400,{"error":"A job_id is required"})
                try:
                    with app.lock:
                        bundle = app.network.export(ids[0])
                    from .verify import verify_bundle
                    verify_bundle(bundle)
                    return self.json(200,bundle)
                except (ValueError,KeyError):
                    return self.json(400,{"error":"Unknown job or invalid signed evidence"})
            if path == "/api/metrics":
                result = ROOT / "evidence" / "benchmark.json"
                if result.is_file() and result.stat().st_size < 2_000_000:
                    return self.reply(200,result.read_bytes(),"application/json; charset=utf-8")
                return self.json(404,{"error":"Benchmark has not been saved yet"})
            return self.json(404,{"error":"Not found"})

        def drain(self):
            """Read a refused request's body first. Otherwise Windows may cut the connection before our answer arrives."""
            try:
                left = min(int(self.headers.get("Content-Length","0")), MAX_BODY)
            except ValueError:
                return
            if left > 0:
                self.rfile.read(left)

        def do_POST(self):
            hosts = {f"{h}:{self.server.server_address[1]}" for h in ("127.0.0.1","localhost")}
            origin = self.headers.get("Origin")
            if self.headers.get("Host","") not in hosts or (origin and origin not in {f"http://{h}" for h in hosts}):
                self.drain()
            if not self.local(): return
            path = urlsplit(self.path).path
            if path not in {"/api/run","/api/inspect","/api/attack","/api/reset","/api/stop","/api/resume"}:
                self.drain()
                return self.json(404,{"error":"Not found"})
            if self.headers.get_content_type() != "application/json":
                self.drain()
                return self.json(415,{"error":"Use application/json"})
            try:
                length = int(self.headers.get("Content-Length","-1"))
            except ValueError:
                return self.json(400,{"error":"Invalid Content-Length"})
            if not 0 <= length <= MAX_BODY:
                return self.json(413,{"error":"Request too large or missing length"})
            try:
                data = json.loads(self.rfile.read(length),object_pairs_hook=unique_object,parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Non-finite number")))
                if not isinstance(data, dict):
                    raise RequestError("JSON object required")
                outcome = app.dispatch(path,data)
                self.json(200,outcome)
            except (ValueError, TypeError, KeyError) as e:
                # Validation and eligibility errors are safe user-visible diagnostics.
                self.json(400,{"error":str(e) or "Invalid request"})
            except Exception:
                # Avoid exposing server internals or secrets (e.g. model provider errors).
                self.log_error("Engine request failed for %s",path)
                self.json(500,{"error":"Engine request failed; inspect local terminal"})

    server = ThreadingHTTPServer((host,port),Handler)
    server.daemon_threads = True
    server.app = app
    return server

def main(argv=None):
    parser = argparse.ArgumentParser(description="JHALAR local judge demo; real signed jobs. No uploads or internet required.")
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--quiet",action="store_true")
    args = parser.parse_args(argv)
    server = make_server(port=args.port,seed=args.seed,quiet=args.quiet)
    print(f"JHALAR ready at http://127.0.0.1:{server.server_address[1]}",flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == "__main__":
    main()

