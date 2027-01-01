from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

import pytest

from app.ops.release_evidence import wrap, verify, parse_json, read_private_report
from app.live.staging.release_scope import manifest_digest, run_context
from test_staging_config import stage_manifest

REV = "a" * 40
NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)


def test_roundtrip_and_mutation():
    envelope = wrap("provider_sample", REV, {"classification": "synthetic_self_test"}, now=NOW)
    assert verify(envelope, "provider_sample", REV, now=NOW)["classification"] == "synthetic_self_test"
    altered = deepcopy(envelope)
    altered["report"]["classification"] = "private_provider_sample"
    with pytest.raises(ValueError):
        verify(altered, "provider_sample", REV, now=NOW)
    for kind, rev in (("provider_session", REV), ("provider_sample", "b"*40)):
        with pytest.raises(ValueError):
            verify(envelope, kind, rev, now=NOW)
    with pytest.raises(ValueError):
        verify(envelope, "provider_sample", REV, now=NOW-timedelta(seconds=1))


@pytest.mark.parametrize("data", [b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}'])
def test_strict_json(data):
    with pytest.raises(ValueError):
        parse_json(data)


def test_report_file_is_bounded(tmp_path):
    path = tmp_path / "report.json"
    path.write_bytes(b" " * (2*1024*1024+1))
    with pytest.raises(ValueError):
        read_private_report(path)


def test_scope_digest_normalizes_order_and_instants():
    manifest = stage_manifest()
    copy = manifest.model_copy(deep=True)
    copy.session.starts_at = copy.session.starts_at.astimezone(timezone(timedelta(hours=5, minutes=30)))
    assert manifest_digest(copy) == manifest_digest(manifest)
    copy.session.name = "Changed"
    assert manifest_digest(copy) != manifest_digest(manifest)
    context = run_context(manifest, NOW, NOW+timedelta(seconds=120))
    assert "Test driver" not in json.dumps(context)
    assert len(context["manifest_sha256"]) == 64
