"""Actual loopback HTTP contract (no mocked engine)."""
import json
import threading
import urllib.request
import urllib.error
import pytest
from jhalar.server import make_server

@pytest.fixture
def base():
    server = make_server(port=0,quiet=True)
    t = threading.Thread(target=server.serve_forever,daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown(); server.server_close();t.join(2)

def request(base,path,data=None,headers=None):
    req = urllib.request.Request(base+path, data=None if data is None else json.dumps(data).encode(),
                                 headers={"Content-Type":"application/json",**(headers or {})})
    try:
        with urllib.request.urlopen(req,timeout=20) as response:
            return response.status,json.loads(response.read())
    except urllib.error.HTTPError as e:
        return e.code,json.loads(e.read())

def test_health_sample_and_roster(base):
    assert request(base,"/api/health")[1]["engine"] == "real"
    assert request(base,"/api/sample")[1]["chat"]
    agents = request(base,"/api/agents")[1]["agents"]
    assert len(agents) >= 9

def test_run_and_same_job_inspect(base):
    chat=request(base,"/api/sample")[1]["chat"]
    status, init=request(base,"/api/run",{"chat":chat,"sabotage_role":"calculator","sabotage_kind":"move","defer_inspect":True})
    assert status == 200,init
    status, audit=request(base,"/api/inspect",{"job_id":init["job_id"],"complain":True})
    assert status == 200,audit
    assert audit["job_id"] == init["job_id"]
    assert audit["original_transfers"] == init["original_transfers"]
    assert audit["diagnosis"]["guilty_role"] == "calculator"
    assert audit["corrected"]
    again=request(base,"/api/inspect",{"job_id":init["job_id"]})
    assert again[0] == 200 and again[1] == audit

def test_validation_and_cross_origin(base):
    assert request(base,"/api/run",{"chat":""})[0] == 400
    assert request(base,"/api/run",{"liars":True})[0] == 400
    assert request(base,"/api/run",{"liars":4})[0] == 400
    assert request(base,"/api/reset",{},{"Origin":"https://evil.test"})[0] == 403
    assert request(base,"/api/health",headers={"Host":"evil.test"})[0] == 403
    assert request(base,"/../README.md")[0] == 404


def test_stop_works_over_http_while_a_job_is_running(base):
    import time
    box={}
    t=threading.Thread(target=lambda:box.update(r=request(base,"/api/run",{"slow":True,"defer_inspect":True})))
    t.start();time.sleep(1.2)
    began=time.time()
    assert request(base,"/api/stop",{})[1]["all_stopped"] is True
    assert time.time()-began<0.5                      # the stop does not wait for the job
    t.join(3)
    assert box["r"][1]["diagnosis"]["status"]=="stopped"
    assert request(base,"/api/resume",{})[1]["all_stopped"] is False
    assert request(base,"/api/stop",{"agent_id":"nobody"})[0]==400
