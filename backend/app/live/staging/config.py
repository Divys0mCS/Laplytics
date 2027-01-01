"""Explicit private provider scope. A declaration is not a license check."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.discovery import SessionManifest
from app.live.staging.oauth import OpenF1Credentials

OPENF1_SOURCE = "openf1:live-v1"
REPLAY_SOURCE = "openf1:historical-v1"
REPLAY_GRACE = timedelta(minutes=30)
MAX_MANIFEST_BYTES = 256 * 1024


@dataclass(frozen=True)
class StageConfig:
    manifest: SessionManifest
    mode: SourceMode
    policy: LiveAccessPolicy = field(default_factory=LiveAccessPolicy, repr=False)
    token: str = field(default="", repr=False)
    credentials: OpenF1Credentials | None = field(default=None,repr=False)

    def require(self, *, now: datetime | None = None):
        self.policy.require(self.mode)
        source = self.manifest.session.source
        if self.mode == SourceMode.FIXTURE:
            if not source.startswith("fixture:") or self.token or self.credentials is not None:
                raise ValueError("Invalid synthetic stage scope")
        elif self.mode == SourceMode.PROVIDER:
            now = now or datetime.now(timezone.utc)
            if (source != OPENF1_SOURCE or not (self.token.strip() or self.credentials is not None)
                or len(self.token)>8192 or (self.token and self.credentials is not None)
                or (self.credentials is not None and not isinstance(self.credentials,OpenF1Credentials))
                or now.utcoffset() is None or not self.manifest.session.starts_at<=now<=self.manifest.session.ends_at):
                raise ValueError("Authorized token and active explicit OpenF1 session required")
        elif self.mode == SourceMode.REPLAY:
            now = now or datetime.now(timezone.utc)
            if (source != REPLAY_SOURCE or self.token or self.credentials is not None or now.utcoffset() is None
                or now < self.manifest.session.ends_at + REPLAY_GRACE):
                raise ValueError("Completed authorized historical session required")
        else:
            raise ValueError("Unsupported staging source mode")


def provider_config(path: Path, *, confirm_private_authorization: bool, env=None,
                    now: datetime | None=None) -> StageConfig:
    if confirm_private_authorization is not True:
        raise ValueError("Confirm private provider access and live processing authorization first")
    env = os.environ if env is None else env
    reference=env.get("LAPLYTICS_LIVE_APPROVAL_REFERENCE","")
    token=env.get("OPENF1_ACCESS_TOKEN","")
    username=env.get("OPENF1_USERNAME","")
    password=env.get("OPENF1_PASSWORD","")
    credentials=None
    if username or password:
        credentials=OpenF1Credentials(username,password)
        token=""  # credentials take precedence; never fall back after rejection
    policy=LiveAccessPolicy(provider_approved=True,approval_reference=reference)
    policy.require(SourceMode.PROVIDER)
    with path.open("rb") as file:
        raw=file.read(MAX_MANIFEST_BYTES+1)
    if len(raw)>MAX_MANIFEST_BYTES:
        raise ValueError("Session manifest too large")
    manifest=SessionManifest.model_validate_json(raw,strict=True)
    config=StageConfig(manifest,SourceMode.PROVIDER,policy,token,credentials)
    config.require(now=now)
    return config

def replay_config(path: Path, *, confirm_private_authorization: bool, env=None,
                  now: datetime | None = None) -> StageConfig:
    """Use local archival material only; never read or use a provider token."""
    if confirm_private_authorization is not True:
        raise ValueError("Confirm authorized private historical processing first")
    env = os.environ if env is None else env
    policy = LiveAccessPolicy(provider_approved=True,
                              approval_reference=env.get("LAPLYTICS_REPLAY_APPROVAL_REFERENCE", ""))
    policy.require(SourceMode.REPLAY)
    with path.open("rb") as file:
        raw = file.read(MAX_MANIFEST_BYTES + 1)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError("Session manifest too large")
    manifest = SessionManifest.model_validate_json(raw, strict=True)
    config = StageConfig(manifest, SourceMode.REPLAY, policy)
    config.require(now=now)
    return config
