import pytest
from app.live.access import LiveAccessDenied, LiveAccessPolicy, SourceMode


def test_fixtures_need_no_provider_credentials():
    LiveAccessPolicy().require(SourceMode.FIXTURE, persist=True, public=True)


@pytest.mark.parametrize("mode", [SourceMode.PROVIDER, SourceMode.REPLAY])
def test_real_data_fails_closed_without_approval(mode):
    with pytest.raises(LiveAccessDenied):
        LiveAccessPolicy().require(mode)


def test_approval_does_not_imply_retention_or_public_display():
    policy = LiveAccessPolicy(provider_approved=True, approval_reference="record-123")
    policy.require(SourceMode.PROVIDER)
    with pytest.raises(LiveAccessDenied, match="retention"):
        policy.require(SourceMode.PROVIDER, persist=True)
    with pytest.raises(LiveAccessDenied, match="display"):
        policy.require(SourceMode.REPLAY, public=True)


def test_no_blank_reference_or_unknown_mode():
    with pytest.raises(LiveAccessDenied):
        LiveAccessPolicy(provider_approved=True, approval_reference=" ").require(SourceMode.PROVIDER)
    with pytest.raises(LiveAccessDenied):
        LiveAccessPolicy().require("fixture")
