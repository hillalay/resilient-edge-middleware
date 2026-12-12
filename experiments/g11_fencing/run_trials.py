"""Yerel mod: sink + işçi süreçleri; ağ kopması 'gate' dosyasıyla taklit edilir. Docker modu için run_docker.sh."""
import argparse, csv, json, os, statistics, subprocess, sys, tempfile, time, socket
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from common import envelope, now_ms, post

HERE = os.path.dirname(os.path.abspath(__file__))
def free_port():
    s = socket.socket(); s.bind(("", 0)); p = s.getsockname()[1]; s.close(); return p
def py(*args, **kw): return subprocess.Popen([sys.executable, os.path.join(HERE, *args[:1]), *args[1:]], stdout=subprocess.PIPE, text=True, **kw)
def outs(proc): return [json.loads(l) for l in proc.communicate()[0].splitlines() if l.strip()]

class Ctx:
    def __init__(s, sink): s.sink = sink
    def decide(s, task, owner, token, votes, scope="grant_ownership", prev=None, dec=None):
        dec = dec or f"d-{task}-{token}"
        c, b = post(s.sink, envelope("quorum.decision", "v1", {"decision_id": dec, "task_id": task, "owner_node_id": owner,
              "membership_configuration_id": "cfg-1", "fencing_token": token, "scope": scope, "votes": votes}))
        if c != 200: return c, b["decision"]
        ev = {"event_id": f"e-{task}-{token}", "task_id": task, "security_class": "critical",
              "event_type": "ownership_granted" if scope == "grant_ownership" else "ownership_transferred",
              "issuer_node_id": "v1", "issued_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "payload": {"authorization_id": f"a-{task}-{token}", "task_id": task, "owner_node_id": owner,
                          "membership_configuration_id": "cfg-1", "fencing_token": token, "scope": scope,
                          "quorum_decision_ref": {"decision_id": dec},
                          "predecessor_authorization": {"task_id": task, "authorization_id": prev} if prev else None}}
        c, b = post(s.sink, envelope("authority.event", "v1", ev)); return c, b["decision"]
    def worker(s, node, task, **kw):
        a = [node, task, "--sink", s.sink] + [x for k, v in kw.items() for x in (f"--{k}", str(v))]
        return py("worker.py", *a)

def s1_routine_dup(c, i):
    t = f"s1-{i}"; ps = [c.worker(n, t, cls="routine", dur=0.1) for n in "AB"]
    d = sorted(o["decision"] for p in ps for o in outs(p) if o["msg"] == "result.submit")
    return d == ["accepted", "duplicate"], {}
def s2_stale(c, i, gate):
    t = f"s2-{i}"; assert c.decide(t, "A", 1, ["v1", "v2"])[0] == 200
    open(gate, "w").close(); pa = c.worker("A", t, token=1, dur=0.1, gate=gate, deadline=8)   # A kopuk ağda çalışıyor
    time.sleep(0.3)                                                                        # lease süresi doldu (varsayım)
    assert c.decide(t, "B", 2, ["v2", "v3"], "transfer_ownership", prev=f"a-{t}-1")[0] == 200
    t0 = now_ms(); ob = outs(c.worker("B", t, token=2, dur=0.05)); os.remove(gate); oa = outs(pa)
    rb = [o for o in ob if o["msg"] == "result.submit"][0]
    ok = (rb["decision"] == "accepted" and [(o["msg"], o["decision"]) for o in oa] ==
          [("effect.apply", "stale_token"), ("result.submit", "stale_token")])
    return ok, {"recovery_ms": rb["t"] - t0}
def s3_no_quorum(c, i):
    t = f"s3-{i}"; r1 = c.decide(t, "B", 1, ["v1"]); r2 = c.decide(t, "B", 1, ["v1", "x9", "x8"], dec=f"d2-{t}")
    return r1 == (403, "no_quorum") and r2 == (403, "no_quorum"), {}
def s4_forged(c, i):
    t = f"s4-{i}"; c.decide(t, "A", 1, ["v1", "v2"])
    r = [[(o["msg"], o["decision"]) for o in outs(c.worker(n, t, token=k, dur=0))] for n, k in (("C", 1), ("A", 5))]
    return r[0][1] == ("result.submit", "wrong_owner") and r[1][1] == ("result.submit", "unknown_future_token"), {}
def s5_nonmono(c, i):
    t = f"s5-{i}"; c.decide(t, "A", 1, ["v1", "v2"])
    r = c.decide(t, "B", 3, ["v1", "v2"], "transfer_ownership", prev=f"a-{t}-1")
    return r == (409, "non_monotonic_token"), {}

def _validate_s6_renewal(message, schemas):
    from jsonschema import Draft202012Validator, FormatChecker
    from referencing import Registry, Resource

    common_schema = json.loads((schemas / "v1/common.schema.json").read_text(encoding="utf-8"))
    registry = Registry().with_resource(common_schema["$id"], Resource.from_contents(common_schema))
    formats = FormatChecker()

    @formats.checks("date-time", raises=ValueError)
    def check_date_time(value):
        return not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is not None

    for schema_path, instance in (
        ("message_envelope.schema.json", message),
        ("v1/authority.schema.json", message["payload"]),
    ):
        schema = json.loads((schemas / schema_path).read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema, registry=registry, format_checker=formats)
        error = next(validator.iter_errors(instance), None)
        if error is not None:
            raise ValueError(f"{schema_path}: {error.message}")


def s6_unsupported_event(c, i):
    task = f"s6-{i}"
    grant = c.decide(task, "A", 1, ["v1", "v2"])
    if grant != (200, "granted"):
        return False, {"error": f"S6 initial ownership grant failed: {grant!r}"}

    schemas = Path(HERE).parents[1] / "schemas"
    issuer = "v1"
    issued_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        examples = json.loads((schemas / "v1/examples/authority.json").read_text(encoding="utf-8"))
        event = deepcopy(examples["lease_renewal"])
        event.update(event_id=f"e-{task}-r", task_id=task, issuer_node_id=issuer, issued_at=issued_at)
        lease = event["payload"]
        lease.update(
            lease_id=f"lease-{task}-2",
            predecessor_lease_id=f"lease-{task}-1",
            issuer_node_id=issuer,
            issued_at=issued_at,
        )
        lease["ownership_ref"].update(task_id=task, authorization_id=f"a-{task}-1")
        message = envelope("authority.event", issuer, event)
        _validate_s6_renewal(message, schemas)
    except Exception as exc:
        error = f"S6 renewal could not be prepared and validated: {exc}"
        print(error, file=sys.stderr)
        return False, {"error": error}

    code, body = post(c.sink, message)
    response = code, body["decision"]
    if response != (422, "unsupported_event_type"):
        return False, {"error": f"S6 unexpected renewal response: {response!r}"}

    operations = [
        (output["msg"], output["code"], output["decision"])
        for output in outs(c.worker("A", task, token=1, dur=0))
    ]
    if operations != [("effect.apply", 200, "ok"), ("result.submit", 200, "accepted")]:
        return False, {"error": f"S6 existing owner operations failed: {operations!r}"}
    return True, {}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("-n", type=int, default=30); ap.add_argument("--out", default="results")
    ap.add_argument("--schema", default=os.path.join(HERE, "..", "..", "schemas", "message_envelope.schema.json"))
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    if os.path.exists(a.schema): os.environ["ENVELOPE_SCHEMA"] = a.schema
    port = free_port(); log = os.path.join(a.out, "sink_log.jsonl"); open(log, "w").close()
    sink = subprocess.Popen([sys.executable, os.path.join(HERE, "sink.py"), "--port", str(port), "--log", log], stdout=subprocess.DEVNULL)
    time.sleep(0.7); c = Ctx(f"http://127.0.0.1:{port}"); gate = os.path.join(tempfile.gettempdir(), "gateA")
    sc = {"s1_routine_duplicate": s1_routine_dup, "s2_stale_after_transfer": lambda c, i: s2_stale(c, i, gate),
          "s3_no_quorum": s3_no_quorum, "s4_forged_owner_or_token": s4_forged, "s5_non_monotonic_token": s5_nonmono,
          "s6_unsupported_event_type": s6_unsupported_event}
    rows = []
    try:
        for name, fn in sc.items():
            for i in range(a.n):
                try: ok, m = fn(c, i)
                except Exception as e: ok, m = False, {"error": repr(e)}
                rows.append({"scenario": name, "trial": i, "pass": int(ok), "recovery_ms": m.get("recovery_ms", ""), "error": m.get("error", "")})
    finally:
        sink.terminate()
    with open(os.path.join(a.out, "results.csv"), "w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)
    summ = {}
    for name in sc:
        r = [x for x in rows if x["scenario"] == name]; rec = sorted(x["recovery_ms"] for x in r if x["recovery_ms"] != "")
        summ[name] = {"trials": len(r), "passed": sum(x["pass"] for x in r)}
        if rec: summ[name].update(recovery_ms_median=statistics.median(rec), recovery_ms_max=rec[-1])
    json.dump(summ, open(os.path.join(a.out, "summary.json"), "w"), indent=2); print(json.dumps(summ, indent=2))
    sys.exit(0 if all(v["passed"] == v["trials"] for v in summ.values()) else 1)
