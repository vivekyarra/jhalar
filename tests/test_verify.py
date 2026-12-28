import copy
import json
import subprocess
import sys
import pytest
from jhalar.identity import Agent, IdentityError
from jhalar.verify import make_bundle, verify_bundle, load_bundle


def fixture():
    a = Agent("reader-a", "owner-1", "reader")
    b = Agent("calc-b", "owner-2", "calculator")
    c = Agent("settle-c", "owner-3", "settler")
    d = Agent("reader-d", "owner-4", "reader")
    e = Agent("reader-e", "owner-5", "reader")
    first = a.sign("trip", 0, "chat", ["paid"], recipient=b.id)
    second = b.sign("trip", 1, ["paid"], {"balance": 123}, recipient=c.id)
    third = c.sign("trip", 2, {"balance": 123}, {"payment": 123})
    w1 = d.sign("trip", 0, "chat", ["paid"], "witness", recipient=a.id)
    w2 = e.sign("trip", 0, "chat", ["paid"], "witness", recipient=a.id)
    bundle = make_bundle(
        [x.card() for x in (a,b,c,d,e)], [first,second,third,w1,w2],
        chains=[{"job_id":"trip","indices":[0,1,2]}],
        witness_links=[{"worker":0,"witnesses":[3,4]}],
    )
    return bundle, (a,b,c,d,e)


def test_standalone_fresh_process(tmp_path):
    bundle, agents = fixture()
    artifact = tmp_path / "audit.json"
    artifact.write_text(json.dumps(bundle), encoding="utf-8")
    result = subprocess.run([sys.executable,"-m","jhalar.verify",str(artifact)], capture_output=True,text=True)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["valid"] and report["receipts"] == 5
    assert report["checked_chain_links"] == 2 and report["checked_witness_links"] == 2


def test_pin_keys():
    bundle, agents = fixture()
    pins = {a.id:a.public_key for a in agents}
    assert verify_bundle(bundle,pinned_keys=pins)["keys_pinned"]
    pins[agents[0].id] = agents[1].public_key
    with pytest.raises(IdentityError, match="Unpinned"):
        verify_bundle(bundle,pinned_keys=pins)


def test_duplicate_receipt_and_tampering():
    bundle, _ = fixture()
    bad = copy.deepcopy(bundle)
    bad["envelopes"].append(bad["envelopes"][0])
    with pytest.raises(IdentityError,match="Replay"):
        verify_bundle(bad)
    bad = copy.deepcopy(bundle)
    bad["envelopes"][0]["output"] = ["tampered"]
    with pytest.raises(IdentityError,match="signature"):
        verify_bundle(bad)


@pytest.mark.parametrize("field,value,match",[
    ("input","wrong","hash mismatch"),("recipient","not-next","recipient mismatch"),
    ("step",9,"Noncontiguous"),("job_id","alien","job mismatch"),
])
def test_authentic_but_invalid_chain(field,value,match):
    bundle,(a,b,c,d,e) = fixture()
    if field=="recipient":
        bundle["envelopes"][0] = a.sign("trip",0,"chat",["paid"],recipient=value)
    else:
        kwargs={"job_id":"trip","step":1,"input_data":["paid"],"output_data":{"balance":123},"recipient":c.id}
        kwargs[{"input":"input_data"}.get(field,field)]=value
        bundle["envelopes"][1] = b.sign(**kwargs)
    with pytest.raises(IdentityError,match=match):
        verify_bundle(bundle)


@pytest.mark.parametrize("field,value,match",[
    ("owner","owner-1","owner not independent"),("role","calculator","role mismatch"),
    ("recipient","bad","recipient mismatch"),("input","wrong","input_hash mismatch"),
])
def test_witness_constraints(field,value,match):
    bundle,(a,b,c,d,e) = fixture()
    owner = value if field=="owner" else d.owner
    role = value if field=="role" else d.role
    altered = Agent("replacement",owner,role)
    bundle["cards"][3] = altered.card()
    bundle["envelopes"][3]=altered.sign("trip",0,value if field=="input" else "chat",["paid"],"witness",
                                       recipient=value if field=="recipient" else a.id)
    with pytest.raises(IdentityError,match=match):
        verify_bundle(bundle)


def test_unlinked_is_not_claimed_complete():
    bundle, _ = fixture()
    del bundle["chains"]
    del bundle["witness_links"]
    report=verify_bundle(bundle)
    assert report["unlinked_work"]==3 and report["unlinked_witnesses"]==2


def test_strict_json_duplicate_keys(tmp_path):
    p=tmp_path/"bad.json"
    p.write_text('{"schema":"a","schema":"b"}',encoding="utf-8")
    with pytest.raises(IdentityError,match="Duplicate"):
        load_bundle(p)


def test_repaired_chain_and_cross_job_root():
    from jhalar.verify import bundle_from_job
    bundle,(a,b,c,d,e)=fixture()
    # Model a complete root->suffix repair: calculator gets original input.
    original=[{"envelope":bundle["envelopes"][i],"witnesses":[]} for i in range(3)]
    original[0]["witnesses"]=[{"envelope":x} for x in bundle["envelopes"][3:]]
    fixed=b.sign("trip-repair",1,["paid"],{"balance":87},recipient=c.id)
    next_=c.sign("trip-repair",2,{"balance":87},{"payment":87})
    job={"job_id":"trip","steps":original,"repair_steps":[{"envelope":fixed},{"envelope":next_}]}
    out=bundle_from_job(bundle["cards"],job)
    report=verify_bundle(out)
    assert report["checked_chain_links"]==3
    assert report["checked_repair_links"]==1
    assert report["checked_witness_links"]==2
    index=out["repair_links"][0]["repair"]
    out["envelopes"][index]=b.sign("trip-repair",1,["tampered"],{"balance":87},recipient=c.id)
    with pytest.raises(IdentityError,match="Repair input_hash mismatch"):
        verify_bundle(out)


def test_network_export_end_to_end():
    from jhalar.network import Network
    from jhalar.fixtures import DEMO_CHAT
    network=Network(42)
    result=network.run(DEMO_CHAT,sabotage_role="calculator",sabotage_kind="move")
    assert result["diagnosis"]["guilty_role"]=="calculator" and result["corrected"]
    artifact=network.export(result["job_id"])
    report=verify_bundle(artifact)
    assert report["valid"] and report["checked_chains"]==2
    assert report["checked_repair_links"]==1 and report["checked_witness_links"]>=6
    assert report["unlinked_work"]==report["unlinked_witnesses"]==0

