from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest

from khoa import (
    KhoaAuthError,
    KhoaClient,
    KhoaParseError,
    KhoaRateLimitError,
    KhoaRequestError,
    KhoaServerError,
    MarineIndexForecast,
    Page,
    afetch_openapi_info,
)
from khoa._convert import KST, normalize_service_key, to_float_or_none, to_int_or_none, to_yyyymmdd
from khoa._http import _redact_secret
from khoa.debug import debug_error, redact_sensitive, save_fixture
from khoa.observatories import _nearby_lookup_points
from khoa.pagination import apaginate, apaginate_many

from .conftest import FakeResponse, khoa_payload


def test_redact_secret_masks_raw_and_percent_encoded_variants():
    secret = "abc+def/ghi=="
    encoded = quote(secret, safe="")
    text = f"GET https://apis.data.go.kr/test?serviceKey={encoded}&raw={secret}"

    redacted = _redact_secret(text, secret)

    assert secret not in redacted
    assert encoded not in redacted
    assert redacted.count("[redacted]") == 2


@pytest.mark.asyncio
async def test_http_transport_error_redacts_percent_encoded_service_key():
    secret = "my+secret/key=="
    encoded = quote(secret, safe="")

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed url={request.url}", request=request)

    transport = httpx.MockTransport(handler)
    client = KhoaClient(api_key=secret, retries=0, http_transport=transport)

    with pytest.raises(KhoaRequestError) as excinfo:
        await client.afetch("vortex")

    message = str(excinfo.value)
    assert secret not in message
    assert encoded not in message
    assert "[redacted]" in message


def test_normalize_service_key_unquotes_encoding_key():
    assert normalize_service_key("abc%2Bdef%2Fghi%3D%3D\n") == "abc+def/ghi=="
    assert normalize_service_key("plain_key_123") == "plain_key_123"


def test_debug_redaction_and_save_fixture_path_traversal(tmp_path: Path):
    payload = {
        "vworld_api_key": "VW_SECRET",
        "message": "https://apis.data.go.kr/x?serviceKey=KHOA_SECRET&vworld_api_key=VW2",
    }
    redacted = redact_sensitive(payload)
    assert redacted["vworld_api_key"] == "<REDACTED>"
    assert "KHOA_SECRET" not in redacted["message"]
    assert "VW2" not in redacted["message"]

    err = debug_error(RuntimeError("failed https://example.com/?api_key=TOP_SECRET"))
    assert "TOP_SECRET" not in err["message"]
    assert "<REDACTED>" in err["message"]

    saved_path = save_fixture(
        base_dir=tmp_path,
        function_name="../../escape",
        case_name="case1",
        description="path traversal check",
        input_data={"vworld_api_key": "VW_SECRET"},
        request_data={},
        response_data={},
        parsed_result={"api_key": "PARSED_SECRET"},
        processed_result={"url": "https://x.test/?serviceKey=PROC_SECRET"},
    )
    assert saved_path.resolve().is_relative_to(tmp_path.resolve())
    saved_text = saved_path.read_text(encoding="utf-8")
    assert "VW_SECRET" not in saved_text
    assert "PARSED_SECRET" not in saved_text
    assert "PROC_SECRET" not in saved_text


def test_marine_index_forecast_preserves_grade_strings_and_hhmm_times():
    sea_split_row = {
        "splocPstnNm": "선재도",
        "lat": 37.23593,
        "lot": 126.52131,
        "predcYmd": "2026-12-02",
        "splocBgngDt": "09:00",
        "splocEndDt": "09:18",
        "weather": "흐림",
        "totalIndex": "나쁨",
    }
    forecast = MarineIndexForecast.from_raw(sea_split_row, excluded_keys=("splocPstnNm",))
    assert forecast.total_index == "나쁨"
    assert forecast.starts_at == datetime(2026, 12, 2, 9, 0, tzinfo=KST)
    assert forecast.ends_at == datetime(2026, 12, 2, 9, 18, tzinfo=KST)

    numeric_row = {"predcYmd": "2026-12-02", "totalIndex": "80"}
    numeric_forecast = MarineIndexForecast.from_raw(numeric_row, excluded_keys=())
    assert numeric_forecast.total_index == 80


def test_khoa_client_getattr_rejects_unprefixed_typed_helpers(fake_client_factory):
    client, _session = fake_client_factory(FakeResponse(khoa_payload([])))

    with pytest.raises(AttributeError, match="abeach_index"):
        _ = client.beach_index
    with pytest.raises(AttributeError, match="aroms"):
        _ = client.roms
    with pytest.raises(AttributeError, match="asurfing_index"):
        _ = client.surfing_index

    assert callable(client.vortex)


@pytest.mark.asyncio
async def test_date_string_normalization_and_validation(fake_client_factory):
    client, session = fake_client_factory(FakeResponse(khoa_payload([])))

    await client.afetch("dt_recent", obs_code="DT_0001", req_date="2026-05-07")
    assert session.calls[0]["params"]["reqDate"] == "20260507"

    with pytest.raises(ValueError, match="reqDate"):
        to_yyyymmdd("abcd-ef-gh", field="reqDate")


@pytest.mark.asyncio
async def test_aiter_oceans_beach_info_pages_empty_sido_names_yields_nothing(fake_client_factory):
    client, session = fake_client_factory(FakeResponse({}))

    pages = [page async for page in client.aiter_oceans_beach_info_pages(sido_names=[])]
    assert pages == []
    assert session.calls == []


def test_nearby_lookup_points_sorts_ring_by_distance():
    points = _nearby_lookup_points(35.158, 129.159, (0.001,))
    distances = [item[2] for item in points]
    assert distances == sorted(distances)
    assert distances[0] < distances[-1]


@pytest.mark.asyncio
async def test_afetch_openapi_info_retries_transport_and_maps_status(monkeypatch):
    async def fast_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("khoa.observatories.asyncio.sleep", fast_sleep)

    attempts = 0

    def fail_transport(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ConnectTimeout("timed out", request=request)

    with pytest.raises(KhoaRequestError) as excinfo:
        await afetch_openapi_info(
            "36",
            retries=1,
            http_transport=httpx.MockTransport(fail_transport),
        )
    assert attempts == 2
    assert excinfo.value.retryable is True

    rate_limit_transport = httpx.MockTransport(
        lambda request: httpx.Response(429, text="slow down", headers={"Retry-After": "0"})
    )
    with pytest.raises(KhoaRateLimitError) as rl_exc:
        await afetch_openapi_info("36", retries=1, http_transport=rate_limit_transport)
    assert rl_exc.value.retryable is True

    auth_transport = httpx.MockTransport(lambda request: httpx.Response(403, text="forbidden"))
    with pytest.raises(KhoaAuthError) as auth_exc:
        await afetch_openapi_info("36", retries=0, http_transport=auth_transport)
    assert auth_exc.value.retryable is False


@pytest.mark.asyncio
async def test_xml_error_mapping_and_non_error_xml_raises_parse_error(fake_client_factory):
    auth_xml = """
    <OpenAPI_ServiceResponse>
      <cmmMsgHeader>
        <returnReasonCode>32</returnReasonCode>
        <returnAuthMsg>UNREGISTERED_IP_ERROR</returnAuthMsg>
      </cmmMsgHeader>
    </OpenAPI_ServiceResponse>
    """
    client, _session = fake_client_factory(FakeResponse(ValueError("bad json"), text=auth_xml))
    with pytest.raises(KhoaAuthError) as auth_exc:
        await client.afetch("vortex")
    assert auth_exc.value.retryable is False

    limit_xml = """
    <OpenAPI_ServiceResponse>
      <cmmMsgHeader>
        <returnReasonCode>22</returnReasonCode>
        <returnAuthMsg>LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR</returnAuthMsg>
      </cmmMsgHeader>
    </OpenAPI_ServiceResponse>
    """
    client2, _ = fake_client_factory(FakeResponse(ValueError("bad json"), text=limit_xml))
    with pytest.raises(KhoaRateLimitError) as limit_exc:
        await client2.afetch("vortex")
    assert limit_exc.value.retryable is True

    server_xml = """
    <OpenAPI_ServiceResponse>
      <cmmMsgHeader>
        <returnReasonCode>99</returnReasonCode>
        <returnAuthMsg>INTERNAL</returnAuthMsg>
      </cmmMsgHeader>
    </OpenAPI_ServiceResponse>
    """
    client3, _ = fake_client_factory(FakeResponse(ValueError("bad json"), text=server_xml))
    with pytest.raises(KhoaServerError) as srv_exc:
        await client3.afetch("vortex")
    assert srv_exc.value.retryable is True

    ok_xml = "<response><header><resultCode>00</resultCode></header><body/></response>"
    client4, _ = fake_client_factory(FakeResponse(ValueError("bad json"), text=ok_xml))
    with pytest.raises(KhoaParseError):
        await client4.afetch("vortex", response_type="xml")


@pytest.mark.asyncio
async def test_retry_after_zero_is_honored(monkeypatch):
    sleeps: list[float] = []

    async def record_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr("khoa._http.asyncio.sleep", record_sleep)

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, text="too many", headers={"Retry-After": "0"})
        return httpx.Response(200, json=khoa_payload([]))

    client = KhoaClient(api_key="TEST_KEY", retries=1, http_transport=httpx.MockTransport(handler))
    await client.afetch("vortex")
    assert sleeps == [0.0]


@pytest.mark.asyncio
async def test_beach_search_validation_and_error_redaction(fake_client_factory):
    client, session = fake_client_factory(FakeResponse({}))
    with pytest.raises(KhoaRequestError, match="BeachCode"):
        await client.abeach_search("   ", service_key="DIRECT_SECRET+1=")
    assert session.calls == []

    err_payload = {"result": {"error": "Invalid ServiceKey DIRECT_SECRET+1="}}
    client2, _ = fake_client_factory(FakeResponse(err_payload))
    with pytest.raises(KhoaAuthError) as excinfo:
        await client2.abeach_search("BCH001", service_key="DIRECT_SECRET+1=")
    assert "DIRECT_SECRET+1=" not in str(excinfo.value)
    assert "[redacted]" in str(excinfo.value)


@pytest.mark.asyncio
async def test_zero_required_param_and_custom_service_key_param_stripped():
    captured: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(dict(request.url.params))
        return httpx.Response(200, json=khoa_payload([]))

    client = KhoaClient(
        api_key="TEST_KEY",
        service_key_param="CustomKey",
        http_transport=httpx.MockTransport(handler),
    )
    page = await client.afetch(
        "roms",
        ymin=0.0,
        ymax=1.0,
        xmin=0,
        xmax=1.0,
        CustomKey="LEAK",
        ServiceKey="LEAK2",
    )
    assert page.context is not None
    assert "CustomKey" not in page.context.request_params
    assert "ServiceKey" not in page.context.request_params
    assert captured[0]["ymin"] == "0.0"
    assert captured[0]["xmin"] == "0"


def test_numeric_converters_handle_non_finite_values():
    assert to_int_or_none("inf") is None
    assert to_int_or_none("-inf") is None
    assert to_int_or_none("1e309") is None
    assert to_int_or_none("nan") is None
    assert to_float_or_none("nan") is None
    assert to_float_or_none("inf") is None
    assert to_float_or_none("-inf") is None
    assert to_float_or_none("12.5") == 12.5


@pytest.mark.asyncio
async def test_oceans_beach_info_missing_required_value_raises_parse_error(fake_client_factory):
    payload = {
        "getOceansBeachInfo": {
            "header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"},
            "item": [
                {
                    "sido_nm": "",
                    "gugun_nm": "해운대구",
                    "sta_nm": "해운대",
                    "beach_wid": "50",
                    "beach_len": "1500",
                    "lat": "35.158",
                    "lon": "129.159",
                }
            ],
            "numOfRows": 1,
            "pageNo": 1,
            "totalCount": 1,
        }
    }
    client, _ = fake_client_factory(FakeResponse(payload))
    with pytest.raises(KhoaParseError):
        await client.aoceans_beach_info("부산")


@pytest.mark.asyncio
async def test_pagination_zero_limits_make_no_requests():
    calls = 0

    async def fetch_page(page_no: int) -> Page[int]:
        nonlocal calls
        calls += 1
        return Page[int](items=(page_no,), total_count=10, page_no=page_no, num_of_rows=1)

    assert [p async for p in apaginate(fetch_page, start_page=1, max_pages=0, max_items=None)] == []
    assert [p async for p in apaginate(fetch_page, start_page=1, max_pages=None, max_items=0)] == []
    assert [
        p
        async for p in apaginate_many(
            (fetch_page,), start_page=1, max_pages=0, max_items=None
        )
    ] == []
    assert [
        p
        async for p in apaginate_many(
            (fetch_page,), start_page=1, max_pages=None, max_items=0
        )
    ] == []
    assert calls == 0
