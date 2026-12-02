"""원천 응답 형식 변경(schema drift) 감지.

키 부재와 값 비어 있음을 구분한다. 원천이 키를 보냈는데 값이 빈 것(`""`, null)은 정상 None이다.
응답(페이지)의 행이 1개 이상일 때, 파서가 읽는 필드의 alias가 **모든 행에서** 하나도 없으면
원천이 필드 이름을 바꾸거나 뺀 것으로 본다. 일부 행에서만 없는 것은 희소 필드로 정상이다.
처음 보는 새 키만으로는 실패하지 않고 메시지에만 싣는다.

표는 typed 파서(`models.py`·`client.py`)가 실제로 읽는 키를 그대로 옮긴 것이다. 파서의 alias를
바꾸면 이 표도 같이 바꾼다.

## 검증된 필드와 미검증 필드

각 필드는 `SourceField(aliases, verified, source)`다.

- `verified=True`: 실제 응답 표본으로 키가 온다는 것을 확인한 필드. 사라지면
  기본(`schema_drift="raise"`)에서 `KhoaSchemaDriftError`를 낸다.
- `verified=False`: 원천 문서(서비스 카탈로그 `response_fields`, data.go.kr 명세)로만 아는 필드.
  문서가 틀렸을 수 있으므로 사라져도 `KhoaSchemaDriftWarning` 경고만 낸다(클라이언트 모드와 무관).
  검증된 필드가 함께 사라지면 예외 메시지에 같이 실린다.

미검증 필드를 검증으로 올리는 법:

1. 그 서비스가 등록된 키로 읽기 전용 GET을 한두 번 해 실제 응답을 뜬다(키는 출력하지 않는다).
2. 행 몇 개를 `tests/data/khoa_responses_<YYYY-MM>.json`의 `responses.<service>`에 남긴다.
3. 이 표에서 그 필드를 `_live("<YYYY-MM-DD> 실측")`으로 바꾼다(문서와 실측이 다르면 실측을 따른다).
4. `tests/test_schema_drift.py::test_live_samples_match_parser_aliases`에 그 서비스를 넣는다.
"""

from __future__ import annotations

import os
import sys
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from .exceptions import KhoaSchemaDriftError, KhoaSchemaDriftWarning

SchemaDriftMode = Literal["raise", "warn"]
SCHEMA_DRIFT_MODES: tuple[SchemaDriftMode, ...] = ("raise", "warn")

MAX_UNKNOWN_KEYS = 10

LIVE_2026_12 = "2026-12-02 실측"
DOC_CATALOG = "서비스 카탈로그 response_fields(원천 문서)"
DOC_BEACH_SEARCH = "khoa.go.kr beach/search.do 원천 문서·기존 시험 fixture"


@dataclass(frozen=True, slots=True)
class SourceField:
    """파서가 읽는 원천 필드 하나: 받아들이는 키 이름들과 그 근거."""

    aliases: tuple[str, ...]
    verified: bool
    source: str


FieldAliases = Mapping[str, SourceField]


def _live(*aliases: str) -> SourceField:
    return SourceField(aliases, True, LIVE_2026_12)


def _doc(*aliases: str, source: str = DOC_CATALOG) -> SourceField:
    return SourceField(aliases, False, source)


_LATITUDE = ("lat", "latitude")
_LONGITUDE = ("lot", "lon", "longitude")

# 보유 키가 ROMS에 등록돼 있지 않아 실측하지 못했다.
# 저장소 fixture(roms_basic.json)도 문서 기준이다.
ROMS_FIELDS: FieldAliases = {
    "predicted_at": _doc("predcDt"),
    "latitude": _doc("lat"),
    "longitude": _doc("lot"),
    "current_direction_deg": _doc("crdir"),
    "current_speed_cm_s": _doc("crsp"),
    "water_temperature_c": _doc("wtem"),
}

# 2026-12-02 실측 해수욕지수 행 키 = 아래 11개와 정확히 같다.
# `placeCode`·`beachCode`·`obsvtrId`(장소 ID)는 실측 응답에 없어 검사하지 않는다.
# ID는 내장 해수욕장 목록과 이름·좌표로 맞춰 채운다.
BEACH_INDEX_FIELDS: FieldAliases = {
    "name": _live("bbchNm", "beachName", "placeName"),
    "latitude": _live(*_LATITUDE),
    "longitude": _live(*_LONGITUDE),
    "predicted_on": _live("predcYmd"),
    "forecast_period": _live("predcNoonSeCd"),
    "max_wave_height_m": _live("maxWvhgt"),
    "average_water_temperature_c": _live("avgWtem"),
    "average_air_temperature_c": _live("avgArtmp"),
    "max_wind_speed_m_s": _live("maxWspd"),
    "open_status": _live("opnStat"),
    "total_index": _live("totalIndex"),
}

# 실측한 레저 지수(나머지는 카탈로그 문서 기준 — 키가 그 서비스에 등록돼 있지 않았다).
VERIFIED_MARINE_INDEX_SERVICES = frozenset({"sea_split_index", "mudflat_index"})

# 장소명·좌표·예보일은 모든 레저 지수 공통이고 나머지는 지수마다 원천이 보내는 필드다.
# 지수별 측정값(`avgWvhgt` 등)은 열린 `metrics` dict로 가므로 검사하지 않는다.
MARINE_INDEX_EXTRA_FIELDS: Mapping[str, Mapping[str, tuple[str, ...]]] = {
    "sea_split_index": {
        "starts_at": ("splocBgngDt",),
        "ends_at": ("splocEndDt",),
        "weather": ("weather",),
        "total_index": ("totalIndex",),
    },
    "fishing_index": {"target_name": ("seafsTgfshNm",), "total_index": ("totalIndex",)},
    "seasickness_index": {"total_index": ("totalIndex",)},
    "skin_scuba_index": {"total_index": ("totalIndex",)},
    "mudflat_index": {
        "starts_at": ("mdftExprnBgngTm",),
        "ends_at": ("mdftExprnEndTm",),
        "weather": ("weather",),
        "total_index": ("totalIndex",),
    },
    "surfing_index": {"total_index": ("totalIndex",)},
    "sea_trip_index": {"weather": ("weather",), "total_index": ("totalIndex",)},
}


def marine_index_fields(service: str, name_keys: tuple[str, ...]) -> dict[str, SourceField]:
    """레저 지수 서비스 하나의 필드 표를 만든다. 실측하지 않은 서비스는 전부 미검증이다."""

    make = _live if service in VERIFIED_MARINE_INDEX_SERVICES else _doc
    aliases: dict[str, tuple[str, ...]] = {
        "name": name_keys,
        "latitude": _LATITUDE,
        "longitude": _LONGITUDE,
        "predicted_on": ("predcYmd",),
        **MARINE_INDEX_EXTRA_FIELDS.get(service, {}),
    }
    return {field: make(*keys) for field, keys in aliases.items()}


# 2026-12-02 실측(부산) 응답은 snake_case 키를 쓴다. `beach_img`처럼 값이 null인 키도 보낸다.
OCEANS_BEACH_INFO_FIELDS: FieldAliases = {
    "num": _live("num"),
    "sido_name": _live("sidoNm", "SIDO_NM", "sido_name", "sido_nm"),
    "gugun_name": _live("gugunNm", "gugun_name", "gugun_nm"),
    "name": _live("staNm", "beachName", "name", "sta_nm"),
    "beach_width_m": _live("beachWid", "beach_wid"),
    "beach_length_m": _live("beachLen", "beach_len"),
    "beach_kind": _live("beachKnd", "beach_knd"),
    "link_url": _live("linkAddr", "link_addr"),
    "link_name": _live("linkNm", "link_nm"),
    "image_url": _live("beachImg", "beach_img"),
    "emergency_contact": _live("linkTel", "link_tel"),
    "latitude": _live("lat"),
    "longitude": _live("lon"),
}

# 직접 키가 `invalid ServiceKey`를 돌려줘 실측하지 못했다.
# 이름(`beach_name`·`obs_post_name`)은 없으면 코드로 대신 채우므로 검사하지 않는다.
# `beach_code`는 없으면 기존 경로가 이미 KhoaParseError를 낸다.
BEACH_SEARCH_META_FIELDS: FieldAliases = {
    "id": _doc("beach_code", "beachCode", "BeachCode", source=DOC_BEACH_SEARCH),
}

BEACH_SEARCH_RESULT_FIELDS: FieldAliases = {
    "observations": _doc("data", source=DOC_BEACH_SEARCH),
}

BEACH_SEARCH_OBSERVATION_FIELDS: FieldAliases = {
    "tide": _doc("tide", source=DOC_BEACH_SEARCH),
    "water_temperature_c": _doc("water_temp", source=DOC_BEACH_SEARCH),
    "wind_speed_m_s": _doc("wind_speed", source=DOC_BEACH_SEARCH),
    "wind_direction": _doc("wind_direct", source=DOC_BEACH_SEARCH),
    "observed_at": _doc("obs_time", source=DOC_BEACH_SEARCH),
}


def narrow_fields(
    expected: FieldAliases,
    *,
    include: str | None = None,
    exclude: str | None = None,
) -> dict[str, SourceField]:
    """`include`/`exclude` 요청 파라미터로 원천이 일부 필드를 빼는 경우를 반영한다."""

    included = _csv_set(include)
    excluded = _csv_set(exclude)
    narrowed: dict[str, SourceField] = {}
    for field, spec in expected.items():
        if included and not any(alias in included for alias in spec.aliases):
            continue
        if any(alias in excluded for alias in spec.aliases):
            continue
        narrowed[field] = spec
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
        (field, spec.aliases)
        for field, spec in expected.items()
        if not any(alias in seen for alias in spec.aliases)
    )
    known = {alias for spec in expected.values() for alias in spec.aliases}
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
    """형식 변경이면 예외를 내거나 경고한다.

    검증된 필드가 사라지면 `mode`를 따른다(기본 raise). 미검증 필드만 사라지면 항상 경고다.
    """

    missing, unknown = find_drift(rows, expected)
    if not missing:
        return
    verified = any(expected[field].verified for field, _aliases in missing)
    described = ", ".join(
        f"{field}({'|'.join(aliases)})" + ("" if expected[field].verified else "[미검증]")
        for field, aliases in missing
    )
    message = (
        f"KHOA schema drift at {endpoint} [{part}]: "
        f"키가 {len(rows)}개 행 모두에 없음: {described}; "
        f"처음 보는 키: {', '.join(unknown) if unknown else '-'}"
    )
    _emit(
        message,
        mode=mode if verified else "warn",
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
    result_code: str | None = None,
    provider: str = "data.go.kr",
) -> None:
    """`totalCount`로 보아 이 페이지에 행이 있어야 하는데 0건이면 형식 변경이다.

    `items` 키가 다른 이름으로 바뀌면 지금 파서는 오류 없이 빈 페이지를 돌려주므로 여기서 막는다.
    결과 없음(`resultCode=03`, NODATA_ERROR)은 `totalCount`가 남아 있어도 정상 빈 결과로 본다.
    """

    if result_code == "03":
        return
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
        provider=provider,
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
        warnings.warn(message, KhoaSchemaDriftWarning, stacklevel=_external_stacklevel())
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


_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__)) + os.sep


def _external_stacklevel() -> int:
    """경고가 라이브러리 밖의 첫 호출 지점(사용자 코드)을 가리키게 하는 stacklevel."""

    level = 1  # `_emit`(warnings.warn을 부른 frame)
    frame = sys._getframe(1)
    while frame is not None and os.path.abspath(frame.f_code.co_filename).startswith(_PACKAGE_DIR):
        frame = frame.f_back  # type: ignore[assignment]
        level += 1
    return level


def _csv_set(value: str | None) -> set[str]:
    if not value:
        return set()
    return {part.strip() for part in value.split(",") if part.strip()}
