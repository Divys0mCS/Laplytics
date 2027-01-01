from copy import deepcopy
import pytest

from app.ops.model_evidence import model_checks
from app.prediction.historical.research_fixture import research_demo
from app.prediction.historical.research_review import full_review
from scripts import review_historical_pace


@pytest.fixture(scope="module")
def report():
    return full_review(research_demo())


def test_synthetic_mathematical_success_cannot_be_real_evidence(report):
    checks = model_checks(report)
    assert checks["batch_evaluation"] and checks["receipt_order_evaluation"]
    assert not checks["authorized_classification"]
    assert not checks["dataset_binding"]
    assert not all(checks.values())


def test_forged_top_level_summary_does_not_hide_bad_metrics(report):
    modified = deepcopy(report)
    modified.update(classification="authorized_historical", assessment="reviewable_private_candidate",
                    dataset_sha256="a"*64)
    modified["batch"]["partitions"]["holdout"]["paired_lap_metrics"]["candidate"]["mae_ms"] = 99999
    modified["shadow"]["interval_coverage"] = 3
    checks = model_checks(modified)
    assert not checks["authorized_classification"]
    assert not checks["batch_evaluation"] and not checks["receipt_order_evaluation"]


def test_absent_review_fields_fail_closed():
    assert not all(model_checks({}).values())
    assert not all(model_checks({"input_audit": None}).values())


def test_synthetic_cli_cannot_be_revision_bound_as_private_candidate():
    with pytest.raises(SystemExit) as exc:
        review_historical_pace.main(["--self-test", "--release-revision", "a"*40])
    assert exc.value.code == 2
