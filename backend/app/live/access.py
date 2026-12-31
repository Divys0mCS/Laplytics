"""Explicit access policy for planned live sources.

The fixture/replay paths need no provider credentials. Approval is separate
from the historical ENABLE_PUBLIC_OPENF1 setting. No network is opened here.
"""
from dataclasses import dataclass
from enum import StrEnum


class SourceMode(StrEnum):
    FIXTURE = "fixture"
    REPLAY = "replay"
    PROVIDER = "provider"


class LiveAccessDenied(ValueError):
    pass


@dataclass(frozen=True)
class LiveAccessPolicy:
    provider_approved: bool = False
    approval_reference: str = ""
    persistence_approved: bool = False
    public_display_approved: bool = False

    def require(self, mode: SourceMode, *, persist=False, public=False) -> None:
        if not isinstance(mode, SourceMode):
            raise LiveAccessDenied("Unknown live source mode")
        if mode == SourceMode.FIXTURE:
            return
        if not self.provider_approved or not self.approval_reference.strip():
            raise LiveAccessDenied("Document authorized data access before using provider data")
        if persist and not self.persistence_approved:
            raise LiveAccessDenied("Data retention has not been approved")
        if public and not self.public_display_approved:
            raise LiveAccessDenied("Public display has not been approved")
