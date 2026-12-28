from jhalar.attacks import run_attack
from jhalar.benchmark import benchmark, wilson


def test_impersonation_replay_and_forgery():
    assert run_attack("impersonation")["passed"]


def test_fake_reviews():
    assert run_attack("fake-reviews")["passed"]


def test_bad_work_all_roles():
    result=run_attack("bad-work")
    assert result["passed"], result


def test_framing_boundary():
    result=run_attack("framing")
    assert result["passed"], result
    assert result["known_limit"]


def test_random_witness_appeal():
    result=run_attack("defense")
    assert result["passed"], result


def test_benchmark():
    result=benchmark(3)
    assert not result["errors"], result["errors"]
    assert result["actual_attempted_jobs"]==27
    assert result["scenarios"]["single_fault"]["localized"]["count"]==3
    assert result["scenarios"]["single_fault"]["blame_final_correct"]["count"]==1
    assert wilson(0,3)["wilson95"][0]==0

