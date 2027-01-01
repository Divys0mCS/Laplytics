from dataclasses import replace

import pytest

from app.live.staging.experiment_evaluation import fictional_experiment, reserve_holdout, run_experiment
from app.live.staging.experiment_features import prepare_experiment
from app.live.staging.research_features import ResearchAuthority
from test_experiment_scope import fixture_scopes, AUTH, FIXTURE_ENV


def test_fictional_benchmark_runs_one_selected_final_model():
    report=fictional_experiment()
    assert report["self_test_passed"]
    assert report["selected_manifest_sessions"]==6
    assert report["observations"]==2880
    assert report["test_evaluated"]
    assert report["classification"]=="fictional_experiment_only"
    assert not report["real_ml_enabled"]


def test_repeat_holdout_and_missing_real_confirmation_fail_closed(tmp_path):
    data,_=prepare_experiment(fixture_scopes(tmp_path),authority=AUTH,confirm_private_authorization=True,env=FIXTURE_ENV)
    test=data.partition("test")
    ledger=tmp_path/"ledger"
    reserve_holdout(ledger,test)
    with pytest.raises(ValueError,match="reserved"):
        reserve_holdout(ledger,test)
    authority=ResearchAuthority(True,"private operator declaration")
    with pytest.raises(ValueError,match="untouched"):
        run_experiment(replace(data,fictional_self_test=False),authority=authority)
