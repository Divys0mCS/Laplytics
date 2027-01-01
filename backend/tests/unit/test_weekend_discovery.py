"""Fictional files only; verify directory discovery does not read excluded data."""
import json

import pytest

from app.historical.weekend_csv import WeekendError
from app.historical.weekend_discovery import aggregate, discover
from scripts.import_weekend_history import main
from test_weekend_history import example, WEATHER, write


def test_discover_complete_and_empty_tel(tmp_path, capsys):
    example(tmp_path,"Practice 1")
    example(tmp_path,"Race")
    (tmp_path/"2024-Fictional GP-Practice 1-Tel.csv").write_text('""\n')
    (tmp_path/"2025-Fictional GP-Race-Tel.csv").write_text("time,speed\n1,200\n")
    (tmp_path/"unknown.csv").write_text("not read")
    (tmp_path/"nested").mkdir()
    (tmp_path/"nested"/"2025-Fictional GP-FP1.csv").write_text("not read")
    result=discover(tmp_path)
    assert len(result.complete)==2 and not result.incomplete
    assert result.empty_telemetry_files==1 and result.unsupported_telemetry_files==1
    assert result.ignored_csv_files==1
    assert aggregate(result.parse_all())["lap_rows"]==6
    filtered=discover(tmp_path,season=2025)
    assert filtered.empty_telemetry_files==0
    assert main(["--directory",str(tmp_path),"--discover","--confirm-private-authorization"])==0
    output=json.loads(capsys.readouterr().out)
    assert output["coverage"]["sessions"]==2 and output["discovery"]["complete_pairs"]==2
    assert output["coverage"]["missing_lap_times"]==2


def test_incomplete_pair_blocks_even_apply(tmp_path,capsys):
    example(tmp_path,"Race")
    write(tmp_path/"2026-Another Fictional GP-Race-weather.csv",[WEATHER])
    report=discover(tmp_path)
    assert len(report.complete)==1 and report.incomplete[0]["missing"]==["laps"]
    with pytest.raises(WeekendError,match="Incomplete"):
        report.parse_all()
    assert main(["--directory",str(tmp_path),"--discover","--apply","--confirm-private-authorization"])==3
    output=json.loads(capsys.readouterr().out)
    assert output["applied"] is False and output["sessions"]==[]
    assert output["discovery"]["incomplete_pairs"][0]["missing"]==["laps"]


def test_no_pairs_and_symlinks_rejected(tmp_path):
    with pytest.raises(WeekendError,match="No complete"):
        discover(tmp_path).parse_all()
    target=tmp_path/"other"
    target.write_text("unused")
    (tmp_path/"2025-Fictional GP-Race.csv").symlink_to(target)
    with pytest.raises(WeekendError,match="not a link"):
        discover(tmp_path)


def test_batch_budget(tmp_path,monkeypatch):
    example(tmp_path,"Race")
    monkeypatch.setattr("app.historical.weekend_discovery.MAX_BATCH_BYTES",1)
    with pytest.raises(WeekendError,match="batch limit"):
        discover(tmp_path)
