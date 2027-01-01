import numpy as np
import pytest

from app.live.staging.experiment_features import prepare_experiment
from app.live.staging.experiment_models import select_candidate, metrics, CANDIDATES
from test_experiment_scope import fixture_scopes, AUTH, FIXTURE_ENV


def test_development_selection_uses_only_training_and_development(tmp_path):
    data,_ = prepare_experiment(fixture_scopes(tmp_path),authority=AUTH,confirm_private_authorization=True,env=FIXTURE_ENV)
    result = select_candidate(data.partition("train"),data.partition("development"),authority=AUTH)
    assert tuple(row["candidate"] for row in result.candidates)==CANDIDATES
    assert result.selected_candidate is None or result.selected_candidate in CANDIDATES
    with pytest.raises(ValueError,match="partition"):
        select_candidate(data.partition("train"),data.partition("test"),authority=AUTH)


def test_macro_metrics_and_persistence_gate(tmp_path):
    data,_ = prepare_experiment(fixture_scopes(tmp_path),authority=AUTH,confirm_private_authorization=True,env=FIXTURE_ENV)
    rows=data.partition("development")
    perfect=metrics(rows,np.array([row.target_speed_kph for row in rows]))
    assert perfect["majority_and_improvement_gate"]
    assert perfect["macro_mae_kph"]==0
    unchanged=metrics(rows,np.array([row.vector[0] for row in rows]))
    assert not unchanged["majority_and_improvement_gate"]
