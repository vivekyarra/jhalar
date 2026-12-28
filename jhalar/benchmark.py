"""Seeded, reproducible integration benchmark (synthetic chat; no model-quality claim)."""
from __future__ import annotations
import argparse
import hashlib
import os
import json
import math
import random
import time
from collections import Counter
from pathlib import Path
from .network import Network
from .fixtures import CASES
from .attacks import ROLES


def wilson(k, n):
    if not n:
        return None
    z = 1.959963984540054
    p = k/n
    d = 1+z*z/n
    center = (p+z*z/(2*n))/d
    radius = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return {"count":k, "n":n, "rate":p, "wilson95":[0.0 if k==0 else max(0,center-radius), 1.0 if k==n else min(1,center+radius)]}


def generated_case(rng, messy=False):
    # Build exact obligations directly from generated integer-paise expense facts.
    # The network receives only the rendered chat, never the oracle or generator state.
    pool = ["Asha", "Ravi", "Meena", "Isha", "Kabir", "Dev", "Neha", "Anil",
            "Sara", "Aman", "Riya", "Tara", "Om", "Zoya", "Arun", "Maya"]
    people = rng.sample(pool, rng.randint(3,6))
    n_expenses = rng.randint(2,5)
    lines = []
    expected = Counter()
    if messy:
        lines.append(rng.choice(["Hey team!", "Quick trip update", "Hello all!", "Thanks everyone!"]))
    for _ in range(n_expenses):
        payer = rng.choice(people)
        parts = rng.sample(people, rng.randint(2,len(people)))
        paise = rng.randint(15000,350000)
        # Independent oracle: distribute each paise remainder alphabetically.
        expected[payer] += paise
        quotient,remainder = divmod(paise,len(parts))
        for j,person in enumerate(sorted(parts)):
            expected[person] -= quotient + (j<remainder)
        rupees = f"{paise//100}.{paise%100:02d}"
        purpose = rng.choice(["dinner","hotel","taxi","snacks","tickets","coffee","train","museum"])
        if not messy:
            lines.append(f"{payer} paid {rupees} for {purpose}, split {' '.join(parts)}")
        else:
            verb = rng.choice(["paid","spent","covered"])
            currency = rng.choice(["Rs. ", "INR ", "", "Rs."])
            amount = f"{paise//100:,}.{paise%100:02d}"
            connective = rng.choice(["split","among","between"])
            roster = rng.choice([" ".join(parts), ", ".join(parts), " & ".join(parts), " and ".join(parts)])
            stamp = rng.choice(["", "[10:15] ", "[19:05] "])
            colon = rng.choice(["", ":"])
            lines.append(f"{stamp}{payer}{colon} {verb} {currency}{amount} for {purpose}; {connective} {roster}!")
    if messy:
        lines.append(rng.choice(["See you!", "Okay cool!", "Thank you!", "Good night!"]))
    chat = "\n".join(lines)
    return {"chat":chat, "balances":dict(expected), "participants":len(people), "expenses":n_expenses}


def final_balances(transfers):
    result = Counter()
    for row in transfers:
        if isinstance(row["amount"], bool) or not isinstance(row["amount"], int) or row["amount"] <= 0:
            raise ValueError("bad transfer amount")
        if row["from"] == row["to"]:
            raise ValueError("self-payment")
        result[row["from"]] -= row["amount"]
        result[row["to"]] += row["amount"]
    return {k:v for k,v in result.items() if v}


def evaluate(r, expected):
    return final_balances(r["final_transfers"]) == {k:v for k,v in expected.items() if v}


def benchmark(runs=20, seed=2026):
    if runs < 1:
        raise ValueError("runs must be positive")
    if os.getenv("JHALAR_LIVE") == "1":
        raise RuntimeError("Benchmark is offline only; disable JHALAR_LIVE")
    rng = random.Random(seed)
    stats = {label:Counter() for label in ("clean","single_fault","bad_worker_accomplice","one_framer", "two_framers_cheap_check","two_framers","three_framers","messy_clean","messy_fault")}
    cover = {k:Counter() for k in stats}
    hashes = {"exact":set(),"messy":set()}
    participant_counts = Counter()
    expense_counts = Counter()
    timings = []
    errors = []
    t0 = time.monotonic()
    for i in range(runs):
        case = generated_case(rng)
        role = ROLES[i % len(ROLES)]
        messy = generated_case(rng, messy=True)
        for kind_name, generated in (("exact",case),("messy",messy)):
            hashes[kind_name].add(hashlib.sha256(generated["chat"].encode()).hexdigest())
            participant_counts[f"{kind_name}:{generated['participants']}"] += 1
            expense_counts[f"{kind_name}:{generated['expenses']}"] += 1
        # Role-balanced deterministic rotation, independent of all outputs.
        modes = {"reader":("skip","move"), "calculator":("move",), "settler":("skip","move","reverse")}
        sabotage_mode = modes[role][(i//len(ROLES)) % len(modes[role])]
        specs = [
            ("clean",case,None,None,0,True),
            ("single_fault",case,role,sabotage_mode,0,True),
            ("bad_worker_accomplice",case,role,"accomplice",1,True),
            ("one_framer",case,role,"frame",1,True),
            ("two_framers_cheap_check",case,role,"frame",2,False),
            ("two_framers",case,role,"frame",2,True),
            ("three_framers",case,role,"frame",3,True),
            ("messy_clean",messy,None,None,0,True),
            ("messy_fault",messy,role,sabotage_mode,0,True)
        ]
        for label,x,sabotage,kind,liars,defense in specs:
            stat = stats[label]
            stat["n"] += 1
            cover[label][f"{sabotage or 'none'}:{kind or 'none'}"] += 1
            try:
                now=time.monotonic()
                r=Network(seed=seed+i).run(x["chat"], sabotage_role=sabotage,
                    sabotage_kind=kind,liars=liars,force_inspect=True,defense=defense)
                timings.append(time.monotonic()-now)
                d=r["diagnosis"]
                fault=d["status"]=="fault"
                disputed=d["status"]=="disputed"
                exact=evaluate(r,x["balances"])
                stat["correct_final"] += int(exact)
                stat["accusation"] += int(fault)
                stat["disputed"] += int(disputed)
                if label in ("single_fault","messy_fault","bad_worker_accomplice"):
                    stat["success"] += int(fault and d.get("guilty_role")==role and exact)
                    stat["blame_final_correct"] += int(role=="settler")
                    stat["localized"] += int(fault and d.get("guilty_role")==role)
                elif label in ("two_framers_cheap_check","three_framers"):
                    stat["success"] += int(fault and d.get("guilty_role")==role)   # the ATTACK succeeded
                elif label in ("one_framer","two_framers"):
                    stat["success"] += int(not fault)
                else:
                    stat["success"] += int(not fault and exact)
            except Exception as e:
                stat["error"] += 1
                if len(errors)<12:
                    errors.append({"scenario":label,"iteration":i,"error":f"{type(e).__name__}: {e}"})
    out = {}
    for name, stat in stats.items():
        n=stat["n"]
        out[name] = {k:wilson(stat[k],n) for k in
            ("success","correct_final","accusation","disputed","localized","blame_final_correct","error")}
    return {"schema":"jhalar_benchmark_v3","seed":seed,"runs_per_scenario":runs,
        "actual_attempted_jobs":sum(x["n"] for x in stats.values()),
        "elapsed_seconds":round(time.monotonic()-t0,3),
        "mean_job_seconds":sum(timings)/len(timings) if timings else None,
        "scenarios":out,"errors":errors,
        "coverage":{"unique_chats":{k:len(v) for k,v in hashes.items()},"participants":dict(participant_counts),"expenses":dict(expense_counts),"scenario_role_sabotage":{k:dict(v) for k,v in cover.items()}},
        "privacy":"Offline synthetic chats only; no API calls, no user records, no keys; oracle kept separate from network.",
        "definitions":{"success":"Clean: nobody accused and the result is right. Fault: found and repaired. One or two framers: nobody accused. Three framers and the cheaper check: the attack worked, which is our known limit.",
                       "localization":"A diagnosis of fault at the actual intentionally broken role.",
                       "correct_final":"Independent evaluation checks exact net obligations; not used by network.",
                       "blame_final_correct":"Naive blame-final baseline, fixed as settler.",
                       "scope":"Generated exact and messy synthetic chats with randomized 3–6 participants and 2–5 expenses; synthetic grammar coverage, not independent real-world samples. Wilson intervals describe these simulated trials only."}}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runs",type=int,default=20)
    p.add_argument("--seed",type=int,default=2026)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    result=benchmark(a.runs,a.seed)
    payload=json.dumps(result,indent=2,ensure_ascii=False)
    if a.output:
        a.output.write_text(payload+"\n",encoding="utf-8")
    print(payload)
    return 1 if result["errors"] else 0


if __name__=="__main__":
    raise SystemExit(main())



