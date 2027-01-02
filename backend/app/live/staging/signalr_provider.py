"""Connect the optional transport to the existing decoder and private stage."""
from contextlib import nullcontext

from app.live.access import SourceMode
from app.live.staging.config import SIGNALR_SOURCE, StageConfig
from app.live.staging.normalize import NormalizedFrame
from app.live.staging.providers import signalr_frames
from app.live.staging.signalr_capture import SignalRCapture
from app.live.staging.signalr_live import LocalSignalRTransport


class LocalLiveSignalRProvider:
    def __init__(self, config: StageConfig, *, transport=None, capture: SignalRCapture | None = None):
        config.require()
        if config.mode != SourceMode.PROVIDER or config.manifest.session.source != SIGNALR_SOURCE:
            raise ValueError("Private SignalR provider configuration required")
        if capture is not None:
            config.policy.require(SourceMode.PROVIDER, persist=True)
            if capture.config != config:
                raise ValueError("Capture scope mismatch")
        self.config = config
        self._live = transport if transport is not None else LocalSignalRTransport(config)
        self.capture = capture

    @property
    def transport(self):
        # BufferedProvider exposes aggregate transport diagnostics only.
        return self

    def diagnostics(self):
        return self._live.diagnostics() | ({"capture": self.capture.diagnostics()}
                                          if self.capture else {})

    async def frames(self):
        self.config.require()
        with self.capture.attempt() if self.capture else nullcontext() as record:
            stream = self._live.envelopes()
            try:
                async for envelope in stream:
                    try:
                        frames = signalr_frames(envelope, self.config.manifest)
                    except (ValueError, KeyError, TypeError, OverflowError, RecursionError, AttributeError):
                        yield NormalizedFrame(self.config.manifest, None)
                        continue
                    if record is not None:
                        record(envelope)
                    for frame in frames:
                        yield frame
            finally:
                await stream.aclose()
