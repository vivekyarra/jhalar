"""Small, targeted red-team regressions generated from actual protocol faults."""
import json
import threading
import urllib.request
import urllib.error

import pytest

from jhalar.fixtures import DEMO_CHAT
from jhalar.network import Network
from jhalar.server import make_server
from jhalar.verify import verify_bundle


def test_transient_inspect_failure_does_not_double_count_trust(monkeypatch):
    network=Network(42)
    pending=network.run(DEMO_CHAT,defer_inspect=True)
    first=pending["steps"][0]["worker"]
    job_id=pending["job_id"]
    original=network._execute
    def transient(agent,data):
        if agent.role=="calculator":
            raise RuntimeError("injected transient transport outage")
        return original(agent,data)

    monkeypatch.setattr(network,"_execute",transient)
    with pytest.raises(RuntimeError):
        network.inspect(job_id)
    assert network.trust[first]==0 and network.checked[first]==0
    monkeypatch.setattr(network,"_execute",original)
    job=network.inspect(job_id)
    assert network.trust[first]==1 and network.checked[first]==1
    assert len(job["steps"][0]["witnesses"])==4
    assert verify_bundle(network.export(job_id))["valid"]
    snapshot=network.snapshot()
    assert network.inspect(job_id)==job
    assert network.snapshot()==snapshot


def test_expense_like_unsupported_verb_cannot_be_green_empty():
    network=Network(42)
    result=network.run("Asha bought 1200 for dinner, split Asha Ravi Meena")
    assert result["diagnosis"]["status"] != "cleared"
    assert not result["final_transfers"]


def test_known_three_liar_limit_signed_repair_not_correctness():
    n=Network(42)
    result=n.run(DEMO_CHAT,sabotage_role="calculator",sabotage_kind="frame",liars=3)
    # This attack intentionally succeeds when three of four witnesses lie together.
    # The network authenticates its receipts, not correctness against an oracle.
    assert result["diagnosis"]["status"]=="fault"
    assert result["final_transfers"]!=result["original_transfers"]
    proof=verify_bundle(n.export(result["job_id"]))
    assert proof["valid"] and "not completeness or correctness" in proof["claim"]


def test_http_rejects_duplicate_json_keys():
    server=make_server(port=0,quiet=True)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        port=server.server_address[1]
        body=b'{"chat":"Asha paid 1 split Asha Ravi","chat":"Asha paid 2 split Asha Ravi"}'
        req=urllib.request.Request(f"http://127.0.0.1:{port}/api/run",data=body,headers={"Content-Type":"application/json"})
        with pytest.raises(urllib.error.HTTPError) as info:
            urllib.request.urlopen(req,timeout=5)
        assert info.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

