from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models.session import SessionModel
from app.database.repositories.race_repository import RaceRepository
from app.database.repositories.session_repository import SessionRepository


class SessionAlreadyExistsError(ValueError):
    """Raised when another session of the same type already exists for the race."""


UNIQUE_VIOLATION_SQLSTATE = "23505"
SESSION_UNIQUE_CONSTRAINT = "uq_sessions_race_session_type"
SESSION_UNIQUE_COLUMNS = frozenset(
    {"sessions.race_id", "sessions.session_type"}
)
SQLITE_UNIQUE_PREFIX = "UNIQUE constraint failed: "


def _pg_error_sqlstate(original: BaseException) -> str | None:
    """Return the PostgreSQL SQLSTATE when the driver exposes one."""
    arguments = getattr(original, "args", ())

    if arguments and isinstance(arguments[0], dict):
        # pg8000's DBAPI layer re-raises IntegrityError with the server's
        # error fields as a single dict argument ("C" is the SQLSTATE).
        return arguments[0].get("C") or None

    return getattr(original, "sqlstate", None) or getattr(
        original, "pgcode", None
    )


def _pg_error_constraint(original: BaseException) -> str | None:
    """Return the PostgreSQL constraint name when the driver exposes one."""
    arguments = getattr(original, "args", ())

    if arguments and isinstance(arguments[0], dict):
        # pg8000 includes the constraint name under the "n" server field.
        return arguments[0].get("n") or None

    diagnostics = getattr(original, "diag", None)

    if diagnostics is not None:
        constraint = getattr(diagnostics, "constraint_name", None)
        if constraint:
            return constraint

    return getattr(original, "constraint_name", None) or None


def _is_sqlite_session_conflict(original: BaseException) -> bool:
    """Match SQLite's UNIQUE message for the session identity columns only."""
    message = str(original)

    if not message.startswith(SQLITE_UNIQUE_PREFIX):
        return False

    columns = {
        column.strip()
        for column in message[len(SQLITE_UNIQUE_PREFIX):].split(",")
        if column.strip()
    }

    return columns == SESSION_UNIQUE_COLUMNS


def _is_unique_violation(exc: IntegrityError) -> bool:
    """Return True only for the session identity unique constraint.

    PostgreSQL requires both SQLSTATE 23505 *and* the constraint name
    ``uq_sessions_race_session_type``. pg8000 exposes both in the server error
    dict; psycopg exposes the SQLSTATE as ``sqlstate``/``pgcode`` and the
    constraint through ``diag.constraint_name``.

    SQLite only provides a message, so the column list of
    ``UNIQUE constraint failed: …`` is compared exactly. That excludes primary
    key violations (``sessions.session_id``) and any other unique constraint.

    CHECK, foreign-key, not-null and unknown integrity errors therefore do not
    match and keep their original exception.
    """

    original = exc.orig

    if original is None:
        return False

    sqlstate = _pg_error_sqlstate(original)

    if sqlstate is not None:
        return (
            sqlstate == UNIQUE_VIOLATION_SQLSTATE
            and _pg_error_constraint(original) == SESSION_UNIQUE_CONSTRAINT
        )

    return _is_sqlite_session_conflict(original)


class SessionService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repository = SessionRepository(db)
        self.race_repository = RaceRepository(db)

    def create_session(
        self,
        race_id: int,
        session_type: str,
    ) -> SessionModel:
        race = self.race_repository.get_by_id(race_id)

        if race is None:
            raise ValueError(f"Race {race_id} does not exist")

        session = SessionModel(
            race_id=race_id,
            session_type=session_type,
        )

        try:
            self.repository.create(session)
            self.db.commit()
            self.db.refresh(session)
            return session
        except Exception:
            self.db.rollback()
            raise

    def update_session(
        self,
        session_id: int,
        session_type: str | None = None,
        fields_set: set[str] | None = None,
    ) -> SessionModel | None:
        session = self.repository.get_by_id(session_id)

        if session is None:
            return None

        if fields_set is None:
            fields_set = {"session_type"} if session_type is not None else set()

        if "session_type" in fields_set:
            if session_type is None:
                raise ValueError("session_type cannot be null")
            session.session_type = session_type

        try:
            self.db.commit()
            self.db.refresh(session)
            return session
        except IntegrityError as exc:
            self.db.rollback()
            if _is_unique_violation(exc):
                raise SessionAlreadyExistsError(
                    "A session of this type already exists for this race"
                ) from exc
            raise
        except Exception:
            self.db.rollback()
            raise

    def get_session(self, session_id: int) -> SessionModel | None:
        return self.repository.get_by_id(session_id)

    def get_session_by_race_and_type(
        self,
        race_id: int,
        session_type: str,
    ) -> SessionModel | None:
        return self.repository.get_by_race_and_type(
            race_id,
            session_type,
        )

    def list_sessions(
        self,
        skip: int = 0,
        limit: int = 20,
    ) -> list[SessionModel]:
        return self.repository.list_all(
            skip=skip,
            limit=limit,
        )

    def delete_session(self, session_id: int) -> bool:
        session = self.repository.get_by_id(session_id)

        if session is None:
            return False

        try:
            self.repository.delete(session)
            self.db.commit()
            return True
        except Exception:
            self.db.rollback()
            raise