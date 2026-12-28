"""Judge live practice: append a signed format role, then tune trust in isolation.
Run: python -m jhalar.extension_demo
The core is deliberately a 3-role workflow; this is a separate linked extension,
not a claim that its verifier already accepts arbitrary pipeline graphs.
"""
from decimal import Decimal
import json
import random
from .identity import Agent, digest
from .fixtures import DEMO_CHAT
from .network import Network
from . import network as policy

def format_a(data):
    return {"lines":[f"{e['from']} -> {e['to']} : INR {Decimal(e['amount'])/100:.2f}" for e in data["transfers"]]}

def format_b(data):
    lines=[]
    for e in reversed(data["transfers"]):
        whole,cents=divmod(e["amount"],100)
        lines.append("{} -> {} : INR {}.{:02d}".format(e["from"],e["to"],whole,cents))
    return {"lines":lines}

def format_c(data):
    lines=[]
    for item in sorted(data["transfers"],key=lambda e:e["to"]):
        digits=str(item["amount"]).zfill(3)
        lines.append(item["from"]+" -> "+item["to"]+" : INR "+digits[:-2]+"."+digits[-2:])
    return {"lines":lines}

def semantic(output):
    return tuple(sorted(output["lines"]))

def fourth_role():
    net=Network(seed=42)
    base=net.run(DEMO_CHAT,force_inspect=True)
    assert base["diagnosis"]["status"]=="cleared"
    # Verify the historical original chain on the same registry; verify
    # exact signed handoffs before accepting the linked input.
    data={"chat":DEMO_CHAT}
    for step in base["steps"]:
        env=step["envelope"]
        net.registry.verify(env,job_id=base["job_id"],step=step["role"],
                            input_data=data,agent_id=step["worker"],
                            kind="work",consume=False)
        data=env["output"]
    assert data=={"transfers":base["final_transfers"]}
    extension_input={"parent_job":base["job_id"],
                     "parent_receipt_hash":digest(base["steps"][-1]["envelope"]),
                     "transfers":data["transfers"]}
    # Provision three new owners for a fourth skill; independent owners and
    # separate permissions use exactly the same registry implementation.
    workers=[Agent(f"format-{i}",f"new-owner-{i}","format") for i in range(3)]
    for a in workers:net.registry.register(a)
    fns={a.id:f for a,f in zip(workers,(format_a,format_b,format_c))}
    eligible=[a for a in workers if a.role=="format" and "work" in a.permissions
              and a.owner!=base["steps"][-1]["owner"]]
    rng=random.Random(18)
    worker=rng.choice(eligible)
    witnesses=[a for a in workers if a.owner!=worker.owner and "witness" in a.permissions]
    assert len({a.owner for a in witnesses})==2
    job_id=base["job_id"]+"-format"
    faulty=fns[worker.id](extension_input)
    # Judge changes the displayed digits, not the underlying signed input.
    faulty["lines"][0]=faulty["lines"][0].split(": INR")[0]+": INR 0.01"
    env=worker.sign(job_id,"format",extension_input,faulty,recipient="requester")
    net.registry.verify(env,job_id=job_id,step="format",input_data=extension_input,
                        kind="work",recipient="requester",agent_id=worker.id)
    repeats=[]
    for a in witnesses:
        correct=fns[a.id](env["input"])
        receipt=a.sign(job_id,"format",env["input"],correct,kind="witness",recipient=worker.id)
        net.registry.verify(receipt,job_id=job_id,step="format",input_data=env["input"],
                            kind="witness",recipient=worker.id,agent_id=a.id)
        repeats.append(receipt)
    assert all(e["input_hash"]==env["input_hash"] for e in repeats)
    if semantic(repeats[0]["output"])==semantic(repeats[1]["output"])!=semantic(faulty):
        winner=witnesses[0]
        corrected=winner.sign(job_id+"-repair","format",env["input"],repeats[0]["output"],recipient="requester")
        net.registry.verify(corrected,job_id=job_id+"-repair",step="format",
                            input_data=env["input"],kind="work",agent_id=winner.id,recipient="requester")
        return {"role":"format","faulty":worker.id,"verdict":"fault","witnesses":[a.id for a in witnesses],
                "same_signed_input":True,"corrected_lines":corrected["output"]["lines"],
                "linked_parent":True}
    return {"role":"format","verdict":"disputed","same_signed_input":True}

def tune_policy():
    def trial():
        job=Network(seed=42).run(DEMO_CHAT,sabotage_role="calculator",force_inspect=True)
        step=next(s for s in job["steps"] if s["role"]=="calculator")
        assert step["status"]=="fault"
        return step["trust_after"]-step["trust_before"]
    old_policy=(policy.REWARD,policy.PENALTY)
    old=trial()
    try:
        policy.REWARD,policy.PENALTY=2,12
        new=trial()
    finally:
        policy.REWARD,policy.PENALTY=old_policy
    return {"old_fault_delta":old,"new_fault_delta":new,"policy_restored":(policy.REWARD,policy.PENALTY)==old_policy}

if __name__=="__main__":
    print(json.dumps({"fourth_role":fourth_role(),"trust_policy":tune_policy()},indent=2))

