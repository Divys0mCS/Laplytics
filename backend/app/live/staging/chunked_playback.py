"""Bounded private chronological archive playback, with preflight integrity."""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import os
from pathlib import Path
from time import monotonic

from app.live.staging.archive import HistoricalReplayRejected
from app.live.staging.config import StageConfig
from app.live.staging.corpus import CorpusSample, archive_digest, load_sample
from app.live.staging.session_replay import MAX_CHUNKS, MAX_RECORDS, MAX_SESSION_SECONDS
from app.live.staging.transport import Packet

REPO=Path(__file__).resolve().parents[4]
PRIVATE=REPO/"backend"/"data"/"private"


@dataclass(frozen=True)
class Chunk:
    directory: Path = field(repr=False)
    first: datetime
    last: datetime
    records: int
    fingerprint: str


@dataclass(frozen=True)
class ReplayPlan:
    config: StageConfig = field(repr=False)
    chunks: tuple[Chunk,...] = field(repr=False)

    def summary(self):
        return {
            "classification":"private_chunked_historical_playback",
            "chunks":len(self.chunks),"records":sum(c.records for c in self.chunks),
            "observed_span_seconds":(self.chunks[-1].last-self.chunks[0].first).total_seconds(),
            "largest_inter_chunk_gap_seconds":max(
                ((b.first-a.last).total_seconds() for a,b in zip(self.chunks,self.chunks[1:])),
                default=None),
            "session_key":self.config.manifest.session.session_key,
            "full_session_coverage_verified":False,
            "original_provider_receipts_verified":False,
            "production_live_enabled":False,
        }


def _safe_directory(path):
    path=Path(path)
    if path.is_symlink():
        raise ValueError("Replay chunk symlink directories are not supported")
    resolved=path.resolve(strict=True)
    if (not resolved.is_dir() or (resolved.is_relative_to(REPO)
            and (resolved==PRIVATE or not resolved.is_relative_to(PRIVATE)))):
        raise ValueError("Use authorized private archive directories")
    for name in ("manifest.json","car.json","location.json","position.json"):
        candidate=resolved/name
        if candidate.is_symlink() or (candidate.exists() and not candidate.is_file()):
            raise ValueError("Archive inputs must be regular files, not links")
        if name!="position.json" and not candidate.is_file():
            raise ValueError("Required replay archive file missing")
    return resolved


def _load(directory, *, env):
    directory=_safe_directory(directory)
    return load_sample(CorpusSample(1,directory),confirm_private_authorization=True,env=env)


def prepare_chunked_replay(directories, *, confirm_private_authorization, env=None):
    """Read every chunk before serving, but retain only small descriptors.

    Successful preflight is integrity/scope evidence, not coverage certification
    or authorization to obtain or redistribute any other source.
    """
    env=os.environ if env is None else env
    if (confirm_private_authorization is not True or
            not env.get("LAPLYTICS_REPLAY_APPROVAL_REFERENCE","").strip()):
        raise ValueError("Explicit authorized private historical playback required")
    directories=tuple(directories)
    if not 1<=len(directories)<=MAX_CHUNKS:
        raise ValueError("One to 24 chronological archive chunks required")
    chunks=[]
    seen=set()
    config=None
    total=0
    for directory in directories:
        path=_safe_directory(directory)
        if path in seen:
            raise ValueError("Duplicate archive directory")
        seen.add(path)
        current,packets=_load(path,env=env)
        if config is None:
            config=current
            identity=config.manifest.session
            if (identity.ends_at-identity.starts_at).total_seconds()>MAX_SESSION_SECONDS:
                raise ValueError("Declared session exceeds six hours")
        elif current.manifest!=config.manifest:
            raise ValueError("Chunks must share the exact historical manifest")
        first,last=packets[0].observed_at,packets[-1].observed_at
        if chunks and first<=chunks[-1].last:
            raise ValueError("Chunks overlap or are not strictly chronological")
        total+=len(packets)
        if total>MAX_RECORDS:
            raise ValueError("Full-session record budget exceeded")
        chunks.append(Chunk(path,first,last,len(packets),archive_digest(current,packets)))
        del packets
    return ReplayPlan(config,tuple(chunks))


def _recheck(plan, chunk):
    # Re-read and revalidate before emitting a chunk, not after it. Do not
    # retain process environment (which could contain unrelated secrets).
    env={"LAPLYTICS_REPLAY_APPROVAL_REFERENCE":plan.config.policy.approval_reference}
    config,rows=_load(chunk.directory,env=env)
    if (config.manifest!=plan.config.manifest or len(rows)!=chunk.records
            or rows[0].observed_at!=chunk.first or rows[-1].observed_at!=chunk.last
            or archive_digest(config,rows)!=chunk.fingerprint):
        raise ValueError("Archive chunk changed after preflight")
    return rows


class ChunkedReplay:
    """One continuous local playback clock across bounded, prevalidated chunks."""
    def __init__(self,plan: ReplayPlan, *, speed=1):
        if type(speed) is not int or speed not in (1,2,5,10) or not plan.chunks:
            raise ValueError("Unsupported historical playback speed")
        plan.config.require()
        self.plan,self.speed=plan,speed

    async def packets(self, *, clock=monotonic, sleep=asyncio.sleep, utcnow=None):
        utcnow=utcnow or (lambda:datetime.now(timezone.utc))
        first=self.plan.chunks[0].first
        started=None
        for chunk in self.plan.chunks:
            # Disk parsing and validation stay off the event loop; only one
            # chunk is materialized. If a local read exceeds its deadline,
            # extend the schedule rather than catch up in a packet burst.
            try:
                rows=await asyncio.to_thread(_recheck,self.plan,chunk)
            except (ValueError,OSError,KeyError,TypeError,OverflowError,RecursionError):
                raise HistoricalReplayRejected("Archive integrity check failed") from None
            current=clock()
            if started is None:
                started=current
            else:
                target=started+(chunk.first-first).total_seconds()/self.speed
                if current>target:
                    started+=current-target
            for row in rows:
                deadline=started+(row.observed_at-first).total_seconds()/self.speed
                await sleep(max(0,deadline-clock()))
                yield Packet(row.topic,row.payload,utcnow())
            del rows
