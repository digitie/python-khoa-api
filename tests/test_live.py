from __future__ import annotations

import os

import pytest

from khoa import (
    BEACH_OBSERVATORIES,
    AsyncKhoaClient,
    BeachIndexPlace,
    KhoaAuthError,
    KhoaClient,
    KhoaRateLimitError,
    MarineIndexPlace,
    OceanBeachInfo,
    aenrich_observatory_addresses,
    afetch_beach_observatories,
    afetch_openapi_info,
)

pytestmark = pytest.mark.live

RUN_LIVE = os.getenv("PYKHOA_RUN_LIVE") == "1"


def require_live() -> None:
    if not RUN_LIVE:
        pytest.skip("set PYKHOA_RUN_LIVE=1 to call real KHOA servers")


def live_client() -> KhoaClient:
    require_live()
    key = os.getenv("DATA_GO_KR_SERVICE_KEY")
    if not key:
        pytest.skip("DATA_GO_KR_SERVICE_KEY is not set")
    return KhoaClient(key)


@pytest.mark.asyncio
async def test_live_portal_openapi_info_keyless():
    require_live()
    payload = await afetch_openapi_info("36")
    assert isinstance(payload, dict)
    assert "observatoryList" in payload
    assert len(payload["observatoryList"]) > 0


@pytest.mark.asyncio
async def test_live_portal_beach_observatories_keyless():
    require_live()
    observatories = await afetch_beach_observatories()
    assert len(observatories) > 0
    first = observatories[0]
    assert first.id
    assert first.name
    assert -90.0 <= first.latitude <= 90.0
    assert -180.0 <= first.longitude <= 180.0


@pytest.mark.asyncio
async def test_live_vortex_smoke():
    client = live_client()

    try:
        page = await client.afetch("vortex", num_of_rows=2)
    except (KhoaAuthError, KhoaRateLimitError) as exc:
        pytest.fail(f"live KHOA key was rejected: {exc}")

    assert page.context is not None
    assert page.context.endpoint == "vortex/GetVortexApiService"
    assert "serviceKey" not in page.context.request_params
    assert page.total_count >= 0
    if page.items:
        assert isinstance(page.items[0], dict)


@pytest.mark.asyncio
async def test_live_roms_smoke():
    client = live_client()

    try:
        page = await client.aroms(ymin=34.0, ymax=34.1, xmin=123.2, xmax=123.3, num_of_rows=2)
    except (KhoaAuthError, KhoaRateLimitError) as exc:
        pytest.fail(f"live KHOA key was rejected: {exc}")

    assert page.context is not None
    assert page.context.endpoint == "roms/GetRomsApiService"
    assert page.total_count >= 0


@pytest.mark.asyncio
async def test_live_beach_index():
    client = live_client()

    try:
        page = await client.abeach_index(num_of_rows=6)
    except (KhoaAuthError, KhoaRateLimitError) as exc:
        pytest.fail(f"live KHOA beach_index key was rejected: {exc}")

    assert page.total_count >= 0
    if page.items:
        place = page.items[0]
        assert isinstance(place, BeachIndexPlace)
        assert place.name
        assert -90.0 <= place.latitude <= 90.0
        assert -180.0 <= place.longitude <= 180.0
        assert len(place.forecasts) > 0


@pytest.mark.asyncio
async def test_live_sea_split_index():
    client = live_client()

    try:
        page = await client.asea_split_index(num_of_rows=4)
    except (KhoaAuthError, KhoaRateLimitError) as exc:
        pytest.fail(f"live KHOA sea_split_index key was rejected: {exc}")

    assert page.total_count >= 0
    if page.items:
        place = page.items[0]
        assert isinstance(place, MarineIndexPlace)
        assert place.index_type == "sea_split_index"
        assert place.name
        assert len(place.forecasts) > 0
        first_forecast = place.forecasts[0]
        assert first_forecast.predicted_on is not None
        assert first_forecast.total_index is not None


@pytest.mark.asyncio
async def test_live_mudflat_index():
    client = live_client()

    try:
        page = await client.amudflat_index(num_of_rows=4)
    except (KhoaAuthError, KhoaRateLimitError) as exc:
        pytest.fail(f"live KHOA mudflat_index key was rejected: {exc}")

    assert page.total_count >= 0
    if page.items:
        place = page.items[0]
        assert isinstance(place, MarineIndexPlace)
        assert place.index_type == "mudflat_index"
        assert place.name
        assert len(place.forecasts) > 0


@pytest.mark.asyncio
async def test_live_oceans_beach_info_and_pagination():
    client = live_client()

    try:
        page = await client.aoceans_beach_info("부산", num_of_rows=3)
    except (KhoaAuthError, KhoaRateLimitError) as exc:
        pytest.fail(f"live oceans_beach_info key was rejected: {exc}")

    assert page.total_count > 0
    assert len(page.items) > 0
    first = page.items[0]
    assert isinstance(first, OceanBeachInfo)
    assert first.sido_name
    assert first.name
    assert first.source_key

    pages = [
        p
        async for p in client.aiter_oceans_beach_info_pages(
            sido_names=["부산"],
            num_of_rows=2,
            max_pages=2,
        )
    ]
    assert len(pages) >= 1
    assert all(len(p.items) > 0 for p in pages)


@pytest.mark.asyncio
async def test_live_aiter_pages_and_async_facade():
    require_live()
    key = os.getenv("DATA_GO_KR_SERVICE_KEY")
    if not key:
        pytest.skip("DATA_GO_KR_SERVICE_KEY is not set")

    async with AsyncKhoaClient(api_key=key) as client:
        pages = [
            page
            async for page in client.iter_pages("beach_index", num_of_rows=2, max_pages=2)
        ]
        assert len(pages) >= 1
        assert len(pages) <= 2


@pytest.mark.asyncio
async def test_live_beach_search_direct():
    require_live()
    direct_key = os.getenv("KHOA_DIRECT_SERVICE_KEY")
    if not direct_key:
        pytest.skip("KHOA_DIRECT_SERVICE_KEY is not set")

    client = live_client()
    result = await client.abeach_search("BCH001", service_key=direct_key)
    assert result.id == "BCH001"
    assert result.name


@pytest.mark.asyncio
async def test_live_vworld_address_enrichment():
    require_live()
    pytest.importorskip("vworld")
    vworld_key = os.getenv("VWORLD_API_KEY")
    if not vworld_key:
        pytest.skip("VWORLD_API_KEY is not set")

    enriched = await aenrich_observatory_addresses(
        BEACH_OBSERVATORIES[:1],
        vworld_api_key=vworld_key,
    )
    assert len(enriched) == 1
    assert enriched[0].id == BEACH_OBSERVATORIES[0].id
