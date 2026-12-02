"""원천 응답 형식 변경(schema drift) 감지 시험."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from khoa import (
    KhoaClient,
    KhoaParseError,
    KhoaSchemaDriftError,
    KhoaSchemaDriftWarning,
)
from khoa._drift import (
    BEACH_INDEX_FIELDS,
    DOC_CATALOG,
    OCEANS_BEACH_INFO_FIELDS,
    ROMS_FIELDS,
    find_drift,
    marine_index_fields,
)

from .conftest import FakeResponse, FakeSession, khoa_payload

SAMPLES: dict[str, Any] = json.loads(
    (Path(__file__).parent / "data" / "khoa_responses_2026-12.json").read_text(encoding="utf-8")
)["responses"]


def _sample(name: str) -> dict[str, Any]:
    return copy.deepcopy(SAMPLES[name])


def _items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = payload["body"]["items"]["item"]
    return items


def _client(*payloads: Any, **kwargs: Any) -> KhoaClient:
    session = FakeSession([FakeResponse(payload) for payload in payloads])
    return KhoaClient(api_key="TEST_KEY", session=session, retries=0, env_file=None, **kwargs)


def test_live_samples_match_parser_aliases() -> None:
    """2026-12-02 실측 표본의 키 집합이 파서 alias와 어긋나지 않는다(현재 진행형 drift 없음)."""

    assert find_drift(_items(SAMPLES["beach_index"]), BEACH_INDEX_FIELDS)[0] == ()
    for service, name_key in (
        ("sea_split_index", "splocPstnNm"),
        ("mudflat_index", "mdftExpcnVlgNm"),
    ):
        expected = marine_index_fields(service, (name_key,))
        assert find_drift(_items(SAMPLES[service]), expected)[0] == (), service
    rows = SAMPLES["oceans_beach_info"]["getOceansBeachInfo"]["item"]
    assert find_drift(rows, OCEANS_BEACH_INFO_FIELDS)[0] == ()


@pytest.mark.asyncio
async def test_live_samples_parse_without_drift() -> None:
    client = _client(
        _sample("beach_index"),
        _sample("sea_split_index"),
        _sample("mudflat_index"),
        _sample("oceans_beach_info"),
    )
    beaches = await client.abeach_index(num_of_rows=6)
    assert beaches.items
    assert beaches.items[0].forecasts[0].max_wave_height_m is not None
    assert (await client.asea_split_index(num_of_rows=4)).items
    assert (await client.amudflat_index(num_of_rows=4)).items
    assert (await client.aoceans_beach_info("부산", num_of_rows=3)).items


@pytest.mark.asyncio
async def test_renamed_name_field_raises_instead_of_dropping_every_row() -> None:
    """장소명 키가 바뀌면 지금까지는 모든 행이 조용히 버려져 빈 페이지가 됐다."""

    payload = _sample("beach_index")
    for row in _items(payload):
        row["bbchNmV2"] = row.pop("bbchNm")
    client = _client(payload)
    with pytest.raises(KhoaSchemaDriftError) as excinfo:
        await client.abeach_index(num_of_rows=6)
    err = excinfo.value
    assert isinstance(err, KhoaParseError)
    assert err.endpoint == "fcstBeachv2/GetFcstBeachApiServicev2"
    assert err.service == "beach_index"
    assert err.missing_fields == (("name", ("bbchNm", "beachName", "placeName")),)
    assert err.unknown_keys == ("bbchNmV2",)
    assert err.failure_kind == "parse"
    assert err.retryable is False
    # 값은 메시지에 싣지 않는다.
    assert _items(payload)[0]["bbchNmV2"] not in str(err)


@pytest.mark.asyncio
async def test_renamed_value_field_raises() -> None:
    payload = _sample("beach_index")
    for row in _items(payload):
        row["avgWtemp"] = row.pop("avgWtem")
    with pytest.raises(KhoaSchemaDriftError, match="avgWtem"):
        await _client(payload).abeach_index(num_of_rows=6)


@pytest.mark.asyncio
async def test_null_value_is_not_drift() -> None:
    payload = _sample("beach_index")
    for row in _items(payload):
        row["totalIndex"] = None
        row["opnStat"] = ""
    page = await _client(payload).abeach_index(num_of_rows=6)
    assert all(f.total_index is None for place in page.items for f in place.forecasts)


@pytest.mark.asyncio
async def test_key_missing_on_some_rows_is_sparse_not_drift() -> None:
    payload = _sample("mudflat_index")
    del _items(payload)[0]["weather"]
    page = await _client(payload).amudflat_index(num_of_rows=4)
    assert page.items


@pytest.mark.asyncio
async def test_exclude_param_narrows_the_check() -> None:
    payload = _sample("beach_index")
    for row in _items(payload):
        del row["avgArtmp"]
    page = await _client(payload).abeach_index(num_of_rows=6, exclude="avgArtmp")
    assert page.items


@pytest.mark.asyncio
async def test_oceans_beach_info_drift_raises_parse_error() -> None:
    payload = _sample("oceans_beach_info")
    for row in payload["getOceansBeachInfo"]["item"]:
        row["beachWidth"] = row.pop("beach_wid")
    with pytest.raises(KhoaSchemaDriftError) as excinfo:
        await _client(payload).aoceans_beach_info("부산", num_of_rows=3)
    assert excinfo.value.missing_fields == (("beach_width_m", ("beachWid", "beach_wid")),)


@pytest.mark.asyncio
async def test_missing_items_envelope_with_total_count_is_drift() -> None:
    payload = _sample("beach_index")
    payload["body"]["records"] = payload["body"].pop("items")
    with pytest.raises(KhoaSchemaDriftError) as excinfo:
        await _client(payload).afetch("beach_index", num_of_rows=6)
    assert excinfo.value.missing_fields == (("items", ("items", "item")),)
    assert "records" in excinfo.value.unknown_keys


@pytest.mark.asyncio
async def test_empty_result_is_not_drift() -> None:
    page = await _client(khoa_payload(None, result_code="03")).afetch("vortex")
    assert page.items == ()
    page = await _client(khoa_payload([], total_count=0)).afetch("vortex")
    assert page.items == ()


@pytest.mark.asyncio
async def test_page_past_the_end_is_not_drift() -> None:
    payload = khoa_payload([], page_no=3, num_of_rows=10, total_count=20)
    page = await _client(payload).afetch("vortex", page_no=3)
    assert page.items == ()


@pytest.mark.asyncio
async def test_beach_search_unverified_field_drift_only_warns() -> None:
    payload = {
        "result": {
            "meta": {"beach_code": "BCH001", "beach_name": "해운대"},
            "data": [{"tide": None, "wtr_temp": "16.2", "wind_speed": "2", "wind_direct": "S",
                      "obs_time": "2026-05-13 18:40"}],
        }
    }
    with pytest.warns(KhoaSchemaDriftWarning, match=r"water_temp\)\[미검증\]"):
        result = await _client(payload).abeach_search("BCH001", service_key="DIRECT")
    assert result.observations[0].water_temperature_c is None


def test_alias_tables_mark_doc_only_fields_unverified() -> None:
    assert all(spec.verified for spec in BEACH_INDEX_FIELDS.values())
    assert all(spec.verified for spec in OCEANS_BEACH_INFO_FIELDS.values())
    assert not any(spec.verified for spec in ROMS_FIELDS.values())
    assert all(spec.source == DOC_CATALOG for spec in ROMS_FIELDS.values())
    for service in ("fishing_index", "seasickness_index", "skin_scuba_index", "surfing_index",
                    "sea_trip_index"):
        assert not any(spec.verified for spec in marine_index_fields(service, ("x",)).values())
    for service in ("sea_split_index", "mudflat_index"):
        assert all(spec.verified for spec in marine_index_fields(service, ("x",)).values())


@pytest.mark.asyncio
async def test_unverified_roms_field_drift_warns_by_default() -> None:
    rows = [{"predcDt": "2024-11-01 00:00:00", "lat": "39.1", "lot": "118.0", "crdir": "99",
             "crsp": "0.07", "wtemp": "15.4"}]
    with pytest.warns(KhoaSchemaDriftWarning, match="wtem"):
        page = await _client(khoa_payload(rows)).aroms(ymin=34, ymax=35, xmin=123, xmax=124)
    assert page.items[0].water_temperature_c is None


@pytest.mark.asyncio
async def test_unverified_leisure_index_drift_warns_by_default() -> None:
    rows = [{"surfPlcNm": "중문", "lat": "33.2", "lot": "126.4", "predcYmd": "2026-12-02",
             "totalIdx": "3"}]
    with pytest.warns(KhoaSchemaDriftWarning, match="totalIndex"):
        page = await _client(khoa_payload(rows)).asurfing_index()
    assert page.items[0].forecasts[0].total_index is None


@pytest.mark.asyncio
async def test_verified_and_unverified_missing_together_raises_with_both() -> None:
    payload = _sample("sea_split_index")
    for row in _items(payload):
        row["splocPstnNm2"] = row.pop("splocPstnNm")
    with pytest.raises(KhoaSchemaDriftError, match="splocPstnNm"):
        await _client(payload).asea_split_index(num_of_rows=4)


@pytest.mark.asyncio
async def test_warn_mode_warns_and_parses() -> None:
    payload = _sample("beach_index")
    for row in _items(payload):
        del row["maxWspd"]
    client = _client(payload, schema_drift="warn")
    with pytest.warns(KhoaSchemaDriftWarning, match="maxWspd"):
        page = await client.abeach_index(num_of_rows=6)
    assert page.items[0].forecasts[0].max_wind_speed_m_s is None


def test_invalid_schema_drift_mode_rejected() -> None:
    with pytest.raises(ValueError):
        KhoaClient(api_key="TEST_KEY", env_file=None, schema_drift="off")  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_oceans_beach_info_renamed_item_envelope_is_drift() -> None:
    payload = _sample("oceans_beach_info")
    body = payload["getOceansBeachInfo"]
    body["beachList"] = body.pop("item")
    assert body["totalCount"] > 0
    with pytest.raises(KhoaSchemaDriftError) as excinfo:
        await _client(payload).aoceans_beach_info("부산", num_of_rows=3)
    assert excinfo.value.missing_fields == (("items", ("items", "item")),)
    assert "beachList" in excinfo.value.unknown_keys


@pytest.mark.asyncio
async def test_beach_search_renamed_data_warns_instead_of_silent_empty() -> None:
    payload = {"result": {"meta": {"beach_code": "BCH001"}, "observations": []}}
    with pytest.warns(KhoaSchemaDriftWarning, match="data"):
        result = await _client(payload).abeach_search("BCH001", service_key="DIRECT")
    assert result.observations == ()


@pytest.mark.asyncio
async def test_no_data_result_code_with_stale_total_count_is_not_drift() -> None:
    page = await _client(khoa_payload(None, result_code="03", total_count=5)).afetch("vortex")
    assert page.items == ()
    payload = {"getOceansBeachInfo": {"header": {"code": "03", "message": "NODATA_ERROR"},
                                      "numOfRows": 10, "pageNo": 1, "totalCount": 5}}
    beaches = await _client(payload).aoceans_beach_info("서울")
    assert beaches.items == ()


@pytest.mark.asyncio
async def test_drift_warning_points_at_the_caller() -> None:
    payload = _sample("beach_index")
    for row in _items(payload):
        del row["maxWspd"]
    with pytest.warns(KhoaSchemaDriftWarning) as record:
        await _client(payload, schema_drift="warn").abeach_index(num_of_rows=6)
    assert record[0].filename == __file__
