from dataclasses import replace
import json

import pytest

from app.live.staging.experiment_scope import SessionScope, read_plan, scan_full_sessions, validate_plan
from app.live.staging.research_features import ResearchAuthority
from app.live.staging.research_fixture import fictional_chunk, FIXTURE_ENV

AUTH = ResearchAuthority(fictional_self_test=True)


def fixture_scopes(root, *, chunk_seconds=20):
    rows = []
    for i, role in enumerate(("train", "train", "development", "development", "test", "test")):
        chunks = tuple(fictional_chunk(root/f"c-{i}-{j}", index=i, duration=2*chunk_seconds,
                       offset=j*chunk_seconds, seconds=chunk_seconds).directory for j in range(2))
        rows.append(SessionScope(role, 900+i, chunks))
    return tuple(rows)


def test_complete_scopes_and_distinct_roles(tmp_path):
    scopes = fixture_scopes(tmp_path)
    result = scan_full_sessions(scopes, authority=AUTH, confirm_private_authorization=True, env=FIXTURE_ENV)
    assert result["observations"] == 960
    assert len(result["sessions"]) == 6
    assert result["assessment"] == "selected_manifest_full_windows_passed"
    assert not result["all_entrants_verified"]


def test_missing_tail_and_split_alias_fail_closed(tmp_path):
    scopes = fixture_scopes(tmp_path)
    with pytest.raises(ValueError, match="trailing"):
        scan_full_sessions((replace(scopes[0], chunks=scopes[0].chunks[:1]), *scopes[1:]),
                           authority=AUTH, confirm_private_authorization=True, env=FIXTURE_ENV)
    with pytest.raises(ValueError, match="multiple roles"):
        validate_plan((*scopes[:-1], replace(scopes[-1], circuit_key=scopes[0].circuit_key)))
    with pytest.raises(ValueError, match="Previously"):
        validate_plan((*scopes[:-1], replace(scopes[-1], circuit_key=39)))


def test_plan_requires_permission_before_io_and_confines_relative_paths(tmp_path):
    path = tmp_path/"plan.json"
    with pytest.raises(ValueError, match="training"):
        read_plan(path, authority=ResearchAuthority())
    path.write_text(json.dumps({"sessions":[{"role":"train","circuit_key":9,"chunks":["../escape"]}]}))
    with pytest.raises(ValueError, match="escapes"):
        read_plan(path, authority=AUTH)
