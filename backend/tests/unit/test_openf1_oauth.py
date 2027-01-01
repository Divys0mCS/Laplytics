"""Offline token and renewal tests; HTTP and MQTT transport are mocked."""
import asyncio
from dataclasses import replace
from urllib.parse import parse_qs

import httpx
import pytest

from app.live.access import SourceMode
from app.live.staging.config import StageConfig,provider_config
from app.live.staging.lifecycle import StageReport,run_stage
from app.live.staging.oauth import (OpenF1Credentials,OpenF1TokenManager,OAuthRejected,
    OAuthUnavailable,exchange_token,token_lease,TOKEN_URL)
from app.live.staging.providers import OpenF1Provider,BufferedProvider
from app.live.staging.transport import TransportRotated,TransportRejected
from test_ingestion_providers import configuration,FakeWssClient


CREDS=OpenF1Credentials("fictional-user","fictional-password")


def response(token="fictional-token",ttl="3600"):
    return {"access_token":token,"expires_in":ttl,"token_type":"bearer"}


def test_documented_exchange_is_form_post_and_does_not_follow_redirects():
    async def run():
        seen=[]
        def handler(request):
            seen.append(request.url)
            assert str(request.url)==TOKEN_URL and request.method=="POST"
            assert parse_qs(request.content.decode())=={"username":["fictional-user"],"password":["fictional-password"]}
            return httpx.Response(200,json=response())
        result=await exchange_token(CREDS,transport=httpx.MockTransport(handler))
        assert result==response() and len(seen)==1
        def redirect(request):
            return httpx.Response(302,headers={"location":"https://example.invalid"})
        with pytest.raises(OAuthRejected,match="rejected"):
            await exchange_token(CREDS,transport=httpx.MockTransport(redirect))
        for status in (408,429,500,503):
            with pytest.raises(OAuthUnavailable):
                await exchange_token(CREDS,transport=httpx.MockTransport(lambda _:httpx.Response(status,text="fake private body")))
        with pytest.raises(OAuthRejected) as exc:
            await exchange_token(CREDS,transport=httpx.MockTransport(lambda _:httpx.Response(401,text="fake private body")))
        assert "fake private body" not in str(exc.value)
        with pytest.raises(OAuthRejected):
            await exchange_token(CREDS,transport=httpx.MockTransport(lambda _:httpx.Response(200,content=b"x"*17000)))
    asyncio.run(run())


@pytest.mark.parametrize("doc",[
    None,{},response("",3600),response("bad token",3600),response("a"*8193,3600),
    response("ok",True),response("ok",0),response("ok","NaN"),
    response("ok","99999999"),response("ok",3600)|{"token_type":"unknown"},
])
def test_invalid_token_response_rejected(doc):
    with pytest.raises(OAuthRejected):token_lease(doc,started=0)


def test_token_expiry_and_secret_free_config(tmp_path):
    c=configuration(SourceMode.PROVIDER)
    path=tmp_path/"manifest.json";path.write_text(c.manifest.model_dump_json())
    env={"OPENF1_USERNAME":"fictional-user","OPENF1_PASSWORD":"fictional-password",
         "OPENF1_ACCESS_TOKEN":"static-fallback","LAPLYTICS_LIVE_APPROVAL_REFERENCE":"fixture"}
    cfg=provider_config(path,confirm_private_authorization=True,env=env)
    assert cfg.credentials==CREDS and cfg.token==""
    assert all(s not in repr(cfg) for s in ("fictional-user","fictional-password","static-fallback"))
    with pytest.raises(ValueError):
        provider_config(path,confirm_private_authorization=True,env=env|{"OPENF1_PASSWORD":""})
    with pytest.raises(ValueError):
        provider_config(path,confirm_private_authorization=False,env=env)
    with pytest.raises(ValueError):
        replace(configuration(),credentials=CREDS).require()
    static=provider_config(path,confirm_private_authorization=True,env={"OPENF1_ACCESS_TOKEN":"static-fallback",
        "LAPLYTICS_LIVE_APPROVAL_REFERENCE":"fixture"})
    assert static.token=="static-fallback" and static.credentials is None
    lease=token_lease(response(),started=5)
    assert lease.expires_at==3605 and lease.refresh_at==3545 and "fictional-token" not in repr(lease)


def test_manager_refresh_retry_and_expiry_with_virtual_clock():
    async def run():
        clock=[0.];delays=[];calls=[]
        async def sleep(delay):delays.append(delay);clock[0]+=delay
        async def exchange(credentials):
            assert credentials==CREDS
            calls.append(1)
            if len(calls)==2:raise OAuthUnavailable("private body")
            return response("first" if len(calls)==1 else "second",60)
        manager=OpenF1TokenManager(CREDS,exchange=exchange,clock=lambda:clock[0],sleep=sleep)
        first=await manager.acquire()
        assert await manager.acquire() is first and len(calls)==1
        new=await manager.renew(first)
        assert new.value=="second" and delays==[54,1] and await manager.acquire() is new
        assert manager.diagnostics()=={"acquisitions":1,"refreshes":1,"temporary_failures":1,"rejections":0}
        assert "second" not in str(manager.diagnostics())
    asyncio.run(run())


def test_wss_background_rotation_uses_new_token_and_closes_old_connection():
    async def run():
        config=replace(configuration(SourceMode.PROVIDER),token="",credentials=CREDS)
        now=[0.];renew_gate=asyncio.Queue();issued=[];clients=[];tokens=[]
        async def sleep(delay):
            await renew_gate.get()
            now[0]+=delay
        async def exchange(_):
            token=f"mock-{len(issued)+1}";issued.append(token);return response(token,60)
        manager=OpenF1TokenManager(CREDS,exchange=exchange,clock=lambda:now[0],sleep=sleep)
        class Client(FakeWssClient):
            def username_pw_set(self,username,password):tokens.append(password)
        def factory():
            c=Client(config);clients.append(c);return c
        provider=BufferedProvider(OpenF1Provider(config,client_factory=factory,token_manager=manager))
        stream=provider.frames()
        first=await asyncio.wait_for(anext(stream),2)
        assert first.value is not None
        renew_gate.put_nowait(True)
        with pytest.raises(TransportRotated):
            await asyncio.wait_for(anext(stream),2)
        second=provider.frames()
        assert (await asyncio.wait_for(anext(second),2)).value is not None
        await second.aclose()
        assert tokens==["mock-1","mock-2"] and len(issued)==2
        assert all(c.closed for c in clients)
        assert provider.diagnostics()["transport"]["oauth"]["refreshes"]==1
        assert "mock-1" not in str(provider.diagnostics())
    asyncio.run(run())


def test_renewal_rejection_stops_without_falling_back():
    async def run():
        cfg=replace(configuration(SourceMode.PROVIDER),token="",credentials=CREDS)
        clock=[0.];gate=asyncio.Event();calls=[]
        async def sleep(delay):
            await gate.wait();clock[0]+=delay
        async def exchange(_):
            calls.append(1)
            if len(calls)>1:raise OAuthRejected("private credentials")
            return response("mock",60)
        manager=OpenF1TokenManager(CREDS,exchange=exchange,clock=lambda:clock[0],sleep=sleep)
        class Client(FakeWssClient):
            def username_pw_set(self,username,password):assert password=="mock"
        c=Client(cfg)
        stream=OpenF1Provider(cfg,client_factory=lambda:c,token_manager=manager).frames()
        await anext(stream);gate.set()
        with pytest.raises(TransportRejected) as exc:
            await asyncio.wait_for(anext(stream),2)
        assert "private credentials" not in str(exc.value) and c.closed
    asyncio.run(run())


def test_planned_rotations_do_not_exhaust_three_retry_budget():
    async def run():
        cfg=replace(configuration(SourceMode.PROVIDER),token="",credentials=CREDS)
        report=StageReport();gaps=[];closed=[]
        async def source():
            try:
                yield report.attempts
                if report.attempts<=4:raise TransportRotated("renewed")
            finally:
                closed.append(True)
        await run_stage(cfg,source,lambda _:None,lambda:gaps.append(True),report,max_retries=0,max_seconds=2)
        assert report.status=="stopped" and report.attempts==5 and report.retries==0
        assert report.credential_rotations==4 and report.gap_count==4 and len(gaps)==4 and len(closed)==5
    asyncio.run(run())
