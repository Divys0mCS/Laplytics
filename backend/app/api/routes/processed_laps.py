"""Read-only isolated processed lap-trace API; never starts a provider."""
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.routes.weekend_history import require_private
from app.database.dependencies import get_db
from app.historical.processed_laps import ProcessedLapError, MAX_PROVIDER_ID
from app.historical.processed_lap_store import catalog, compare, session_catalog

router = APIRouter(tags=["private processed lap traces"], dependencies=[Depends(require_private)])


@router.get("/sessions")
def list_sessions(response: Response, season: int | None = Query(None, ge=1950, le=2100),
                  limit: int = Query(40, ge=1, le=100), offset: int = Query(0, ge=0, le=10000),
                  db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return session_catalog(db, season, limit, offset)


@router.get("/laps")
def list_laps(response: Response, season: int | None = Query(None, ge=1950, le=2100),
              provider_session_key: int | None = Query(None, ge=1, le=MAX_PROVIDER_ID),
              limit: int = Query(40, ge=1, le=100), offset: int = Query(0, ge=0, le=10000),
              db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return catalog(db, season, provider_session_key, limit, offset)


@router.get("/compare")
def compare_laps(response: Response, primary_id: int = Query(gt=0, le=MAX_PROVIDER_ID),
                 reference_id: int | None = Query(None, gt=0, le=MAX_PROVIDER_ID),
                 db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    try:
        result = compare(db, primary_id, reference_id)
    except ProcessedLapError as exc:
        raise HTTPException(422, str(exc), headers={"Cache-Control":"no-store"}) from exc
    if result is None:
        raise HTTPException(404, "Unknown imported processed lap", headers={"Cache-Control":"no-store"})
    return result
