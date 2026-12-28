import copy
import pytest
from jhalar.identity import Agent, Registry, IdentityError, canonical_json, digest


def setup_identity():
    a = Agent("reader-1", "owner-a", "reader")
    r = Registry()
    r.register(a)
    return a, r


def test_canonical():
    assert canonical_json({"b": [2, 1], "a": "€"}) == canonical_json({"a": "€", "b": (2, 1)})
    assert digest({"z": 1}) == digest({"z": 1})
    with pytest.raises(IdentityError):
        canonical_json({"bad": float("nan")})
    with pytest.raises(IdentityError):
        canonical_json({1: "bad"})


def test_sign_and_replay():
    a, r = setup_identity()
    e = a.sign("run", 0, {"chat": "hello"}, [1], recipient="calculator")
    assert r.verify(e, job_id="run", step=0, input_data={"chat": "hello"}, kind="work", recipient="calculator")
    with pytest.raises(IdentityError, match="Replay"):
        r.verify(e)
    assert r.verify(e, consume=False)
    with pytest.raises(IdentityError, match="Replay"):
        r.verify(a.sign("another", 1, {}, {}, nonce=e["nonce"]))


def test_impersonation_and_card_replay():
    a, r = setup_identity()
    with pytest.raises(IdentityError):
        r.register(a.card())
    bad = Agent(a.agent_id, a.owner, a.role)
    with pytest.raises(IdentityError):
        r.register(bad)
    with pytest.raises(IdentityError, match="signature"):
        r.verify(bad.sign("run", 0, {}, {}))
    # Mutated self-signed claims are not accepted.
    c = Agent("fake", "owner-b", "reader").card()
    c["owner"] = "owner-a"
    with pytest.raises(IdentityError):
        r.register(c)


@pytest.mark.parametrize("field,value", [
    ("output", {"x": 9}), ("input", "tampered"), ("job_id", "different"),
    ("step", 2), ("role", "settler"), ("recipient", "another"),
    ("input_hash", "00"), ("signature", "00"), ("nonce", "changed")
])
def test_tampering(field, value):
    a, r = setup_identity()
    e = a.sign("run", 0, {"x": 1}, {"y": 2}, recipient="next")
    patched = copy.deepcopy(e)
    patched[field] = value
    with pytest.raises(IdentityError):
        r.verify(patched)
    assert r.verify(e)


def test_context_binding_not_consumed_on_failure():
    a, r = setup_identity()
    e = a.sign("run", 0, {"x": 1}, {"y": 2}, kind="witness", recipient="next")
    for kwargs in [
        {"job_id": "different"}, {"step": 1}, {"input_data": {"x": 2}},
        {"kind": "work"}, {"recipient": "bad"}, {"role": "bad"}, {"agent_id": "bad"}
    ]:
        with pytest.raises(IdentityError):
            r.verify(e, **kwargs)
    assert r.verify(e, kind="witness")


def test_registry_does_not_expose_mutable_binding():
    a, r = setup_identity()
    got = r.get(a.id)
    got["owner"] = "changed"
    r.cards[a.id]["role"] = "changed"
    assert r.get(a.id)["owner"] == a.owner
    assert r.get(a.id)["role"] == a.role


def test_permission_restriction_same_key_unregistered():
    a = Agent("a", "owner", "reader", ("work",))
    r = Registry()
    r.register(a)
    with pytest.raises(IdentityError):
        a.sign("run", 0, {}, {}, kind="witness")
    # Private-key holder cannot exceed registered permissions.
    a.permissions = ("work", "witness")
    with pytest.raises(IdentityError, match="permission"):
        r.verify(a.sign("run", 0, {}, {}, kind="witness"))
    with pytest.raises(IdentityError):
        r.verify(Agent("unregistered", "owner", "reader").sign("run", 0, {}, {}))


def test_same_key_under_another_card_rejected():
    a, r = setup_identity()
    clone = Agent("clone", "owner-b", "reader", private_key=a._private_key)
    with pytest.raises(IdentityError, match="Public key"):
        r.register(clone)

