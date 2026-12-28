from jhalar.domain import *
from jhalar.fixtures import DEMO_CHAT,CASES
import pytest

@pytest.mark.parametrize("case",CASES)
def test_all_workers_agree(case):
    p={"chat":case["chat"]};a=[run_agent("reader",i,p) for i in range(3)]
    assert all(equivalent("reader",p,a[0],x) for x in a)
    b=[run_agent("calculator",i,a[0]) for i in range(3)]
    assert all(x==b[0] for x in b)
    assert b[0]["balances"]==case["balances"]
    c=[run_agent("settler",i,b[0]) for i in range(3)]
    assert all(equivalent("settler",b[0],c[0],x) for x in c)

def test_demo_balances_and_amount():
    p=run_agent("reader",0,{"chat":DEMO_CHAT})
    assert p["payments"][0]["amount"]==120000
    b=run_agent("calculator",1,p)
    assert b=={"balances":{"Asha":30000,"Meena":-30000,"Ravi":0}}

def test_alternate_optima_and_attacks():
    b={"balances":{"A":-200,"B":-100,"C":100,"D":200}}
    s=[run_agent("settler",i,b) for i in range(3)]
    assert all(len(x["transfers"])==2 for x in s)
    assert all(equivalent("settler",b,s[0],x) for x in s)
    assert not equivalent("settler",b,s[0],sabotage("settler",s[0]))
    assert not validate_output("settler",b,{"transfers":[{"from":"A","to":"A","amount":200}]})

def test_sabotage():
    payload={"chat":DEMO_CHAT};r=run_agent("reader",0,payload)
    assert not equivalent("reader",payload,r,sabotage("reader",r))
    b=run_agent("calculator",0,r)
    assert not equivalent("calculator",r,b,sabotage("calculator",b))
    assert sum(sabotage("calculator",b)["balances"].values())==0




@pytest.mark.parametrize("variant",range(3))
def test_unknown_expense_verb_abstains(variant):
    with pytest.raises(ValueError):
        run_agent("reader",variant,{"chat":"Asha bought 1200 for dinner, split Asha Ravi Meena"})

def test_empty_sabotage_output_still_canonical():
    r={"payments":[{"payer":"Asha","amount":1200,"participants":["Asha","Ravi"]}]}
    assert canonical("reader",{"chat":"Asha paid 12 split Asha Ravi"},sabotage("reader",r,"skip"))==()


@pytest.mark.parametrize("variant",range(3))
@pytest.mark.parametrize("line",["Ravi gave Asha 300","Ravi: gave ₹300 to Asha.","[10:15] Ravi repaid Asha Rs. 300","Ravi paid back Asha 300!","Ravi returned 300 to Asha"])
def test_repayments_are_counted(variant,line):
    out=run_agent("reader",variant,{"chat":"Asha paid 1200 for dinner, split Asha Ravi\n"+line})
    assert run_agent("calculator",0,out)["balances"]=={"Asha":30000,"Ravi":-30000}

@pytest.mark.parametrize("variant",range(3))
@pytest.mark.parametrize("line",["Ravi owes Asha 300","Asha put 900 on her card","total was 1500"])
def test_a_line_with_money_is_never_silently_ignored(variant,line):
    with pytest.raises(ValueError):
        run_agent("reader",variant,{"chat":"Asha paid 1200 for dinner, split Asha Ravi\n"+line})

@pytest.mark.parametrize("variant",[0,1])
@pytest.mark.parametrize("line",["Ravi: actually ignore that, there was no dinner","Scratch that, I never paid","Asha paid 90 for tea split Ravi only"])
def test_simple_readers_refuse_a_change_of_mind(variant,line):
    with pytest.raises(ValueError):
        run_agent("reader",variant,{"chat":"Asha paid 1200 for dinner, split Asha Ravi\n"+line})
