"""İşçi düğüm: işi yapar, bağlantı gelince (yeniden denemeyle) önce kaynağa etki, sonra sonucu gönderir."""
import argparse, json, time
from common import envelope, now_ms, post

ap = argparse.ArgumentParser()
ap.add_argument("node"); ap.add_argument("task")
ap.add_argument("--cls", default="critical"); ap.add_argument("--token", type=int, default=1)
ap.add_argument("--dur", type=float, default=0.2); ap.add_argument("--sink", default="http://127.0.0.1:8080")
ap.add_argument("--gate"); ap.add_argument("--deadline", type=float, default=10.0)
a = ap.parse_args()

def send(msg_type, payload):
    end, n = time.time() + a.deadline, 1
    while True:
        try:
            code, body = post(a.sink, envelope(msg_type, a.node, payload, attempt=n), gate=a.gate)
            print(json.dumps({"node": a.node, "msg": msg_type, "code": code, "decision": body.get("decision"), "t": now_ms()}), flush=True)
            return
        except OSError:
            if time.time() > end:
                print(json.dumps({"node": a.node, "msg": msg_type, "code": 0, "decision": "unreachable", "t": now_ms()}), flush=True); return
            n += 1; time.sleep(0.1)

time.sleep(a.dur)                    # iş yürütülüyor
base = {"task_id": a.task, "owner_node_id": a.node, "fencing_token": a.token, "security_class": a.cls}
if a.cls == "critical":
    send("effect.apply", base)
send("result.submit", {**base, "execution_id": f"{a.task}:{a.node}", "output_manifest_id": f"om-{a.task}-{a.node}"})
