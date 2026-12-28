"""People can stop one agent, or everything, at any time."""
import threading
import time

import pytest

from jhalar.attacks import run_attack
from jhalar.fixtures import DEMO_CHAT
from jhalar.network import Network


def test_stop_everything_halts_a_running_job_midway():
    net = Network(seed=1)
    net.pace_seconds = 0.3
    before = dict(net.trust)
    box = {}
    worker = threading.Thread(target=lambda: box.update(job=net.run(DEMO_CHAT)))
    worker.start()
    time.sleep(0.75)
    net.stop()
    worker.join(2)
    job = box["job"]
    assert job["diagnosis"]["status"] == "stopped"
    assert 0 < len(job["steps"]) < 3
    assert job["final_transfers"] == [] and net.trust == before


def test_nothing_runs_until_resumed():
    net = Network(seed=2)
    net.stop()
    assert net.run(DEMO_CHAT)["steps"] == []
    net.resume()
    assert net.run(DEMO_CHAT)["diagnosis"]["status"] == "cleared"


def test_a_stopped_agent_is_never_hired_or_asked_to_witness():
    net = Network(seed=3)
    net.stop("calculator-cedar")
    for _ in range(25):
        job = net.run(DEMO_CHAT)
        used = [s["worker"] for s in job["steps"]] + [w["agent"] for s in job["steps"] for w in s["witnesses"]]
        assert "calculator-cedar" not in used
    net.resume("calculator-cedar")
    assert not net.control()["stopped_agents"]


def test_stop_during_a_check_changes_no_trust_and_can_be_repeated():
    net = Network(seed=4)
    job = net.run(DEMO_CHAT, sabotage_role="calculator", defer_inspect=True)
    before = dict(net.trust)
    net.stop()
    with pytest.raises(ValueError, match="stopped"):
        net.inspect(job["job_id"])
    assert net.trust == before
    net.resume()
    assert net.inspect(job["job_id"])["diagnosis"]["guilty_role"] == "calculator"


def test_unknown_agent_cannot_be_stopped():
    with pytest.raises(ValueError):
        Network(seed=5).stop("nobody")


def test_every_attack_reports_the_bad_agents_reputation():
    imp, rev, bad, frame = (run_attack(n) for n in ("impersonation", "fake-reviews", "bad-work", "framing"))
    assert imp["passed"] and imp["report"]["reputation_after"] == 0
    assert rev["report"]["reputation_before"] == rev["report"]["reputation_after"]
    for role in ("reader", "calculator", "settler"):
        r = bad["checks"][role]["report"]
        assert r["reputation_after"] < r["reputation_before"]
    assert "FOOLED" not in frame["report"]["two_liars"]["how_the_network_responded"]
    assert "FOOLED" in frame["report"]["three_liars"]["how_the_network_responded"]
