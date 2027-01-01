from datetime import datetime, timedelta, timezone

import pytest

from app.live.staging.session_replay import review_session_chunks
from test_replay_corpus import make_sample, ENV


def test_full_selected_window_in_two_chunks(tmp_path):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end = start+timedelta(seconds=40)
    first = make_sample(tmp_path, 0, seconds=20, start=start, end=end, directory=tmp_path/"first")
    second = make_sample(tmp_path, 0, seconds=20, start=start, end=end, offset=20, directory=tmp_path/"second")
    report = review_session_chunks([first.directory, second.directory], confirm_private_authorization=True, env=ENV)
    assert report["assessment"] == "selected_manifest_full_window_passed"
    assert report["records_received"] == report["accepted"] == 160
    assert report["drivers"][0]["car_data"]["max_gap_s"] == 1
    assert report["accounting_passed"] and report["virtual_receipt_clock"]
    assert not report["actual_wall_clock_session_verified"]
    assert not report["all_race_entrants_verified"]


def test_gap_or_wrong_scope_never_passes(tmp_path):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end = start+timedelta(seconds=50)
    first = make_sample(tmp_path, 0, seconds=20, start=start, end=end, directory=tmp_path/"first")
    later = make_sample(tmp_path, 0, seconds=20, start=start, end=end, offset=30, directory=tmp_path/"second")
    wrong = make_sample(tmp_path, 1, seconds=20, start=start, end=end, offset=20)
    report = review_session_chunks([first.directory, later.directory], confirm_private_authorization=True, env=ENV)
    assert report["assessment"] == "excerpt_or_coverage_limited"
    assert report["drivers"][0]["car_data"]["max_gap_s"] == 11
    with pytest.raises(ValueError):
        review_session_chunks([later.directory, first.directory], confirm_private_authorization=True, env=ENV)
    with pytest.raises(ValueError):
        review_session_chunks([first.directory, wrong.directory], confirm_private_authorization=True, env=ENV)
