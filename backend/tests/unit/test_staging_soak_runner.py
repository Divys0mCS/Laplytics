import asyncio
import json

from app.live.staging.soak_runner import run_soak
from app.live.staging.soak_source import SoakSpec
from scripts.run_stage_soak import main


def test_soak_runner_proves_accounting_bounds_and_gap_resets():
    result = asyncio.run(run_soak(SoakSpec(seconds=75, drivers=6, hz=4, gaps=(5, 10))))
    assert result["passed"] and result["violations"] == []
    assert result["classification"] == "synthetic_in_process_only"
    assert result["gap_resets"] == 2 and result["report"]["stop_reason"] == "source_exhausted"
    assert result["sampled_high_water"]["trace_samples"] <= 6 * 240
    assert result["sampled_high_water"]["trace_samples"] > 6 * 200
    assert result["packets"]["emitted"] == result["report"]["received"]
    assert result["packets"]["invalid"] > 0
    assert result["snapshot_probes"] >= 75


def test_timeout_fails_run_instead_of_claiming_success():
    result = asyncio.run(run_soak(SoakSpec(seconds=1, real_time=True), max_wall_seconds=.02))
    assert not result["passed"]
    assert "session_incomplete" in result["violations"]
    assert result["report"]["stop_reason"] == "runtime_limit"


def test_cli_reports_aggregate_json_and_exit_code(capsys):
    assert main(["--seconds", "2", "--drivers", "2", "--gap-at", "1"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["passed"] and result["gap_resets"] == 1
    assert main(["--seconds", "1", "--real-time", "--max-wall-seconds", ".01"]) == 1
    assert not json.loads(capsys.readouterr().out)["passed"]
