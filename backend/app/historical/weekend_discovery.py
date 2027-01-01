"""Bounded, nonrecursive discovery of authorized local processed CSV pairs."""
import csv
from io import StringIO
from dataclasses import dataclass
from pathlib import Path
import re

from app.historical.weekend_csv import SESSION_NAMES, WeekendError, parse_session

MAX_DIRECTORY_ENTRIES = 1000
MAX_SESSIONS = 24
MAX_BATCH_BYTES = 32 * 1024 * 1024
NAMES = "|".join(re.escape(s) for s in SESSION_NAMES)
FILE = re.compile(
    rf"(?P<season>\d{{4}})-(?P<event>[A-Za-z0-9][A-Za-z0-9 .()'-]{{0,99}})-"
    rf"(?P<session>{NAMES})(?P<kind>-weather|-Tel)?\.csv"
)


@dataclass(frozen=True, order=True)
class Scope:
    season: int
    event: str
    session: str

    def public_summary(self):
        return {"season": self.season, "event": self.event, "session": self.session}


@dataclass(frozen=True)
class Discovery:
    directory: Path
    complete: tuple[Scope, ...]
    incomplete: tuple[dict, ...]
    empty_telemetry_files: int
    unsupported_telemetry_files: int
    ignored_csv_files: int
    input_bytes: int

    def report(self):
        return {"complete_pairs": len(self.complete),
                "incomplete_pairs": list(self.incomplete),
                "empty_telemetry_files": self.empty_telemetry_files,
                "unsupported_telemetry_files": self.unsupported_telemetry_files,
                "ignored_csv_files": self.ignored_csv_files, "paired_input_bytes": self.input_bytes,
                "raw_telemetry_available": False}

    def parse_all(self):
        if self.incomplete:
            raise WeekendError("Incomplete CSV pairs; resolve missing files or select complete sessions explicitly")
        if not self.complete:
            raise WeekendError("No complete processed lap/weather session pairs found")
        return [parse_session(self.directory, s.season, s.event, s.session) for s in self.complete]


def discover(directory, *, season=None, event=None):
    """Only exact recognized file names are candidates, no recursive scanning."""
    directory = Path(directory)
    pairs = {}
    empty, unsupported, ignored, entries = 0, 0, 0, 0
    for path in directory.iterdir():
        entries += 1
        if entries > MAX_DIRECTORY_ENTRIES:
            raise WeekendError("Directory entry limit exceeded")
        if path.suffix != ".csv":
            continue
        match = FILE.fullmatch(path.name)
        if not match:
            ignored += 1
            continue
        scope = Scope(int(match["season"]), match["event"], match["session"])
        if (season is not None and scope.season != season) or (event is not None and scope.event != event):
            continue
        if not 1950 <= scope.season <= 2100:
            raise WeekendError("Invalid season in filename")
        if path.is_symlink() or not path.is_file():
            raise WeekendError("Recognized CSV must be a regular file, not a link")
        kind = match["kind"] or "laps"
        if kind == "-Tel":
            # Tiny/blank files are unusable; nonempty raw telemetry is a
            # different contract and must be assessed separately.
            tiny = path.stat().st_size <= 4096
            # Includes the empty quoted-header export ('""\n').
            rows = list(csv.reader(StringIO(path.read_bytes().decode("utf-8-sig", errors="replace")))) if tiny else []
            if tiny and sum(any(cell.strip() for cell in row) for row in rows) <= 1:
                empty += 1
            else:
                unsupported += 1
            continue
        pairs.setdefault(scope, {})[kind] = path

    complete, incomplete = [], []
    size = 0
    for scope, files in sorted(pairs.items()):
        missing = [label for key,label in (("laps","laps"),("-weather","weather")) if key not in files]
        if missing:
            incomplete.append(scope.public_summary() | {"missing": missing})
        else:
            complete.append(scope)
            size += sum(p.stat().st_size for p in files.values())
    if len(complete) > MAX_SESSIONS or size > MAX_BATCH_BYTES:
        raise WeekendError("Discovery batch limit exceeded; restrict season/event or split the input directory")
    return Discovery(directory,tuple(complete),tuple(incomplete),empty,unsupported,ignored,size)


def aggregate(sessions):
    reports = [s.summary() for s in sessions]
    return {"sessions": len(reports), "events": len({(s.season,s.event) for s in sessions}),
            "seasons": sorted({s.season for s in sessions}),
            **{k: sum(row[k] for row in reports) for k in
               ("lap_rows","timed_laps","weather_rows","reported_accurate_laps")},
            "missing_lap_times": sum(row["lap_rows"]-row["timed_laps"] for row in reports),
            "raw_telemetry_available": False}
