"""Select a private ingestion backend without changing the public WebSocket.

INGESTION_MODE=replay | openf1 | authorized_live. Real OpenF1 requires
explicit authorization and an active scoped manifest. Real SignalR also
requires ENABLE_LOCAL_LIVE_SIGNALR=true. Replay delegates to the existing historical stage CLI.
"""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

import uvicorn

from app.live.access import SourceMode
from app.live.dashboard_fixture import dashboard_source
from app.live.signalr_fixture import fixture_envelope
from app.live.staging.config import StageConfig,provider_config,signalr_config
from app.live.staging.demo import demo_packets
from app.live.staging.providers import (
    IngestionMode,ingestion_mode,PacketProvider,OpenF1Provider,
    AuthorizedSignalRProvider,BufferedProvider,
)
from app.live.staging.server import create_stage_app
from scripts import run_live_stage


async def signalr_fixture():
    async for raw in dashboard_source(speed=1).events():
        if raw.topic in ("car_data","location"):
            yield fixture_envelope(raw,received_at=datetime.now(timezone.utc))


def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    try:
        mode=ingestion_mode()
    except ValueError:
        raise SystemExit("Invalid INGESTION_MODE; choose replay, openf1 or authorized_live") from None
    if mode==IngestionMode.REPLAY:
        # Append the selected mode so CLI options cannot silently override it.
        return run_live_stage.main(argv+["--mode","replay"])
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("--fixture",action="store_true",help="Fictional offline adapter exercise")
    parser.add_argument("--manifest",type=Path)
    parser.add_argument("--confirm-private-authorization",action="store_true")
    parser.add_argument("--record-signalr",action="store_true",help="Write private validated SignalR captures")
    parser.add_argument("--confirm-signalr-recording-authorization",action="store_true")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--max-seconds",type=int,default=21600)
    args=parser.parse_args(argv)
    try:
        if args.record_signalr or args.confirm_signalr_recording_authorization:
            if (args.fixture or mode != IngestionMode.AUTHORIZED_LIVE
                    or not (args.record_signalr and args.confirm_signalr_recording_authorization)):
                raise ValueError("SignalR recording needs live mode and separate retention approval")
        if args.fixture:
            if args.manifest or args.confirm_private_authorization:
                raise ValueError("Fixture mode cannot use private provider configuration")
            config=StageConfig(dashboard_source().manifest,SourceMode.FIXTURE)
            provider=(PacketProvider(config,lambda:demo_packets(dashboard_source(speed=1)))
                      if mode==IngestionMode.OPENF1 else AuthorizedSignalRProvider(config,signalr_fixture))
        elif mode==IngestionMode.AUTHORIZED_LIVE:
            if args.manifest is None:
                raise ValueError("An explicit approved active SignalR manifest is required")
            config = signalr_config(args.manifest,
                confirm_private_authorization=args.confirm_private_authorization,
                confirm_recording_authorization=args.confirm_signalr_recording_authorization)
            from app.live.staging.signalr_provider import LocalLiveSignalRProvider
            from app.live.staging.signalr_capture import SignalRCapture
            provider = LocalLiveSignalRProvider(config,
                capture=SignalRCapture(config) if args.record_signalr else None)
        else:
            if args.manifest is None:
                raise ValueError("An explicit approved active manifest is required")
            config=provider_config(args.manifest,confirm_private_authorization=args.confirm_private_authorization)
            import paho.mqtt.client  # fail before opening a viewer if dependency is absent
            provider=OpenF1Provider(config)
        buffered=BufferedProvider(provider)
        def diagnostics():
            return {"selected_adapter":mode.value,"offline_fixture":args.fixture,**buffered.diagnostics()}
        app=create_stage_app(config,buffered.frames,port=args.port,max_seconds=args.max_seconds,
                             ingestion_diagnostics=diagnostics)
    except (ValueError,OSError,ImportError):
        parser.exit(2,"Ingestion configuration rejected: verify mode, authorization and local prerequisites.\n")
    uvicorn.run(app,host="127.0.0.1",port=args.port,proxy_headers=False,access_log=False,
                ws_max_size=1024,ws_max_queue=1,log_level="warning")


if __name__=="__main__":
    main()
