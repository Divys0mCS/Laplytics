"""Start a standalone private demo, historical replay or authorized OpenF1 operator dashboard."""
import argparse
import json
from pathlib import Path

import uvicorn

from app.live.access import SourceMode
from app.live.dashboard_fixture import dashboard_source
from app.live.staging.config import StageConfig,provider_config,replay_config
from app.live.staging.archive import load_archive, ArchivedReplay
from app.live.staging.chunked_playback import prepare_chunked_replay, ChunkedReplay
from app.live.staging.demo import demo_packets
from app.live.staging.server import create_stage_app
from app.live.staging.soak_source import SoakSpec, SyntheticSoak
from app.live.staging.transport import OpenF1Transport


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode",choices=("fixture","soak","provider","replay"),default="fixture")
    parser.add_argument("--manifest",type=Path)
    parser.add_argument("--confirm-private-authorization",action="store_true")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--max-seconds",type=int,default=21600)
    parser.add_argument("--soak-seconds", type=int)
    parser.add_argument("--soak-drivers", type=int)
    parser.add_argument("--soak-hz", type=int)
    parser.add_argument("--gap-at", type=int, action="append", default=[])
    parser.add_argument("--car-data", type=Path)
    parser.add_argument("--location", type=Path)
    parser.add_argument("--position", type=Path)
    parser.add_argument("--replay-speed", type=int, choices=(1, 2, 5, 10))
    parser.add_argument("--chunk", type=Path, action="append", default=[],
                        help="Chronologically ordered authorized replay chunk directory")
    parser.add_argument("--preflight-only", action="store_true",
                        help="Validate chunked replay and report metadata without opening a viewer")
    args=parser.parse_args(argv)
    try:
        if args.mode != "soak" and (any(v is not None for v in
            (args.soak_seconds, args.soak_drivers, args.soak_hz)) or args.gap_at):
            raise ValueError("Soak options require synthetic soak mode")
        if args.mode != "replay" and (any(v is not None for v in
            (args.car_data, args.location, args.position, args.replay_speed))
                or args.chunk or args.preflight_only):
            raise ValueError("Historical archive options require replay mode")
        if args.preflight_only and not args.chunk:
            raise ValueError("Preflight-only requires replay chunks")
        if args.mode=="provider":
            if args.manifest is None:
                raise ValueError("Explicit manifest required")
            config=provider_config(args.manifest,confirm_private_authorization=args.confirm_private_authorization)
            transport=OpenF1Transport(config)
            # Fail before listening if the optional client dependency is absent.
            import paho.mqtt.client
            factory=transport.packets
        elif args.mode == "replay":
            if args.chunk:
                if any(v is not None for v in (args.manifest,args.car_data,args.location,args.position)):
                    raise ValueError("Chunked replay cannot combine separate archive options")
                plan=prepare_chunked_replay(args.chunk,
                    confirm_private_authorization=args.confirm_private_authorization)
                print(json.dumps(plan.summary(),allow_nan=False))
                if args.preflight_only:
                    return 0
                config=plan.config
                source=ChunkedReplay(plan,speed=args.replay_speed or 1)
            else:
                if args.manifest is None or args.car_data is None or args.location is None:
                    raise ValueError("Explicit historical manifest and archives required")
                config = replay_config(args.manifest, confirm_private_authorization=args.confirm_private_authorization)
                archive = load_archive(config, car_data=args.car_data, location=args.location, position=args.position)
                source = ArchivedReplay(archive, speed=args.replay_speed or 1)
            factory = source.packets
        elif args.mode == "soak":
            if args.manifest or args.confirm_private_authorization:
                raise ValueError("Synthetic soak mode needs no private manifest")
            spec = SoakSpec(
                seconds=900 if args.soak_seconds is None else args.soak_seconds,
                drivers=20 if args.soak_drivers is None else args.soak_drivers,
                hz=4 if args.soak_hz is None else args.soak_hz,
                gaps=tuple(args.gap_at), real_time=True)
            source = SyntheticSoak(spec)
            config, factory = source.config, source.packets
        else:
            if args.manifest or args.confirm_private_authorization:
                raise ValueError("Fixture mode needs no private manifest")
            source=dashboard_source(speed=1)
            config=StageConfig(source.manifest,SourceMode.FIXTURE)
            factory=lambda:demo_packets(dashboard_source(speed=1))
        application=create_stage_app(config,factory,port=args.port,max_seconds=args.max_seconds)
    except (ValueError,OSError,ImportError):
        parser.exit(2,"Stage configuration rejected. Check local prerequisites and authorization.\n")
    uvicorn.run(application,host="127.0.0.1",port=args.port,proxy_headers=False,access_log=False,
                ws_max_size=1024,ws_max_queue=1,log_level="warning")


if __name__=="__main__":
    main()
