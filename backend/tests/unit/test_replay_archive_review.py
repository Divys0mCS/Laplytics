import pytest

from scripts.review_replay_archive import self_test, main


def test_integrated_replay_review_never_promotes_fictional_input():
    result = self_test()
    assert result["classification"] == "synthetic_self_test"
    assert result["assessment"] == "synthetic_only"
    assert result["self_test_passed"]
    assert not any(result[key] for key in ("private_review_passed", "archive_provenance_independently_verified",
                                          "source_accuracy_verified", "provider_connection_verified",
                                          "production_live_enabled", "real_ml_enabled"))


def test_review_requires_explicit_archive_and_driver_pair():
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
    with pytest.raises(SystemExit) as exc:
        main(["--self-test", "--confirm-private-authorization"])
    assert exc.value.code == 2
