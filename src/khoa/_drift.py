"""원천 응답 형식 변경(schema drift) 감지.

키 부재와 값 비어 있음을 구분한다. 원천이 키를 보냈는데 값이 빈 것(`""`, null)은 정상 None이다.
응답(페이지)의 행이 1개 이상일 때, 파서가 읽는 필드의 alias가 **모든 행에서** 하나도 없으면
원천이 필드 이름을 바꾸거나 뺀 것으로 보고 `KhoaSchemaDriftError`를 낸다. 일부 행에서만 없는
것은 희소 필드로 정상이다. 처음 보는 새 키만으로는 실패하지 않고 메시지에만 싣는다.

표는 typed 파서(`models.py`·`client.py`)가 실제로 읽는 키를 그대로 옮긴 것이다. 파서의 alias를
바꾸면 이 표도 같이 바꾼다.
"""

from __future__ import annotations

import warnings
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from .exceptions import KhoaSchemaDriftError, KhoaSchemaDriftWarning

SchemaDriftMode = Literal["raise", "warn"]
SCHEMA_DRIFT_MODES: tuple[SchemaDriftMode, ...] = ("raise", "warn")
FieldAliases = Mapping[str, tuple[str, ...]]

MAX_UNKNOWN_KEYS = 10

_LATITUDE = ("lat", "latitude")
_LONGITUDE = ("lot", "lon", "longitude")

ROMS_FIELDS: FieldAliases = {
    "predicted_at": ("predcDt",),
    "latitude": ("lat",),
    "longitude": ("lot",),
    "current_direction_deg": ("crdir",),
    "current_speed_cm_s": ("crsp",),
    "water_temperature_c": ("wtem",),
}

# 2026-12-02 실측 해수욕지수 행 키 = 아래 11개와 정확히 같다.
# `placeCode`·`beachCode`·`obsvtrId`(장소 ID)는 실측 응답에 없어 검사하지 않는다.
# ID는 내장 해수욕장 목록과 이름·좌표로 맞춰 채운다.
BEACH_INDEX_FIELDS: FieldAliases = {
    "name": ("bbchNm", "beachName", "placeName"),
    "latitude": _LATITUDE,
    "longitude": _LONGITUDE,
    "predicted_on": ("predcYmd",),
    "forecast_period": ("predcNoonSeCd",),
    "max_wave_height_m": ("maxWvhgt",),
    "average_water_temperature_c": ("avgWtem",),
    "average_air_temperature_c": ("avgArtmp",),
    "max_wind_speed_m_s": ("maxWspd",),
    "open_status": ("opnStat",),
    "total_index": ("totalIndex",),
}

_TOTAL_INDEX: FieldAliases = {"total_index": ("totalIndex",)}

# 장소명·좌표·예보일은 모든 레저 지수 공통이다. 나머지는 지수마다 원천이 보내는 필드다.
# sea_split·mudflat은 2026-12-02 실측, 나머지는 서비스 카탈로그 `response_fields`
# (원천 문서) 기준이다.
# 지수별 측정값(`avgWvhgt` 등)은 열린 `metrics` dict로 가므로 검사하지 않는다.
MARINE_INDEX_EXTRA_FIELDS: Mapping[str, FieldAliases] = {
    "sea_split_index": {
        "starts_at": ("splocBgngDt",),
        "ends_at": ("splocEndDt",),
        "weather": ("weather",),
        **_TOTAL_INDEX,
    },
    "fishing_index": {"target_name": ("seafsTgfshNm",), **_TOTAL_INDEX},
    "seasickness_index": dict(_TOTAL_INDEX),
    "skin_scuba_index": dict(_TOTAL_INDEX),
    "mudflat_index": {
        "starts_at": ("mdftExprnBgngTm",),
        "ends_at": ("mdftExprnEndTm",),
        "weather": ("weather",),
        **_TOTAL_INDEX,
    },
    "surfing_index": dict(_TOTAL_INDEX),
    "sea_trip_index": {"weather": ("weather",), **_TOTAL_INDEX},
}


def marine_index_fields(service: str, name_keys: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    """레저 지수 서비스 하나의 필드 → alias 표를 만든다."""

    return {
        "name": name_keys,
        "latitude": _LATITUDE,
        "longitude": _LONGITUDE,
        "predicted_on": ("predcYmd",),
        **MARINE_INDEX_EXTRA_FIELDS.get(service, {}),
    }


# 2026-12-02 실측(부산) 응답은 snake_case 키를 쓴다. `beach_img`처럼 값이 null인 키도 보낸다.
OCEANS_BEACH_INFO_FIELDS: FieldAliases = {
    "num": ("num",),
    "sido_name": ("sidoNm", "SIDO_NM", "sido_name", "sido_nm"),
    "gugun_name": ("gugunNm", "gugun_name", "gugun_nm"),
    "name": ("staNm", "beachName", "name", "sta_nm"),
    "beach_width_m": ("beachWid", "beach_wid"),
    "beach_length_m": ("beachLen", "beach_len"),
    "beach_kind": ("beachKnd", "beach_knd"),
    "link_url": ("linkAddr", "link_addr"),
    "link_name": ("linkNm", "link_nm"),
    "image_url": ("beachImg", "beach_img"),
    "emergency_contact": ("linkTel", "link_tel"),
    "latitude": ("lat",),
    "longitude": ("lon",),
}

# 이름(`beach_name`·`obs_post_name`)은 없으면 코드로 대신 채우므로 검사하지 않는다(실측 표본 없음).
BEACH_SEARCH_META_FIELDS: FieldAliases = {
    "id": ("beach_code", "beachCode", "BeachCode"),
}

BEACH_SEARCH_OBSERVATION_FIELDS: FieldAliases = {
    "tide": ("tide",),
    "water_temperature_c": ("water_temp",),
    "wind_speed_m_s": ("wind_speed",),
    "wind_direction": ("wind_direct",),
    "observed_at": ("obs_time",),
}


def narrow_fields(
    expected: FieldAliases,
    *,
    include: str | None = None,
    exclude: str | None = None,
) -> dict[str, tuple[str, ...]]:
    """`include`/`exclude` 요청 파라미터로 원천이 일부 필드를 빼는 경우를 반영한다."""

    included = _csv_set(include)
    excluded = _csv_set(exclude)
    narrowed: dict[str, tuple[str, ...]] = {}
    for field, aliases in expected.items():
        if included and not any(alias in included for alias in aliases):
            continue
        if any(alias in excluded for alias in aliases):
            continue
        narrowed[field] = aliases
    return narrowed


def find_drift(
    rows: Sequence[Mapping[str, Any]], expected: FieldAliases
) -> tuple[tuple[tuple[str, tuple[str, ...]], ...], tuple[str, ...]]:
    """모든 행에서 키가 없는 필드와, 알려진 alias 밖의 키(최대 몇 개)를 돌려준다."""

    if not rows:
        return (), ()
    seen: set[str] = set()
    for row in rows:
        seen.update(str(key) for key in row)
    missing = tuple(
        (field, aliases)
        for field, aliases in expected.items()
        if not any(alias in seen for alias in aliases)
    )
    known = {alias for aliases in expected.values() for alias in aliases}
    unknown = tuple(sorted(seen - known)[:MAX_UNKNOWN_KEYS])
    return missing, unknown


def check_rows(
    rows: Sequence[Mapping[str, Any]],
    expected: FieldAliases,
    *,
    mode: SchemaDriftMode,
    endpoint: str,
    service: str | None = None,
    provider: str = "data.go.kr",
    part: str = "item",
) -> None:
    """형식 변경이면 `mode`에 따라 예외를 내거나 경고한다."""

    missing, unknown = find_drift(rows, expected)
    if not missing:
        return
    described = ", ".join(f"{field}({'|'.join(aliases)})" for field, aliases in missing)
    message = (
        f"KHOA schema drift at {endpoint} [{part}]: "
        f"키가 {len(rows)}개 행 모두에 없음: {described}; "
        f"처음 보는 키: {', '.join(unknown) if unknown else '-'}"
    )
    _emit(
        message,
        mode=mode,
        endpoint=endpoint,
        service=service,
        provider=provider,
        missing=missing,
        unknown=unknown,
        row_count=len(rows),
    )


def check_envelope(
    body: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    *,
    total_count: int | None,
    page_no: int,
    num_of_rows: int,
    mode: SchemaDriftMode,
    endpoint: str,
    service: str | None = None,
) -> None:
    """`totalCount`로 보아 이 페이지에 행이 있어야 하는데 0건이면 형식 변경이다.

    `items` 키가 다른 이름으로 바뀌면 지금 파서는 오류 없이 빈 페이지를 돌려주므로 여기서 막는다.
    """

    if rows or total_count is None or total_count <= (page_no - 1) * num_of_rows:
        return
    keys = tuple(sorted(str(key) for key in body)[:MAX_UNKNOWN_KEYS])
    message = (
        f"KHOA schema drift at {endpoint} [envelope]: totalCount={total_count}인데 "
        f"{page_no}쪽 행을 찾지 못함(items.item/item 없음); 응답 body 키: {', '.join(keys) or '-'}"
    )
    _emit(
        message,
        mode=mode,
        endpoint=endpoint,
        service=service,
        provider="data.go.kr",
        missing=(("items", ("items", "item")),),
        unknown=keys,
        row_count=0,
    )


def _emit(
    message: str,
    *,
    mode: SchemaDriftMode,
    endpoint: str,
    service: str | None,
    provider: str,
    missing: tuple[tuple[str, tuple[str, ...]], ...],
    unknown: tuple[str, ...],
    row_count: int,
) -> None:
    if mode == "warn":
        warnings.warn(message, KhoaSchemaDriftWarning, stacklevel=4)
        return
    raise KhoaSchemaDriftError(
        message,
        provider=provider,
        endpoint=endpoint,
        service=service,
        missing_fields=missing,
        unknown_keys=unknown,
        row_count=row_count,
    )


def _csv_set(value: str | None) -> set[str]:
    if not value:
        return set()
    return {part.strip() for part in value.split(",") if part.strip()}
