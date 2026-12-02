from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import UpdateModel


SessionType = Literal[
    "FP1",
    "FP2",
    "FP3",
    "SPRINT_QUALIFYING",
    "SPRINT",
    "QUALIFYING",
    "RACE",
]


class SessionCreate(BaseModel):
    race_id: int = Field(gt=0)
    session_type: SessionType


class SessionUpdate(UpdateModel):
    NON_NULLABLE_FIELDS: ClassVar[frozenset[str]] = frozenset(
        {"session_type"}
    )

    session_type: SessionType | None = Field(default=None)


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_id: int
    race_id: int
    session_type: SessionType
