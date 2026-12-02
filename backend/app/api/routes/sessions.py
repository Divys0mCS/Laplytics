from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

from app.api.dependencies import get_session_service
from app.database.services.session_service import (
    SessionAlreadyExistsError,
    SessionService,
)
from app.schemas.session import SessionCreate, SessionUpdate, SessionResponse


router = APIRouter(
    tags=["sessions"],
)


@router.post(
    "",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_session(
    session_data: SessionCreate,
    service: SessionService = Depends(get_session_service),
) -> SessionResponse:
    return service.create_session(
        race_id=session_data.race_id,
        session_type=session_data.session_type,
    )


@router.get(
    "",
    response_model=list[SessionResponse],
)
def list_sessions(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    service: SessionService = Depends(get_session_service),
) -> list[SessionResponse]:
    return service.list_sessions(
        skip=skip,
        limit=limit,
    )


@router.get(
    "/{session_id}",
    response_model=SessionResponse,
)
def get_session(
    session_id: int = Path(gt=0),
    service: SessionService = Depends(get_session_service),
) -> SessionResponse:
    session = service.get_session(session_id)

    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session {session_id} not found",
        )

    return session


@router.get(
    "/race/{race_id}/{session_type}",
    response_model=list[SessionResponse],
)
def get_session_by_race_and_type(
    race_id: int,
    session_type: str,
    service: SessionService = Depends(get_session_service),
) -> list[SessionResponse]:
    sessions = service.get_session_by_race_and_type(race_id=race_id, session_type=session_type)
    return sessions


@router.put(
    "/{session_id}",
    response_model=SessionResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_409_CONFLICT: {
            "description": (
                "A session of this type already exists for the same race"
            ),
        },
    },
)
def update_session(
    session_id: int = Path(gt=0),
    session_data: SessionUpdate = ...,
    service: SessionService = Depends(get_session_service),
) -> SessionResponse:
    """Partially update a session.

    Only fields present in the request body are applied; omitted fields keep
    their current value. An empty body is rejected with 422. ``session_type``
    is non-nullable, so an explicit null is rejected. Returns 409 when the
    requested type already exists for the same race.
    """
    try:
        session = service.update_session(
            session_id=session_id,
            session_type=session_data.session_type,
            fields_set=session_data.model_fields_set,
        )
    except SessionAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session {session_id} not found",
        )

    return session


@router.delete(
    "/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_session(
    session_id: int = Path(gt=0),
    service: SessionService = Depends(get_session_service),
) -> None:
    deleted = service.delete_session(session_id)

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session {session_id} not found",
        )