"""OpenF1's documented HTTPS username/password exchange, private stage only.

Only aggregate counters are exposed. Never log request/response bodies,
credentials, token values or provider exception text.
"""
import asyncio
from dataclasses import dataclass, field
import json
from time import monotonic

import httpx

TOKEN_URL="https://api.openf1.org/token"
MAX_RESPONSE=16*1024
MAX_TOKEN_LENGTH=8192


class OAuthRejected(ValueError):
    """Credential rejection or invalid token response; no automatic fallback."""


class OAuthUnavailable(ConnectionError):
    """Temporary token service outage."""


@dataclass(frozen=True)
class OpenF1Credentials:
    username: str=field(repr=False)
    password: str=field(repr=False)

    def __post_init__(self):
        if (not isinstance(self.username,str) or not isinstance(self.password,str)
            or not self.username.strip() or not self.password.strip()
            or len(self.username)>512 or len(self.password)>4096):
            raise ValueError("Complete valid OpenF1 credentials required")


@dataclass(frozen=True)
class TokenLease:
    value: str=field(repr=False)
    expires_at: float
    refresh_at: float


def token_lease(document, *, started):
    if not isinstance(document,dict):
        raise OAuthRejected("Invalid OpenF1 token response")
    token=document.get("access_token")
    ttl=document.get("expires_in")
    if type(ttl) is str and ttl.isascii() and ttl.isdigit() and len(ttl)<=6:
        ttl=int(ttl)
    if (not isinstance(token,str) or not 0<len(token)<=MAX_TOKEN_LENGTH
        or not token.isascii() or any(c.isspace() or ord(c)<33 or ord(c)>126 for c in token)
        or type(ttl) is not int or not 10<=ttl<=86400
        or not isinstance(document.get("token_type"),str)
        or document["token_type"].lower()!="bearer"):
        raise OAuthRejected("Invalid OpenF1 token response")
    # Use request start as a conservative expiry anchor, not response time.
    lead=min(60,max(1,ttl*.1))
    return TokenLease(token,started+ttl,started+ttl-lead)


async def exchange_token(credentials: OpenF1Credentials, *, transport=None):
    """One bounded TLS request. The transport override is for offline tests."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10,connect=5),
                follow_redirects=False,trust_env=False,transport=transport) as client:
            async with client.stream("POST",TOKEN_URL,
                    data={"username":credentials.username,"password":credentials.password},
                    headers={"Accept":"application/json"}) as response:
                if response.status_code in (408,429) or 500<=response.status_code<=599:
                    raise OAuthUnavailable("OpenF1 token service unavailable")
                if response.status_code!=200:
                    raise OAuthRejected("OpenF1 token exchange rejected")
                raw=bytearray()
                async for chunk in response.aiter_bytes():
                    if len(raw)+len(chunk)>MAX_RESPONSE:
                        raise OAuthRejected("Invalid OpenF1 token response")
                    raw.extend(chunk)
                try:
                    return json.loads(raw)
                except (ValueError,UnicodeError,RecursionError):
                    raise OAuthRejected("Invalid OpenF1 token response") from None
    except (httpx.HTTPError,OSError):
        raise OAuthUnavailable("OpenF1 token service unavailable") from None


class OpenF1TokenManager:
    """Cache an opaque token and renew before expiry; no persistent credentials."""
    def __init__(self, credentials, *, exchange=exchange_token, clock=monotonic, sleep=asyncio.sleep):
        self.credentials=credentials
        self._exchange,self.clock,self.sleep=exchange,clock,sleep
        self._lease=None
        self._lock=asyncio.Lock()
        self._counts=dict(acquisitions=0,refreshes=0,temporary_failures=0,rejections=0)

    def diagnostics(self):
        return dict(self._counts)

    async def _request(self, *, refresh):
        started=self.clock()
        try:
            # Bound total exchange time, not just individual socket operations.
            async with asyncio.timeout(12):
                document=await self._exchange(self.credentials)
            lease=token_lease(document,started=started)
            if self.clock()>=lease.expires_at:
                raise OAuthUnavailable("OpenF1 token expired during exchange")
        except (OAuthUnavailable,TimeoutError):
            self._counts["temporary_failures"]+=1
            raise OAuthUnavailable("OpenF1 token service unavailable") from None
        except OAuthRejected:
            self._counts["rejections"]+=1
            raise
        self._lease=lease
        self._counts["refreshes" if refresh else "acquisitions"]+=1
        return lease

    async def acquire(self):
        async with self._lock:
            if self._lease is not None and self.clock()<self._lease.expires_at:
                return self._lease
            return await self._request(refresh=self._lease is not None)

    async def renew(self, lease):
        """Background renewer for one connection. Retry temporary failures only."""
        await self.sleep(max(0,lease.refresh_at-self.clock()))
        delay=1
        while self.clock()<lease.expires_at:
            try:
                async with self._lock:
                    if self._lease is not lease and self._lease is not None and self.clock()<self._lease.expires_at:
                        return self._lease
                    return await self._request(refresh=True)
            except OAuthUnavailable:
                await self.sleep(max(0,min(delay,lease.expires_at-self.clock())))
                delay=min(15,delay*2)
        raise OAuthUnavailable("OpenF1 token expired before renewal")
