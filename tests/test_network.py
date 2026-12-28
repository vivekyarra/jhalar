import pytest
from jhalar.network import Network
from jhalar.fixtures import DEMO_CHAT
from jhalar.identity import Agent, IdentityError


def test_clean_check_and_deferral_are_exact_once():
    n=Network(12)
    initial=n.run(DEMO_CHAT,defer_inspect=True)
    assert initial["diagnosis"]["status"]=="pending"
    assert not any(n.trust.values())
    edited=initial["steps"][0]["envelope"]["input"]; edited["chat"]="tampered by client copy"
    audited=n.inspect(initial["job_id"])
    assert audited["job_id"]==initial["job_id"]
    assert audited["original_transfers"]==initial["original_transfers"]
    assert audited["diagnosis"]["status"]=="cleared"
    assert sum(n.trust.values())==3
    for i,step in enumerate(audited["steps"]):
        assert len(step["witnesses"])==4
        assert len({step["owner"],*(w["owner"] for w in step["witnesses"])})==5
        assert all(w["input_digest"]==step["evidence"]["input_digest"] for w in step["witnesses"])
        if i: assert step["input"]==audited["steps"][i-1]["output"]
    assert n.inspect(initial["job_id"])==audited
    assert sum(n.trust.values())==3


@pytest.mark.parametrize("role,kind",[("reader","skip"),("calculator","move"),("settler","reverse")])
def test_each_role_fault_is_located_and_repaired(role,kind):
    n=Network(7)
    clean=n.run(DEMO_CHAT)
    j=n.run(DEMO_CHAT,role,kind)
    assert j["diagnosis"]["guilty_role"]==role
    assert j["diagnosis"]["status"]=="fault"
    assert j["corrected"]
    assert j["final_transfers"]==clean["final_transfers"]
    worker=next(s for s in j["steps"] if s["role"]==role)
    assert worker["trust_after"]==worker["trust_before"]-8
    assert j["repair_steps"][0]["role"]==role
    assert [s["status"] for s in j["steps"]].count("fault")==1


def test_framing_needs_three_liars_in_a_full_check():
    for liars,status in ((1,"cleared"),(2,"disputed"),(3,"fault")):
        n=Network(3)
        j=n.run(DEMO_CHAT,"calculator","frame",liars)
        step=j["steps"][1]
        assert j["diagnosis"]["status"]==status
        if liars<3:
            assert step["trust_after"]>=step["trust_before"] and j["diagnosis"]["guilty_role"] is None
            assert j["final_transfers"]==j["original_transfers"]
        else:                                   # our known limit
            assert step["trust_after"]==step["trust_before"]-8


def test_the_cheaper_two_witness_check_is_fooled_by_two_liars():
    j=Network(3).run(DEMO_CHAT,"calculator","frame",2,defense=False)
    assert j["diagnosis"]["guilty_role"]=="calculator"


def test_a_bad_agent_is_caught_even_with_an_accomplice_and_reviews_do_nothing():
    n=Network(44)
    good=Network(44).run(DEMO_CHAT)["final_transfers"]
    j=n.run(DEMO_CHAT,"calculator","accomplice")
    assert j["diagnosis"]["status"]=="fault" and j["diagnosis"]["guilty_role"]=="calculator"
    assert j["corrected"] and j["final_transfers"]==good
    before=n.snapshot()
    for i in range(20):
        n.registry.register(Agent("fake-"+str(i),"fake-"+str(i),"reader"))
    for i in range(20):
        with pytest.raises(ValueError): n.submit_review("fake-"+str(i),"reader-aster",5)
    assert n.snapshot()==before


def test_repeating_the_same_job_earns_nothing_more():
    n=Network(6)
    for _ in range(40): n.run(DEMO_CHAT)
    assert max(n.trust.values())<=1


def test_an_agent_that_says_it_cannot_read_is_replaced_but_not_punished(monkeypatch):
    n=Network(8)
    initial=n.run(DEMO_CHAT,defer_inspect=True)          # find who is hired first with this seed
    first=initial["steps"][0]["worker"]
    m=Network(8); original=m._execute
    monkeypatch.setattr(m,"_execute",lambda a,d:{"error":"cannot read"} if a.id==first else original(a,d))
    j=m.run(DEMO_CHAT)
    assert j["diagnosis"]["status"]=="replaced" and j["corrected"]
    assert m.trust[first]==0 and j["final_transfers"]==initial["original_transfers"]


def test_two_agents_making_the_same_objection_stop_an_answer_from_passing():
    """No checker knows the answer, so a repeated objection is enough to withhold it."""
    j=Network(3).run(DEMO_CHAT,"calculator","frame",2)
    assert j["steps"][1]["status"]=="disputed"


def test_signed_history_corruption_refused():
    n=Network(1)
    initial=n.run(DEMO_CHAT,defer_inspect=True)
    n.jobs[initial["job_id"]]["envelopes"][0]["output"]["payments"][0]["amount"]+=1
    with pytest.raises(IdentityError):n.inspect(initial["job_id"])
    assert not any(n.trust.values())


def test_unchecked_trusted_work_earns_nothing():
    n=Network(22)
    for aid in n.trust:n.trust[aid]=5
    j=n.run(DEMO_CHAT,force_inspect=False)
    for s in j["steps"]:
        if s["status"]=="not_checked":assert s["trust_before"]==s["trust_after"]




def test_export_verified_chain_and_witness_recipient():
    from jhalar.verify import verify_bundle
    n=Network(21)
    out=n.run(DEMO_CHAT,"reader","skip")
    bundle=n.export(out["job_id"])
    receipt=verify_bundle(bundle)
    assert receipt["valid"] and receipt["checked_chains"]==2
    assert receipt["checked_chain_links"]==4 and receipt["checked_witness_links"]==12
    assert not receipt["unlinked_work"] and not receipt["unlinked_witnesses"]
    for s in out["steps"]:
        assert all(w["envelope"]["recipient"]==s["worker"] for w in s["witnesses"])


def test_abstention_is_signed_and_blocks_dependents(monkeypatch):
    from jhalar import domain
    original=domain.run_agent
    def bad(role, variant, payload):
        if role=="reader": raise ValueError("unsupported chat")
        return original(role,variant,payload)
    monkeypatch.setattr(domain,"run_agent",bad)
    n=Network(8)
    out=n.run("unsupported")
    assert out["diagnosis"]["status"]=="disputed"
    assert "error" in out["steps"][0]["envelope"]["output"]
    assert all(s["evidence"]["blocked_by_upstream"] for s in out["steps"][1:])
    assert not any(n.trust.values())




def test_retry_audit_is_transactional(monkeypatch):
    from jhalar.verify import verify_bundle
    n=Network(99)
    initial=n.run(DEMO_CHAT,defer_inspect=True)
    original=n._execute
    def crash(agent,data):
        if agent.role=="calculator":raise RuntimeError("injected interruption")
        return original(agent,data)
    monkeypatch.setattr(n,"_execute",crash)
    with pytest.raises(RuntimeError):n.inspect(initial["job_id"])
    assert not any(n.trust.values()) and not any(n.checked.values())
    assert all(not s["witnesses"] for s in n.jobs[initial["job_id"]]["job"]["steps"])
    monkeypatch.setattr(n,"_execute",original)
    result=n.inspect(initial["job_id"])
    assert sum(n.trust.values())==3
    assert all(len(s["witnesses"])==4 for s in result["steps"])
    assert verify_bundle(n.export(initial["job_id"]))["valid"]


def test_failed_repair_never_claims_valid_settlement(monkeypatch):
    n=Network(4)
    initial=n.run(DEMO_CHAT,"reader","skip",defer_inspect=True)
    original=n._execute
    calc_calls=0
    def repair_failure(agent,data):
        nonlocal calc_calls
        if agent.role=="calculator":
            calc_calls+=1
            if calc_calls>2:return {"error":"injected repair failure"}
        return original(agent,data)
    monkeypatch.setattr(n,"_execute",repair_failure)
    out=n.inspect(initial["job_id"])
    assert out["diagnosis"]["status"]=="fault"
    assert out["repair_attempted"] and not out["corrected"]
    assert out["output_status"]=="no_settlement"
    assert out["final_transfers"]==[]


def test_balanced_empty_and_abstention_differ(monkeypatch):
    from jhalar import domain
    n=Network(99)
    good=n.run("Asha paid 100 for tea, split Asha")
    assert good["output_status"]=="structurally_valid" and good["final_transfers"]==[]
    original=domain.run_agent
    def unavailable(role,variant,payload):
        if role=="reader":raise OSError("provider unavailable")
        return original(role,variant,payload)
    monkeypatch.setattr(domain,"run_agent",unavailable)
    bad=n.run(DEMO_CHAT)
    assert bad["output_status"]=="no_settlement" and bad["final_transfers"]==[]

