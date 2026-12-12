"""주입 httpx transport(``http_transport``)가 라이브러리 호출을 실어 나르고 닫히지 않는지 본다."""

import httpx
import pytest

from khoa import KhoaClient
from khoa._http import KhoaHttp
from khoa.observatories import afetch_openapi_info

from .conftest import khoa_payload

pytestmark = pytest.mark.asyncio


class RecordingTransport(httpx.AsyncBaseTransport):
    def __init__(self, handler):
        self.inner = httpx.MockTransport(handler)
        self.requests: list[httpx.Request] = []
        self.closed = False

    async def handle_async_request(self, request):
        self.requests.append(request)
        return await self.inner.handle_async_request(request)

    async def aclose(self):
        self.closed = True


async def test_client_calls_go_through_injected_transport_and_it_stays_open():
    transport = RecordingTransport(
        lambda request: httpx.Response(200, json=khoa_payload([{"a": 1}]))
    )
    async with KhoaClient("TEST_KEY", retries=0, http_transport=transport) as client:
        await client.afetch("vortex", num_of_rows=1)
        await client.afetch("vortex", num_of_rows=1)
    assert len(transport.requests) == 2
    request = transport.requests[0]
    assert request.url.host == "apis.data.go.kr"
    assert request.headers["user-agent"].startswith("python-khoa-api/")
    assert not transport.closed


async def test_redirect_follow_up_uses_injected_transport():
    def handler(request):
        if request.url.path.endswith("/final"):
            return httpx.Response(200, json=khoa_payload([{"a": 1}]))
        return httpx.Response(302, headers={"location": "https://apis.data.go.kr/final"})

    transport = RecordingTransport(handler)
    http = KhoaHttp("TEST_KEY", retries=0, http_transport=transport)
    response = await http._request_once("https://apis.data.go.kr/start", {"serviceKey": "K"})
    assert response.status_code == 200
    assert [r.url.path for r in transport.requests] == ["/start", "/final"]


async def test_portal_function_uses_injected_transport():
    transport = RecordingTransport(lambda request: httpx.Response(200, json={"ok": True}))
    payload = await afetch_openapi_info("36", http_transport=transport, retries=0)
    assert payload == {"ok": True}
    assert len(transport.requests) == 1
    assert transport.requests[0].method == "POST"
    assert not transport.closed


async def test_session_and_http_transport_conflict():
    transport = RecordingTransport(lambda request: httpx.Response(200))
    with pytest.raises(ValueError):
        KhoaClient("TEST_KEY", session=httpx.AsyncClient(), http_transport=transport)
    with pytest.raises(ValueError):
        await afetch_openapi_info("36", session=httpx.AsyncClient(), http_transport=transport)


async def test_default_has_no_injected_transport():
    client = KhoaClient("TEST_KEY")
    assert client._http.http_transport is None
    await client.aclose()
