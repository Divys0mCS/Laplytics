"""Exercise live ingestion without provider access or production writes."""
import argparse
import asyncio
from dataclasses import asdict
import json

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.memory_sink import MemorySink
from app.live.normalization import normalize_record
from app.live.recovery import run_with_recovery
from app.live.replay import FIXTURE_PATH, load_replay


def test_database_sink(manifest):
    # Lazy imports: the in-memory fixture requires neither DB nor environment.
    from app.config.settings import settings
    from app.config.integration_safety import validate_migration_target, verify_connection_identity
    if settings.environment != "test":
        raise ValueError("Fixture persistence requires ENVIRONMENT=test and isolated TEST_DATABASE_URL")
    target = validate_migration_target()
    if target is None:
        raise ValueError("Missing isolated test database")
    # Local-only here, even if a remote database were allowlisted for other tests.
    if target.host not in {"localhost", "127.0.0.1", "::1"} or not target.database.endswith("_test"):
        raise ValueError("Fixture writes are limited to a local *_test database")
    from app.database.connection import engine, SessionLocal
    from app.live.database_sink import DatabaseSink
    with engine.connect() as connection:
        verify_connection_identity(connection, target)
    return DatabaseSink(SessionLocal, manifest)


async def run(*, speed=0, repeat=2, persist=False):
    if not 1 <= repeat <= 10:
        raise ValueError("Repeat count must be 1–10")
    policy=LiveAccessPolicy()
    source=load_replay(FIXTURE_PATH,mode=SourceMode.FIXTURE,policy=policy,session_key=1,speed=speed)
    sink=test_database_sink(source.manifest) if persist else MemorySink()
    outputs=[]
    for _ in range(repeat):
        result=await run_with_recovery(lambda:source,sink,normalize_record,policy)
        outputs.append(asdict(result))
    return {"source":source.manifest.session.source,"mode":"synthetic fixture",
        "persistent":persist,"runs":outputs}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speed",type=float,default=0,help="0 = instant, 1 = original timing")
    parser.add_argument("--repeat",type=int,default=2)
    parser.add_argument("--persist-fixture",action="store_true",help="Write only to validated local test database (migrate first)")
    args=parser.parse_args()
    print(json.dumps(asyncio.run(run(speed=args.speed,repeat=args.repeat,persist=args.persist_fixture)),indent=2))


if __name__=="__main__":
    main()
