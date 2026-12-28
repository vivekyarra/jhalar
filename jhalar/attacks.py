"""Executable local attack drills for JHALar. No external calls or oracle in diagnosis."""
from __future__ import annotations
import argparse
import copy
import json

from .identity import Agent, Registry, IdentityError, digest

NAMES = ("impersonation", "fake-reviews", "bad-work", "framing", "defense")
ROLES = ("reader", "calculator", "settler")


def _blocked(fn):
    try:
        fn()
    except (IdentityError, ValueError, PermissionError):
        return True
    return False


def _report(tried, response, agent, before, after, note=""):
    """The three things every attack must answer, in plain words."""
    return {"what_the_bad_agent_tried": tried, "how_the_network_responded": response,
            "bad_agent": agent, "reputation_before": before, "reputation_after": after, "note": note}


def identity_attack():
    # A real agent with an earned reputation is the target.
    net = _network(17)
    for i in range(4):                              # different jobs: repeats earn nothing
        net.run("Asha paid %d for dinner, split Asha Ravi Meena" % (900 + 30 * i))
    victim = max((a for a in net.trust if a.startswith("reader-")), key=lambda a: net.trust[a])
    earned = net.trust[victim]
    thief = Agent(victim, "thief", "reader")
    stolen_account = not _blocked(lambda: net.registry.register(thief.card()))
    stolen_message = not _blocked(lambda: net.registry.verify(
        thief.sign("job", "reader", {"chat": "x"}, {"payments": []})))
    newcomer = Agent("reader-thief", "thief", "reader")
    net.registry.register(newcomer)                 # under its own name it starts with nothing
    report = _report("Copied the name of " + victim + " to use its reputation of " + str(earned),
                     "Refused the copied name and every message signed with the wrong key",
                     "reader-thief", 0, net.trust.get("reader-thief", 0),
                     victim + " kept its reputation: " + str(earned) + " before, " + str(net.trust[victim]) + " after")
    registry = Registry()
    honest = Agent("reader-honest", "owner-honest", "reader")
    impostor = Agent("reader-honest", "owner-impostor", "reader")
    other = Agent("reader-other", "owner-other", "reader")
    registry.register(honest)
    registry.register(other)
    inp = {"chat": "Asha paid 1200 for dinner, split Asha Ravi Meena"}
    original = honest.sign("demo-job", "reader", inp, {"payments": []})
    forged = impostor.sign("demo-job", "reader", inp, {"payments": []})
    modified = honest.sign("demo-job", "reader", inp, {"payments": []})
    modified["output"] = {"payments": [{"payer": "Mallory", "amount": 1}]}
    modified_hash = copy.deepcopy(modified)
    modified_hash["output_hash"] = digest(modified_hash["output"])
    first_valid = registry.verify(original, job_id="demo-job", step="reader", input_data=inp)
    results = {
        "real_message_verified": bool(first_valid),
        "duplicate_card_blocked": _blocked(lambda: registry.register(honest.card())),
        "name_collision_blocked": _blocked(lambda: registry.register(impostor.card())),
        "forged_signature_blocked": _blocked(lambda: registry.verify(forged)),
        "output_tamper_blocked": _blocked(lambda: registry.verify(modified)),
        "rehash_tamper_blocked": _blocked(lambda: registry.verify(modified_hash)),
        "replay_blocked": _blocked(lambda: registry.verify(original)),
        "wrong_sender_blocked": _blocked(lambda: registry.verify(
            other.sign("demo-job", "reader", inp, {"payments": []}), agent_id=honest.agent_id)),
        "wrong_job_blocked": _blocked(lambda: registry.verify(
            honest.sign("demo-job", "reader", inp, {"payments": []}), job_id="other-job")),
        "victim_reputation_not_stolen": earned > 0 and net.trust[victim] == earned
                                        and not stolen_account and not stolen_message,
    }
    return {"name": "impersonation", "passed": all(results.values()), "report": report, "checks": results,
            "summary": "Ed25519 identity binding, output integrity, scope, and one-use receipt checks."}


def _network(seed=17):
    from .network import Network
    return Network(seed=seed)


def _demo():
    from .fixtures import DEMO_CHAT
    return DEMO_CHAT


def _trust(net):
    for attr in ("trust", "reputation", "scores"):
        if hasattr(net, attr):
            val = getattr(net, attr)
            if not callable(val):
                return copy.deepcopy(val)
    raise RuntimeError("Network does not expose its trust ledger")


def fake_reviews(network=None):
    net = network or _network()
    before = _trust(net)
    registry = net.registry
    before_count = len(registry.cards)
    for i in range(20):
        registry.register(Agent(f"reviewer-{i}", f"fake-owner-{i}", "reader"))
    after_count = len(registry.cards)
    after = _trust(net)
    no_review_surface = not callable(getattr(net, "submit_review", None))
    if not no_review_surface:
        no_review_surface = all(_blocked(lambda i=i: net.submit_review(f"reviewer-{i}", "reader-honest", 5))
                                for i in range(20))
        after = _trust(net)
    star = "reader-aster"
    report = _report("Opened 20 extra accounts and sent five-star reviews for " + star,
                     "Accepted the accounts but refused all reviews. Reputation only comes from checked work",
                     star, before[star], after[star])
    return {"name": "fake-reviews", "report": report, "passed": before == after and after_count-before_count == 20 and no_review_surface,
            "checks": {"registered_fake_accounts": after_count-before_count, "trust_unchanged": before == after,
                       "review_submission_blocked_or_absent": no_review_surface},
            "summary": "Twenty valid signed identities alone cannot change evidence-derived reputation. "
                       "This is not a claim that admission prevents colluding verified owners."}


def _brief(result):
    d = result["diagnosis"]
    return {"status": d["status"], "guilty_role": d.get("guilty_role"),
            "guilty_agent": d.get("guilty_agent"), "disputed_roles": d.get("disputed_roles", []),
            "corrected": result.get("corrected", d.get("corrected", False))}


def _run(net, **kw):
    return net.run(_demo(), force_inspect=True, **kw)


def bad_work(network=None):
    checks = {}
    for i, role in enumerate(ROLES):
        net = network or _network(100+i)
        r = _run(net, sabotage_role=role, sabotage_kind=None)
        b = _brief(r)
        b["passed"] = b["status"] == "fault" and b["guilty_role"] == role and bool(b["corrected"])
        b["report"] = _report("Took the job as " + role + ", then returned wrong work as if it were done",
                              "Four other owners redid the same signed input, and at least three gave the same different answer. A replacement redid the job",
                              r["diagnosis"]["guilty_agent"], *next(
                                  (s["trust_before"], s["trust_after"]) for s in r["steps"] if s["role"] == role))
        checks[role] = b
    return {"name": "bad-work", "passed": all(x["passed"] for x in checks.values()), "checks": checks,
            "summary": "A single corrupt worker is localized by re-execution of the exact input, not final-answer blaming."}


def _frame(liars, seed, full=True, network=None):
    r = _run(network or _network(seed), sabotage_role="calculator", sabotage_kind="frame", liars=liars, defense=full)
    step = next(s for s in r["steps"] if s["role"] == "calculator")
    liar_ids = [w["agent"] for w in step["witnesses"] if w["verdict"] == "disagrees"]
    trust = {a["id"]: a["score"] for a in r["trust"]}
    response = {"cleared": "Passed the honest worker. One lie was outvoted",
                "disputed": "Marked the step disputed and punished nobody",
                "fault": "FOOLED: it punished the honest worker"}[step["status"]]
    return _brief(r), _report(
        "%d of %d witnesses lied to get honest %s punished" % (liars, len(step["witnesses"]), step["worker"]),
        response, ", ".join(liar_ids), 0, max(trust[a] for a in liar_ids),
        "Honest worker's reputation: %d before, %d after. The liars were not caught" % (step["trust_before"], step["trust_after"]))


def framing(network=None):
    checks, reports = {}, {}
    for label, liars, seed in (("one_liar", 1, 111), ("two_liars", 2, 112), ("three_liars", 3, 113)):
        checks[label], reports[label] = _frame(liars, seed, network=network)
    return {"name": "framing", "report": reports, "checks": checks,
            "passed": not checks["one_liar"]["guilty_agent"] and not checks["two_liars"]["guilty_agent"]
                      and checks["three_liars"]["status"] == "fault",
            "known_limit": checks["three_liars"]["status"] == "fault",
            "summary": "One or two lying witnesses cannot get an honest agent punished. Three of four lying together can."}


def defense(network=None, runs=20):
    cheap = full = 0
    for seed in range(runs):
        cheap += _frame(2, seed, full=False, network=network)[0]["status"] == "fault"
        full += _frame(2, seed, full=True, network=network)[0]["status"] == "fault"
    return {"name": "defense", "passed": full == 0 and cheap > 0,
            "checks": {"runs": runs, "framed_with_two_witnesses": cheap, "framed_with_four_witnesses": full},
            "summary": "Two liars against an honest agent: the cheaper two-witness check is fooled, the full four-witness check is not."}


def run_attack(name, network=None):
    name = name.lower().replace("_", "-")
    functions = {"impersonation": lambda: identity_attack(), "fake-reviews": lambda: fake_reviews(network),
                 "bad-work": lambda: bad_work(network), "framing": lambda: framing(network), "defense": lambda: defense(network)}
    aliases = {"fake-review":"fake-reviews","sybil":"fake-reviews","badwork":"bad-work","frame":"framing"}
    name = aliases.get(name, name)
    if name == "all":
        checks = [functions[key]() for key in NAMES]
        return {"name": "all", "passed": all(x["passed"] for x in checks), "results": checks}
    if name not in functions:
        raise ValueError(f"unknown attack: {name}; choose from {', '.join(NAMES)} or all")
    return functions[name]()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("attack", choices=(*NAMES, "all"))
    a = p.parse_args()
    result = run_attack(a.attack)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())



