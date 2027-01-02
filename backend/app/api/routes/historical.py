"""Browse completed OpenF1 sessions and fetch laps without local ID mappings."""

from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path

from app.config.settings import settings
from app.services.openf1_gateway import OpenF1Gateway, ProviderBusy
from scripts.export_openf1_lap import fetch_rows, lap_window, normalize_lap, timestamp

def require_historical_access():
    if settings.environment == "production" and not settings.enable_public_openf1:
        raise HTTPException(503, "Online historical browsing is disabled on this deployment.")


router = APIRouter(tags=["historical"], dependencies=[Depends(require_historical_access)])


def fetch(endpoint, parameters):
    with httpx.Client(timeout=15) as client:
        return fetch_rows(client, endpoint, parameters)


gateway = OpenF1Gateway(fetch)


def rows(endpoint, **parameters):
    try:
        return gateway.get(endpoint, parameters)
    except ProviderBusy as exc:
        raise HTTPException(503, "Historical data service is busy. Try again shortly.") from exc
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            raise HTTPException(503, "OpenF1 rate limit reached. Wait a minute and try again.") from exc
        if exc.response.status_code == 404:
            return []
        raise HTTPException(502, "OpenF1 could not serve this request.") from exc
    except (httpx.RequestError, ValueError, ImportError) as exc:
        raise HTTPException(502, "OpenF1 could not be reached or returned invalid data.") from exc


def completed(session, now):
    try:
        return timestamp(session["date_end"]) < now
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


@router.get("/sessions")
def sessions(year: int):
    if not 2023 <= year <= datetime.now(timezone.utc).year:
        raise HTTPException(422, "Choose an OpenF1 season from 2023 onward.")
    now = datetime.now(timezone.utc)
    return [
        {key: session[key] for key in ("session_key", "circuit_short_name", "session_name", "date_start")}
        for session in rows("sessions", year=year)
        if completed(session, now)
    ]


@router.get("/sessions/{session_key}/drivers")
def drivers(session_key: int = Path(gt=0)):
    return [
        {key: driver.get(key) for key in ("driver_number", "name_acronym", "full_name", "team_name", "team_colour")}
        for driver in rows("drivers", session_key=session_key)
    ]


@router.get("/sessions/{session_key}/drivers/{driver_number}/laps")
def laps(session_key: int = Path(gt=0), driver_number: int = Path(gt=0)):
    selected = []
    for lap in rows("laps", session_key=session_key, driver_number=driver_number):
        try:
            lap_window(lap)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        selected.append({
            "lap_number": lap["lap_number"], "lap_time_seconds": lap["lap_duration"],
            **{f"sector_{n}_time_seconds": lap.get(f"duration_sector_{n}") for n in (1, 2, 3)},
        })
    return sorted(selected, key=lambda lap: lap["lap_number"])


@router.get("/sessions/{session_key}/drivers/{driver_number}/laps/{lap_number}")
def trace(session_key: int = Path(gt=0), driver_number: int = Path(gt=0), lap_number: int = Path(gt=0)):
    identity = {"session_key": session_key, "driver_number": driver_number}
    # Confirm the session has ended before requesting car data.
    now = datetime.now(timezone.utc)
    sessions = rows("sessions", session_key=session_key)
    if len(sessions) != 1 or not completed(sessions[0], now):
        raise HTTPException(404, "A completed OpenF1 session is required.")
    matches = [lap for lap in rows("laps", **identity) if lap.get("lap_number") == lap_number]
    if len(matches) != 1:
        raise HTTPException(404, "Could not find this lap.")
    lap, = matches
    try:
        start, end = lap_window(lap)
        samples = rows("car_data", **identity, **{
            "date>": (start - timedelta(milliseconds=1)).isoformat(), "date<": end.isoformat(),
        })
        # Provider numbers are used only within normalization. No local rows are written.
        _, normalized = normalize_lap(lap, samples, session_key, driver_number,
                                      session_key, driver_number, lap_number)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise HTTPException(422, "This lap has no usable car telemetry.") from exc
    points = [
        {
            "elapsed_seconds": sample.lap_elapsed_ms / 1000,
            **sample.model_dump(include={"speed_kph", "throttle_pct", "brake_active", "gear", "rpm"}),
        }
        for sample in normalized if sample.speed_kph is not None
    ]
    if len(points) < 2:
        raise HTTPException(422, "This lap has fewer than two speed observations.")
    return {
        "lap_id": f"openf1-{session_key}-{driver_number}-{lap_number}",
        "source": f"OpenF1 · session {session_key} · car {driver_number}", "samples": points,
    }
