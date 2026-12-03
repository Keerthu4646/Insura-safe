import hashlib

from app.main import GENESIS, canonical


def test_hash_chain_detects_tampering():
    recs = [{"id": str(i), "action": "x", "payload": {"n": i}} for i in range(5)]
    prev, chain = GENESIS, []
    for r in recs:
        h = hashlib.sha256((prev + canonical(r)).encode()).hexdigest()
        chain.append((prev, h, r))
        prev = h
    chain[2][2]["payload"]["n"] = 999  # tamper
    broken = [i for i, (p, h, r) in enumerate(chain) if hashlib.sha256((p + canonical(r)).encode()).hexdigest() != h]
    assert broken == [2]


def test_canonical_json_is_order_independent():
    assert canonical({"b": 1, "a": 2}) == canonical({"a": 2, "b": 1})
