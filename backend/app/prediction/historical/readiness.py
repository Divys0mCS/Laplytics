"""Explicit release blockers; offline metrics can never activate production."""
from app.prediction.historical.model import Result


def readiness(result: Result | None, shadow: dict | None = None) -> dict:
    blockers=["live_provider_authorization_and_transport_unverified",
              "public_model_data_rights_unverified",
              "independent_real_race_staging_and_rollback_unverified",
              "no_production_model_serving_implementation"]
    if result is None:
        blockers.insert(0,"authorized_historical_evaluation_missing")
    else:
        if result.classification!="authorized_historical":
            blockers.insert(0,"synthetic_fixture_not_real_validation")
        if not result.gate_passed:
            blockers.insert(0,"offline_research_gate_failed")
        if not shadow or not shadow.get("scored"):
            blockers.insert(0,"holdout_shadow_evaluation_missing")
    return {"production_ready":False,"production_predictions_enabled":False,"blockers":blockers}
