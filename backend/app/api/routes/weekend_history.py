"""Private, read-only processed lap/weather history (never raw car telemetry)."""
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy.orm import Session

from app.config.settings import settings
from app.database.dependencies import get_db
from app.historical.weekend_csv import SESSION_NAMES, WeekendError
from app.historical.weekend_store import CoverageLimit, catalog, coverage, detail


def require_private():
    if settings.environment not in {"development", "test"} or not settings.enable_private_weekend_history:
        raise HTTPException(404, "Private processed lap history is disabled")


router = APIRouter(tags=["private weekend history"], dependencies=[Depends(require_private)])


def scope_filters(season: int | None = Query(None, ge=1950, le=2100),
                  event: str | None = Query(None, pattern=r"^[A-Za-z0-9][A-Za-z0-9 .()'-]{0,99}$"),
                  session: str | None = Query(None, max_length=30)):
    if session is not None and session not in SESSION_NAMES:
        raise HTTPException(422, "Unsupported session type")
    return {"season": season, "event": event, "session": session}


@router.get("/coverage")
def imported_coverage(response: Response, filters: dict = Depends(scope_filters),
                      db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    try:
        return coverage(db, **filters)
    except CoverageLimit as exc:
        raise HTTPException(422, str(exc), headers={"Cache-Control": "no-store"}) from exc
    except WeekendError as exc:
        raise HTTPException(500, "Stored coverage metadata is inconsistent",
                            headers={"Cache-Control": "no-store"}) from exc


@router.get("/sessions")
def list_sessions(response: Response, filters: dict = Depends(scope_filters),
                  limit: int = Query(40, ge=1, le=100), offset: int = Query(0, ge=0, le=10000),
                  db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return catalog(db, filters["season"], limit, offset, event=filters["event"],
                   session=filters["session"])


@router.get("/sessions/{session_id}")
def session_detail(response: Response, session_id: int = Path(gt=0),
                   driver: str | None = Query(None, pattern=r"^[A-Z0-9]{2,5}$"),
                   reference: str | None = Query(None, pattern=r"^[A-Z0-9]{2,5}$"),
                   db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    try:
        result = detail(db, session_id, driver, reference)
    except WeekendError as exc:
        raise HTTPException(404, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Unknown historical session")
    return result
