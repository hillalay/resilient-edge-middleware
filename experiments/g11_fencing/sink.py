"""Sonuç toplayıcı + kaynak: kritik görevler için iki seviyeli fencing, quorum kararı ve sonuç tekilleştirme."""
import argparse, json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from common import now_ms

VOTERS = {"v1", "v2", "v3"}          # cfg-1 oy veren çekirdek
CONFIGS = {"cfg-1"}
SUPPORTED_EVENTS = {"ownership_granted", "ownership_transferred"}
lock = threading.Lock()
decisions, auth, accepted, effects = {}, {}, {}, {}
LOG = None

def log(**kw):
    LOG.write(json.dumps({"t": now_ms(), **kw}, ensure_ascii=False) + "\n"); LOG.flush()

def check_critical(task, owner, token):
    a = auth.get(task)
    if a is None: return 403, "no_authority"
    if token < a["token"]: return 409, "stale_token"
    if token > a["token"]: return 409, "unknown_future_token"
    if owner != a["owner"]: return 403, "wrong_owner"
    return 200, "ok"

def handle(env):
    t, p = env["msg_type"], env["payload"]
    if t == "quorum.decision":
        if p["membership_configuration_id"] not in CONFIGS: return 403, "unknown_configuration"
        if len(set(p["votes"]) & VOTERS) <= len(VOTERS) // 2: return 403, "no_quorum"
        decisions[p["decision_id"]] = p; return 200, "decision_recorded"
    if t == "authority.event":
        body = p["payload"]
        if p["security_class"] == "routine": return 200, "recorded"
        if p["event_type"] not in SUPPORTED_EVENTS: return 422, "unsupported_event_type"  # ör. kritik lease_renewed henüz işlenmiyor
        task = p["task_id"]; d = decisions.get(body["quorum_decision_ref"]["decision_id"])
        if d is None: return 403, "unknown_decision"
        five = ("task_id", "owner_node_id", "membership_configuration_id", "fencing_token")
        if any(d[k] != body[k] for k in five) or d["scope"] != body["scope"]: return 403, "decision_mismatch"
        cur = auth.get(task)
        if body["fencing_token"] != (cur["token"] if cur else 0) + 1: return 409, "non_monotonic_token"
        if body["scope"] == "grant_ownership" and cur: return 409, "grant_over_existing"
        if body["scope"] == "transfer_ownership":
            pred = body.get("predecessor_authorization")
            if not cur or not pred or pred["authorization_id"] != cur["authorization_id"]: return 409, "bad_predecessor"
        auth[task] = {"owner": body["owner_node_id"], "token": body["fencing_token"], "authorization_id": body["authorization_id"]}
        return 200, "granted"
    task = p["task_id"]
    if t == "effect.apply":          # 2. seviye: kritik yan etkiyi uygulayan kaynak
        code, why = check_critical(task, p["owner_node_id"], p["fencing_token"])
        if code == 200: effects[task] = (p["owner_node_id"], p["fencing_token"])
        return code, why
    if t == "result.submit":         # 1. seviye: sonuç kabul noktası
        if p["security_class"] == "critical":
            code, why = check_critical(task, p["owner_node_id"], p["fencing_token"])
            if code != 200: return code, why
        if task in accepted: return 200, "duplicate"
        accepted[task] = p["execution_id"]; return 200, "accepted"
    return 400, "unknown_msg_type"

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self._send(200, {"ok": True, "tasks": len(auth)})
    def do_POST(self):
        env = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with lock:
            code, why = handle(env)
        log(msg=env["msg_type"], sender=env["sender_node_id"], task=env["payload"].get("task_id"), code=code, decision=why)
        self._send(code, {"decision": why, "in_reply_to": env["message_id"]})
    def _send(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=8080); ap.add_argument("--log", default="sink_log.jsonl")
    a = ap.parse_args(); LOG = open(a.log, "a", encoding="utf8")
    print(f"sink dinliyor :{a.port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", a.port), H).serve_forever()
