"""Complete private historical review; no persisted model or release promotion."""
from importlib.metadata import version
from platform import python_version

from app.prediction.historical.audit import audit_dataset
from app.prediction.historical.model import qualify
from app.prediction.historical.readiness import readiness
from app.prediction.historical.review import review_candidate, review_shadow
from app.prediction.historical.shadow import replay_holdout


def full_review(data):
    audit = audit_dataset(data)
    fixture = data.classification == "test_fixture"
    report = {"classification": data.classification, "assessment": "synthetic_only" if fixture else "needs_review",
              "real_model_approved": False, "production_predictions_enabled": False,
              "input_audit": audit, "runtime": {"python": python_version(),
                "numpy": version("numpy"), "scikit_learn": version("scikit-learn")},
              "batch": None, "shadow": None, "shadow_checks": None,
              "review_gate_passed": False, "readiness": readiness(None)}
    if not audit["local_training_prerequisites_passed"]:
        return report
    result = qualify(data)
    batch = review_candidate(data, result)
    shadow = replay_holdout(data, result)
    shadow_checks = review_shadow(shadow)
    passed = batch["extended_batch_gate_passed"] and all(shadow_checks.values())
    release = readiness(result, shadow)
    if not batch["extended_batch_gate_passed"]:
        release["blockers"].insert(0, "extended_batch_gate_failed")
    if not all(shadow_checks.values()):
        release["blockers"].insert(0, "receipt_order_review_gate_failed")
    release["blockers"].insert(0, "independent_provenance_and_quality_review_required")
    report.update({"phase6_report": result.report, "batch": batch, "shadow": shadow,
                   "shadow_checks": shadow_checks, "review_gate_passed": passed,
                   "readiness": release})
    if not fixture and passed:
        report["assessment"] = "reviewable_private_candidate"
    return report
