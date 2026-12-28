"""Independent reader benchmark: compare recorded real model replies and local parsers."""
from pathlib import Path
import json
from jhalar.domain import run_agent, equivalent, canonical, reader_mode, reader_tokenizer

ROOT=Path(__file__).resolve().parent.parent
def load(name):
    return json.loads((ROOT/"data"/name).read_text(encoding="utf-8-sig"))

def evaluate():
    prompts=load("llm_chats.json");expected={r["id"]:r["reply"] for r in load("llm_expected.json")}
    results={}
    for label,fn in [
        ("regex",lambda x:run_agent("reader",0,x)),
        ("grammar",lambda x:run_agent("reader",1,x)),
        ("tokenizer",reader_tokenizer),
        ("recorded-or-fallback",lambda x:run_agent("reader",2,x)),
    ]:
        rows=[]
        for row in prompts:
            payload={"chat":row["chat"]}
            provenance=reader_mode(2,row["chat"]) if label=="recorded-or-fallback" else "local-parser"
            try:
                out=fn(payload);canonical("reader",payload,out)
                result="correct" if equivalent("reader",payload,out,expected[row["id"]]) else "incorrect"
            except (ValueError,KeyError,TypeError,AttributeError):
                result="abstain"
            rows.append({"id":row["id"],"result":result,"provenance":provenance})
        results[label]={"total":len(rows),**{k:sum(r["result"]==k for r in rows) for k in ("correct","incorrect","abstain")},"rows":rows}
    return results
if __name__=="__main__":
    print(json.dumps(evaluate(),indent=2))

