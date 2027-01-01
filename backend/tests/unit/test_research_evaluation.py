import pytest

from scripts.evaluate_replay_research import self_test, main
from app.live.staging.research_evaluation import evaluate_dataset
from app.live.staging.research_dataset import prepare_dataset
from app.live.staging.research_features import ResearchAuthority
from test_replay_corpus import make_sample, ENV


def test_fictional_evaluation_persistence_baseline_and_no_activation():
    report = self_test()
    assert report["self_test_passed"]
    assert report["assessment"] == "fictional_only"
    assert report["examples"] > 100 and len(report["folds"]) == 3
    assert report["baseline_mae_kph"] >= 0 and report["candidate_mae_kph"] >= 0
    assert report["group_isolation_checked"]
    assert not any(report[k] for k in ("model_weights_saved", "real_ml_enabled", "production_live_enabled",
                                      "offline_candidate_improved", "original_receipt_availability_verified"))


def test_model_evaluation_checks_authority_classification(tmp_path):
    samples = [make_sample(tmp_path,n,seconds=30) for n in range(3)]
    dataset = prepare_dataset(samples, authority=ResearchAuthority(fictional_self_test=True),
                              confirm_private_authorization=True, env=ENV)
    with pytest.raises(ValueError):
        evaluate_dataset(dataset, authority=ResearchAuthority(confirmed_training=True,approval_reference="test"))


def test_no_real_model_without_training_rights(monkeypatch):
    monkeypatch.delenv("LAPLYTICS_ML_APPROVAL_REFERENCE",raising=False)
    with pytest.raises(SystemExit) as exc:
        main(["--sample","1","missing","--confirm-private-authorization","--confirm-training-authorization"])
    assert exc.value.code == 2
    with pytest.raises(SystemExit) as exc:
        main(["--self-test","--sample","1","missing"])
    assert exc.value.code == 2
