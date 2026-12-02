from sqlalchemy.orm import Session

from app.database.models.track import TrackModel
from app.database.repositories.track_repository import TrackRepository


class TrackService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repository = TrackRepository(db)

    def create_track(
        self,
        name: str,
        country: str,
        length_km: float,
        number_of_corners: int,
    ) -> TrackModel:
        track = TrackModel(
            name=name,
            country=country,
            length_km=length_km,
            number_of_corners=number_of_corners,
        )

        try:
            self.repository.create(track)
            self.db.commit()
            self.db.refresh(track)
            return track
        except Exception:
            self.db.rollback()
            raise

    def update_track(
        self,
        track_id: int,
        name: str | None = None,
        country: str | None = None,
        fields_set: set[str] | None = None,
    ) -> TrackModel | None:
        track = self.repository.get_by_id(track_id)

        if track is None:
            return None

        if fields_set is None:
            fields_set = {
                field
                for field, value in (
                    ("name", name),
                    ("country", country),
                )
                if value is not None
            }

        if "name" in fields_set:
            if name is None:
                raise ValueError("name cannot be null")
            track.name = name

        if "country" in fields_set:
            if country is None:
                raise ValueError("country cannot be null")
            track.country = country

        try:
            self.db.commit()
            self.db.refresh(track)
            return track
        except Exception:
            self.db.rollback()
            raise

    def get_track(self, track_id: int) -> TrackModel | None:
        return self.repository.get_by_id(track_id)

    def list_tracks(
        self,
        skip: int = 0,
        limit: int = 20,
    ) -> list[TrackModel]:
        return self.repository.list_all(
            skip=skip,
            limit=limit,
        )

    def delete_track(self, track_id: int) -> bool:
        track = self.repository.get_by_id(track_id)

        if track is None:
            return False

        try:
            self.repository.delete(track)
            self.db.commit()
            return True
        except Exception:
            self.db.rollback()
            raise