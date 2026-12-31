"""Start a standalone private demo or authorized OpenF1 operator dashboard."""
import argparse
from pathlib import Path

import uvicorn

from app.live.access import SourceMode
from app.live.dashboard_fixture import dashboard_source
from app.live.staging.config import StageConfig,provider_config
from app.live.staging.demo import demo_packets
from app.live.staging.server import create_stage_app
from app.live.staging.transport import OpenF1Transport


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode",choices=("fixture","provider"),default="fixture")
    parser.add_argument("--manifest",type=Path)
    parser.add_argument("--confirm-private-authorization",action="store_true")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--max-seconds",type=int,default=21600)
    args=parser.parse_args(argv)
    try:
        if args.mode=="provider":
            if args.manifest is None:
                raise ValueError("Explicit manifest required")
            config=provider_config(args.manifest,confirm_private_authorization=args.confirm_private_authorization)
            transport=OpenF1Transport(config)
            # Fail before listening if the optional client dependency is absent.
            import paho.mqtt.client
            factory=transport.packets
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
