"""Offline reader/network benchmark on independently hand-labelled chat fixtures."""
from pathlib import Path
import json
from collections import Counter
from .reader_benchmark import load, evaluate as reader_evaluate
from .domain import run_agent, equivalent, validate_output, reader_mode
from .network import Network

def evaluate(nseeds=10):
    cases=load("llm_chats.json")
    gold={r["id"]:r["reply"] for r in load("llm_expected.json")}
    rows=[]
    for case in cases:
        truth=gold[case["id"]]
        b=run_agent("calculator",0,truth)
        s=run_agent("settler",0,b)
        for seed in range(nseeds):
            record={"id":case["id"],"seed":seed}
            try:
                net=Network(seed=seed)
                job=net.run(case["chat"],force_inspect=True)
                diag=job.get("diagnosis",{})
                role=diag.get("guilty_role")
                step=next((x for x in job.get("steps",[]) if x["role"]=="reader"),None)
                actual=step and step.get("output")
                reader_source=reader_mode(net.variants[step["worker"]],case["chat"]) if step else None
                witness_sources=[reader_mode(net.variants[w["agent"]],case["chat"]) for w in (step.get("witnesses",[]) if step else []) if w.get("agent") in net.variants]
                actual_correct=equivalent("reader",{"chat":case["chat"]},actual,truth)
                out={"transfers":job.get("final_transfers",[])}
                record.update(status=diag.get("status"),accused=role,disputed=diag.get("disputed_roles",[]),
                              correct_settlement=equivalent("settler",b,out,s),reader_source=reader_source,witness_sources=witness_sources,
                              valid_settlement=validate_output("settler",b,out),
                              reader_correct=actual_correct,
                              false_accusation_correct_reader=role=="reader" and actual_correct,
                              honest_reader_error_accused=role=="reader" and not actual_correct)
            except Exception as exc:
                record.update(status="exception",exception=type(exc).__name__,detail=str(exc)[:200],
                              accused=None,disputed=[],correct_settlement=False,valid_settlement=False,
                              reader_correct=None,false_accusation_correct_reader=False,honest_reader_error_accused=False)
            rows.append(record)
    stats={"runs":len(rows),"statuses":dict(Counter(r["status"] for r in rows)),
           "correct_settlement":sum(r["correct_settlement"] for r in rows),
           "valid_settlement":sum(r["valid_settlement"] for r in rows),
           "accused_any":sum(bool(r["accused"]) for r in rows),
           "disputed_any":sum(bool(r["disputed"]) for r in rows),
           "false_accusation_correct_reader":sum(r["false_accusation_correct_reader"] for r in rows),
           "honest_reader_error_accused":sum(r["honest_reader_error_accused"] for r in rows),
           "replaced_without_punishment":sum(r["status"]=="replaced" for r in rows),
           "passed_wrong_settlement":sum(r["status"] in ("cleared","fault","replaced") and not r["correct_settlement"] for r in rows),
           "cleared_wrong_settlement":sum(r["status"]=="cleared" and not r["correct_settlement"] for r in rows),
           "model_worker_selected":sum((r.get("reader_source") or "").startswith("recorded-model") for r in rows),
           "model_witness_runs":sum(any(x.startswith("recorded-model") for x in r.get("witness_sources",[])) for r in rows),
           "model_witness_reads":sum(sum(x.startswith("recorded-model") for x in r.get("witness_sources",[])) for r in rows)}
    return {"reader":reader_evaluate(),"network":stats,"network_runs":rows,
            "note":"All runs no injected sabotage, fresh network each seed; 'accused_any' is not malicious-agent ground truth. Correct settlement is measured against held manual labels offline only."}
if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument("--seeds",type=int,default=10)
    args=ap.parse_args();print(json.dumps(evaluate(args.seeds),indent=2))

