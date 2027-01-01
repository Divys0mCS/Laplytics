"""Live reports cannot silently become validated training examples."""
from app.live.staging.state import StageState
from app.live.access import SourceMode


def research_status(state: StageState) -> dict:
    reports=[report for laps in state.laps.values() for report in laps.values()]
    return {"enabled":False,"classification":state.config.mode.value,
            "retained_lap_reports":len(reports),
            "with_reported_duration":sum(r.duration_ms is not None for r in reports),
            "with_approximate_start":sum(r.approximate_start is not None for r in reports),
            "with_pit_out_flag":sum(r.pit_out is not None for r in reports),
            "training_eligible":0,
            "reason": ("Historical playback does not verify original receipt, lap completion or model readiness."
                       if state.config.mode == SourceMode.REPLAY else
                       "Missing verified actual completion and full clean-lap quality evidence; real model validation pending.")}
