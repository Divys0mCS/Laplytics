from datetime import datetime, timezone
import json
import pytest

from app.ops.release_evidence import wrap
from app.ops.release_review import review
from scripts.review_release import main

REV = "a"*40
NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)


def test_missing_evidence_blocks_every_activation():
    result = review(REV, {}, now=NOW)
    assert all(v["status"] == "missing" for v in result["evidence"].values())
    assert result["assessment"] == "blocked_pending_evidence" and not result["release_approved"]
    assert not result["production_live_enabled"] and not result["production_predictions_enabled"]


def test_wrong_revision_and_tampered_integrity_are_invalid():
    bad = wrap("provider_sample", "b"*40, {}, now=NOW)
    host = wrap("host_observation", REV, {}, now=NOW)
    host["report"]["assessment"] = "reviewable_host_observation"
    result = review(REV, {"provider_sample":bad, "host_observation":host}, now=NOW)
    assert result["evidence"]["provider_sample"]["status"] == result["evidence"]["host_observation"]["status"] == "invalid"


def test_self_test_cannot_promote_synthetic_evidence(capsys):
    assert main(["--self-test"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["self_test_passed"] and result["classification"] == "synthetic_release_self_test"
    assert result["evidence"]["provider_sample"]["status"] == "blocked"
    assert result["evidence"]["historical_model"]["status"] == "blocked"
    assert not result["provider_connection_verified"] and not result["release_approved"]


def test_self_test_cannot_read_private_files():
    with pytest.raises(SystemExit) as exc:
        main(["--self-test", "--provider-sample", "never-read.json"])
    assert exc.value.code == 2


def test_validated_report_slots_still_require_same_private_session_and_manual_review(monkeypatch):
    # Substitute the component checks to exercise matrix orchestration only.
    # These are fabricated test inputs, not actual provider or model evidence.
    import app.ops.release_review as gate
    monkeypatch.setattr(gate, "provider_checks", lambda *_: {"component_test": True})
    monkeypatch.setattr(gate, "model_checks", lambda *_: {"component_test": True})
    monkeypatch.setattr(gate, "host_checks", lambda *_: {"component_test": True})
    def context(scope, start, end):
        return {"run_context": {"manifest_sha256": scope, "started_at": start, "ended_at": end}}
    envelopes = {
        "provider_sample": wrap("provider_sample", REV, context("scope-a", "2026-12-01T10:00:00+00:00",
                           "2026-12-01T10:03:00+00:00"), now=NOW),
        "provider_session": wrap("provider_session", REV, context("scope-b", "2026-12-01T10:05:00+00:00",
                            "2026-12-01T10:35:00+00:00"), now=NOW),
        "historical_model": wrap("historical_model", REV, {}, now=NOW),
        "host_observation": wrap("host_observation", REV, {}, now=NOW),
    }
    assert review(REV, envelopes, now=NOW)["assessment"] == "blocked_pending_evidence"
    envelopes["provider_session"] = wrap("provider_session", REV,
        context("scope-a", "2026-12-01T10:05:00+00:00","2026-12-01T10:35:00+00:00"), now=NOW)
    result = review(REV, envelopes, now=NOW)
    assert result["assessment"] == "candidate_for_independent_review"
    assert result["independent_semantic_and_rights_review_required"]
    assert not any(result[k] for k in ("release_approved", "provider_connection_verified",
                   "actual_race_accuracy_verified", "real_model_approved", "always_on_host_verified",
                   "production_live_enabled", "production_predictions_enabled"))
