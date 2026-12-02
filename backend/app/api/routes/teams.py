from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

from app.api.dependencies import get_team_service
from app.database.services.team_service import TeamService
from app.schemas.team import TeamCreate, TeamUpdate, TeamResponse


router = APIRouter(
    tags=["teams"],
)


@router.post(
    "",
    response_model=TeamResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_team(
    team_data: TeamCreate,
    service: TeamService = Depends(get_team_service),
) -> TeamResponse:
    return service.create_team(
        name=team_data.name,
        base_country=team_data.base_country,
    )


@router.get(
    "",
    response_model=list[TeamResponse],
)
def list_teams(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    service: TeamService = Depends(get_team_service),
) -> list[TeamResponse]:
    return service.list_teams(
        skip=skip,
        limit=limit,
    )


@router.get(
    "/{team_id}",
    response_model=TeamResponse,
)
def get_team(
    team_id: int = Path(gt=0),
    service: TeamService = Depends(get_team_service),
) -> TeamResponse:
    team = service.get_team(team_id)

    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Team {team_id} not found",
        )

    return team


@router.put(
    "/{team_id}",
    response_model=TeamResponse,
    status_code=status.HTTP_200_OK,
)
def update_team(
    team_id: int = Path(gt=0),
    team_data: TeamUpdate = ...,
    service: TeamService = Depends(get_team_service),
) -> TeamResponse:
    """Partially update a team.

    Only fields present in the request body are applied; omitted fields keep
    their current value. An empty body is rejected with 422. Both updatable
    fields are non-nullable, so an explicit null is rejected.
    """
    team = service.update_team(
        team_id=team_id,
        name=team_data.name,
        base_country=team_data.base_country,
        fields_set=team_data.model_fields_set,
    )

    if team is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Team {team_id} not found",
        )

    return team


@router.delete(
    "/{team_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_team(
    team_id: int = Path(gt=0),
    service: TeamService = Depends(get_team_service),
) -> None:
    deleted = service.delete_team(team_id)

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Team {team_id} not found",
        )