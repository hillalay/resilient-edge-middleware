"""Ortak yardımcılar: mesaj zarfı (v1.0) oluşturma ve HTTP/JSON gönderimi (yalnız standart kütüphane)."""
import json, os, sys, time, urllib.error, urllib.request, uuid

def now_ms() -> int:
    return int(time.time() * 1000)

def envelope(msg_type, sender, payload, config_id="cfg-1", in_reply_to=None, attempt=1):
    return {
        "envelope_version": "1.0", "message_id": str(uuid.uuid4()), "sender_node_id": sender,
        "sent_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "msg_type": msg_type,
        "in_reply_to": in_reply_to, "attempt": attempt, "membership_configuration_id": config_id,
        "signature": None,  # imza G-5.x kapsamında; ön deneyde yok
        "payload": payload,
    }

_validator = None
def _check(body):
    """ENVELOPE_SCHEMA ortam değişkeni verilmişse zarfı JSON Schema ile doğrular."""
    global _validator
    path = os.environ.get("ENVELOPE_SCHEMA")
    if not path:
        return
    if _validator is None:
        try:
            import jsonschema
        except ImportError:
            print("UYARI: jsonschema kurulu değil, zarf doğrulaması atlandı (pip install jsonschema)", file=sys.stderr)
            os.environ.pop("ENVELOPE_SCHEMA", None); return
        _validator = jsonschema.Draft202012Validator(json.load(open(path, encoding="utf8")))
    _validator.validate(body)

def post(url, body, timeout=2.0, gate=None):
    """Gate dosyası varsa ağ kopuk sayılır (yerel mod); Docker modunda gerçek ağ kopar."""
    _check(body)
    if gate and os.path.exists(gate):
        raise ConnectionError("partitioned")
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
