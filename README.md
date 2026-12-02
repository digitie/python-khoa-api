# python-khoa-api

![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)
![GPL-3.0-or-later 라이선스](https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg)
![Ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)

data.go.kr로 제공되는 국립해양조사원 KHOA 바다누리 ODMI OpenAPI의 비공식
Python 클라이언트입니다.

내장 서비스 카탈로그는 KHOA ODMI OpenAPI 목록을 기준으로 합니다.
배포 패키지 이름은 `python-khoa-api`이고, 코드에서는 `khoa`로 import합니다.

<https://www.khoa.go.kr/oceandata/openapi/odmi/odmiApiList.do>

현재 상태와 변경 이력은 [`CHANGELOG.md`](CHANGELOG.md)의 `[Unreleased]`를 참고합니다.

## 제공 표면

| 표면 | 진입점 | 설명 |
|------|--------|------|
| Python 라이브러리 | `from khoa import KhoaClient` | KHOA ODMI OpenAPI 범용/typed 호출을 async로 제공 (`KhoaClient` 직접 또는 접두사 없는 이름의 `KhoaClient.aio()`/`AsyncKhoaClient`) |

이 라이브러리는 완전히 asyncio 기반입니다. 동기 진입점은 제공하지 않습니다.

## 먼저 읽을 문서

| 필요 정보 | 문서 |
|-----------|------|
| KHOA ODMI 서비스 카탈로그, `api_id`, 필수 파라미터 | [`docs/openapi-catalog.md`](docs/openapi-catalog.md) |
| 디버그 실행, fixture 저장, replay 테스트 구조 | [`docs/debug-fixtures.md`](docs/debug-fixtures.md) |
| 로컬 검증, live test 실행, data.go.kr 403 처리 | [`docs/testing.md`](docs/testing.md) |
| 반복하지 말아야 할 작업 실수와 환경 함정 | [`docs/repeated-mistakes.md`](docs/repeated-mistakes.md) |
| 구조적 의사결정 기록 | [`docs/decisions.md`](docs/decisions.md) |

## 설치

```bash
pip install -e .
```

## 빠른 시작

```python
import asyncio

from khoa import KhoaClient


async def main() -> None:
    async with KhoaClient(api_key="...") as client:  # 또는 KhoaClient()
        page = await client.afetch(
            "roms",
            ymin=34.0,
            ymax=34.1,
            xmin=123.2,
            xmax=123.3,
            num_of_rows=10,
        )

        for row in page.items:
            print(row["predcDt"], row["lat"], row["lot"], row["wtem"])

asyncio.run(main())
```

`afetch()`는 `khoa.SERVICE_DEFINITIONS`의 서비스 key, KHOA `api_id`,
operation 이름, 한글 제목을 모두 받을 수 있습니다.

`KhoaClient`의 메서드는 `afetch()`처럼 `a` 접두사가 붙어 있습니다.
`python-krheritage-api`와 같은 접두사 없는 이름을 쓰고 싶다면
`KhoaClient.aio()`(`AsyncKhoaClient`)를 사용합니다. 두 형태는 같은 구현을
공유하며 이름만 다릅니다.

```python
import asyncio

from khoa import KhoaClient


async def main() -> None:
    async with KhoaClient.aio(api_key="...") as client:
        page = await client.fetch("vortex", num_of_rows=10)
        async for beach_page in client.iter_oceans_beach_info_pages(
            sido_names=("제주",),
            num_of_rows=100,
        ):
            print(len(beach_page.items))

asyncio.run(main())
```

명시 키를 넘기지 않으면 환경변수와 현재 작업 디렉토리의 `.env`에서 데이터소스별
서비스키를 찾습니다. 복사/붙여넣기로 들어간 앞뒤 공백, 줄바꿈, 중간 공백은
자동으로 제거합니다.

```env
DATA_GO_KR_SERVICE_KEY=...
KHOA_DIRECT_SERVICE_KEY=...
VWORLD_API_KEY=...
```

`DATA_GO_KR_SERVICE_KEY`는 data.go.kr ODMI 호출에 쓰고,
`KHOA_DIRECT_SERVICE_KEY`는 `beach_search()` 같은 KHOA 직접 endpoint에 씁니다.

자주 쓰는 KHOA 파라미터는 snake-case 별칭도 받을 수 있습니다.

```python
page = await client.afetch("dt_recent", obs_code="DT_0001", req_date="20260507")
```

ROMS 행은 typed helper로도 받을 수 있습니다.

```python
page = await client.aroms(ymin=34.0, ymax=34.1, xmin=123.2, xmax=123.3)
prediction = page.items[0]
print(prediction.predicted_at, prediction.water_temperature_c)
```

모든 서비스 key는 동적 편의 메서드로도 호출할 수 있습니다.

```python
page = await client.rip_current(beach_code="BCH001", req_date="20260507")
```

`beach_index()`는 해수욕지수 원문 행을 해수욕장별 DTO로 묶어 반환합니다.
장소 하나가 여러 예보 슬롯을 `forecasts`에 담고, VWorld 역지오코딩 주소 필드는
선택적으로 붙일 수 있습니다. `python-vworld-api`의 `vworld` 패키지가 설치되어
있고 `VWORLD_API_KEY`가 환경변수나 `.env` 파일에 있어야 합니다.

```python
page = await client.abeach_index(num_of_rows=3)
address_page = await client.abeach_index(
    num_of_rows=3,
    include_address=True,
    vworld_env_file=".env",
)

place = address_page.items[0]
print(place.name, place.parcel_address, place.road_address)
for forecast in place.forecasts:
    print(forecast.predicted_on, forecast.forecast_period, forecast.open_status)
```

공공데이터포털의 해양수산부 해수욕장정보 서비스
`OceansBeachInfoService1/getOceansBeachInfo1`는 `oceans_beach_info()`로
호출합니다. 이 서비스는 KHOA ODMI 목록에는 없지만, TripMate 해수욕장 장소
feature의 기준 장소명, 시도/구군, 해변 폭/연장, 특징, 관련 사이트, 이미지 URL,
비상연락처, WGS84 좌표를 제공하므로 `python-khoa-api`의 안정된 public API로
직접 노출합니다.

```python
page = await client.aoceans_beach_info("제주", num_of_rows=100)
for beach in page.items:
    print(beach.source_key, beach.name, beach.latitude, beach.longitude)

async for page in client.aiter_oceans_beach_info_pages():
    for beach in page.items:
        print(beach.sido_name, beach.gugun_name, beach.name)
```

KHOA 직접 endpoint인 `https://khoa.go.kr/oceandata/api/beach/search.do`는
`beach_search()`로 호출합니다. 이 endpoint는 data.go.kr ODMI 키가 아니라 KHOA
직접 `ServiceKey`를 요구할 수 있으므로 필요하면 `service_key=`로 별도 키를 넘깁니다.
결과는 해수욕장 단위 `BeachSearchResult` DTO이며, 번들 해수욕장 목록의 좌표/주소가
가능한 경우 함께 붙습니다.

```python
result = await client.abeach_search("BCH001", service_key="...")
print(result.name, result.parcel_address)
for observation in result.observations:
    print(observation.observed_at, observation.water_temperature_c)
```

해수욕지수 외의 주요 해양 레저 지수도 장소별 DTO로 묶어 반환합니다. 같은 장소의
여러 예보 행은 `MarineIndexPlace.forecasts`에 들어가며, `include_address=True`와
VWorld 설정을 넘기면 원 좌표와 가까운 보정 좌표를 확인해 주소를 보강합니다.

```python
surfing = await client.asurfing_index(
    num_of_rows=20,
    include_address=True,
    vworld_env_file=".env",
)

place = surfing.items[0]
print(place.service_key, place.name, place.parcel_address)
for forecast in place.forecasts:
    print(forecast.predicted_on, forecast.total_index, forecast.metrics)
```

DTO 그룹핑 helper가 제공되는 지수는 `asea_split_index`, `afishing_index`,
`aseasickness_index`, `askin_scuba_index`, `amudflat_index`, `asurfing_index`,
`asea_trip_index`입니다(`KhoaClient.aio()`/`AsyncKhoaClient`에서는 접두사 없이
`surfing_index` 형태로 호출합니다).

## 디버그 fixture

별도 Web UI나 로컬 디버그 스크립트에서 fixture를 만들 수 있도록 Streamlit에
의존하지 않는 디버그 도구를 제공합니다.

```python
import asyncio

from khoa import KhoaClient, save_fixture


async def main() -> None:
    async with KhoaClient(api_key="...") as client:
        run = await client.adebug_fetch(
            "roms",
            ymin=34.0,
            ymax=34.1,
            xmin=123.2,
            xmax=123.3,
        )

    path = save_fixture(
        base_dir="tests/fixtures",
        function_name="roms",
        case_name="roms_basic",
        description="ROMS 기본 응답 replay",
        input_data=run.input,
        request_data=run.request,
        response_data=run.response,
        parsed_result=run.parsed,
        processed_result=run.processed,
    )
    print(path)

asyncio.run(main())
```

fixture 저장 전 `serviceKey`, `api_key`, `Authorization`, token 값은 자동으로
마스킹됩니다. 저장된 `tests/fixtures/**/*.json`은 기본 pytest에서 외부 API 호출 없이
replay 방식으로 검증됩니다. 자세한 내용은 `docs/debug-fixtures.md`를 참고합니다.

API 선택 UI가 필요하면 `get_api_catalog()` 또는 `client.api_catalog()`를 사용합니다.
각 항목에는 사람이 읽을 수 있는 `dataset_name`, 표시용 `dataset_label`, data.go.kr
서비스키 신청/상세 링크인 `service_key_url`, 데이터소스별 키 후보인
`service_key_env_names`가 들어 있습니다.

```python
from khoa import get_api_catalog

for item in get_api_catalog():
    print(item["dataset_label"], item["service_key_url"])
```

## KHOA 포털 관측소 목록

일부 KHOA 포털 상세 페이지는 data.go.kr ODMI 게이트웨이가 아니라 별도 AJAX
엔드포인트로 관측소 목록을 제공합니다.

<https://www.khoa.go.kr/oceandata/openapi/getOpenApiInfo.do>

`khoa`는 이 엔드포인트를 감싸고, OpenAPI 상세 id `36`의 "해수욕장 정보"
관측소 356개를 번들로 제공합니다. KHOA 페이지의 수정 주기는 `상시`이며,
라이브러리에서는 운영상 30분 주기 자료로 취급합니다.

번들 해수욕장 목록에는 `python-vworld-api`의 VWorld 역지오코딩으로 얻은 주소 정보도
함께 들어 있습니다. 좌표가 해상이나 백사장 위에 있어 원 좌표에서 주소가
나오지 않는 경우에는 가까운 주변 좌표를 순차 확인합니다. `road_address_code`는
26자리 도로명주소 관리코드이며, 12자리 도로명코드는 `road_name_code`로
별도 제공합니다. VWorld에서 도로명 주소가 반환되지 않는 지점은
`road_address_code`, `road_name_code`, `road_address`가 `None`일 수 있습니다.
좌표와 주소는 외부 주소 모델 없이 `latitude`, `longitude`, `parcel_address`,
`road_address` 같은 scalar 필드로 직접 제공합니다.

```python
from khoa import (
    BEACH_INFO_UPDATE_INTERVAL_MINUTES,
    BEACH_OBSERVATORIES,
    get_beach_observatories,
)

print(BEACH_INFO_UPDATE_INTERVAL_MINUTES)  # 30
print(len(BEACH_OBSERVATORIES))  # 356, 네트워크 호출 없음

beach = get_beach_observatories()[0]
print(beach.latitude, beach.longitude)
print(beach.parcel_address, beach.road_address)
print(beach.legal_dong_code, beach.road_address_code, beach.detail_address)
```

라이브 포털 목록은 `afetch_observatory_list()`로 비동기 조회합니다.

```python
import asyncio

from khoa import afetch_observatory_list


async def main() -> None:
    live = await afetch_observatory_list("36")  # KHOA 포털 AJAX 엔드포인트로 POST
    print(len(live))

asyncio.run(main())
```

라이브 포털 목록에도 주소를 붙여야 하면 `AsyncVworldClient`를 넘깁니다.

```python
import asyncio

from vworld import AsyncVworldClient
from khoa import afetch_observatory_list


async def main() -> None:
    async with AsyncVworldClient.from_env() as vworld:
        live = await afetch_observatory_list(
            "36", include_address=True, vworld_client=vworld
        )
        print(len(live))

asyncio.run(main())
```

`vworld_client=`에는 async `AsyncVworldClient` 계열을 전달하세요.
`KhoaClient(session=...)`의 `get()`과 포털 세션의 `post()`도 `async def`여야 합니다.
동기 구현은 호출 전에 `TypeError`로 거부합니다. 테스트용 fake 세션도 같은 계약을
따릅니다. 세션과 클라이언트는 하나의 이벤트 루프에서 생성·사용·종료하세요.

## 카탈로그

```python
from khoa import SERVICE_DEFINITIONS

for service in SERVICE_DEFINITIONS:
    print(service.key, service.title, service.required_params, service.requested_url)
```

현재 카탈로그에는 KHOA가 공개한 국가중점 ODMI 서비스 상세 페이지 46개가
들어 있습니다. ROMS, 해양레저지수, 바다안개, 조위/조류 관측과 예측,
TideBED, 이안류, 선박운항지수, 해황예보도 서비스를 포함합니다.

## 테스트

```bash
python -m compileall src/khoa tests
python -m pytest
python -m ruff check .
python -m mypy src/khoa
```

live test는 실제 data.go.kr KHOA ODMI 서비스를 호출하므로 승인된 키가
필요합니다.

```bash
PYKHOA_RUN_LIVE=1 DATA_GO_KR_SERVICE_KEY=... python -m pytest -m live
```

data.go.kr가 HTTP 403을 반환하면 게이트웨이에는 도달했지만 해당 KHOA ODMI
서비스 활용 권한이 없는 상태일 가능성이 큽니다. data.go.kr에서 대상 서비스
활용신청/승인을 받은 뒤 다시 실행합니다.

## 데이터와 외부 API

| 출처 | 설명 |
|------|------|
| data.go.kr (KHOA ODMI 국가중점 OpenAPI) | `DATA_GO_KR_SERVICE_KEY`로 호출하는 기본 게이트웨이. ROMS, 해양레저지수, 해무, 조위/조류 관측·예측 등 46개 서비스 상세 페이지를 포함 |
| KHOA 직접 endpoint (`khoa.go.kr/oceandata/api/beach/search.do`, `getOpenApiInfo.do`) | `KHOA_DIRECT_SERVICE_KEY` 또는 `service_key=`로 호출하는 해수욕장 검색과 KHOA 포털 관측소 목록 |
| 공공데이터포털 해양수산부 해수욕장정보(`OceansBeachInfoService1`) | KHOA ODMI 목록에는 없지만 TripMate 해수욕장 장소 feature의 기준 데이터라 안정된 public API로 직접 노출 |
| VWorld 역지오코딩 (선택, `python-vworld-api`) | `VWORLD_API_KEY`가 있을 때 `include_address=True`로 주소를 보강 |

## 디렉터리 개요

| 경로 | 역할 |
|------|------|
| `src/khoa/client.py` | 사용자 진입점, 범용 호출, 페이지 처리, typed helper |
| `src/khoa/_http.py` | HTTP transport, retry, 상태 코드/XML 오류 매핑 |
| `src/khoa/_convert.py` | 문자열/날짜/숫자/CSV 파라미터 변환 |
| `src/khoa/services.py` | KHOA ODMI 서비스 카탈로그 |
| `src/khoa/models.py` | 사용자에게 반환하는 Pydantic 모델 |
| `src/khoa/observatories.py` | KHOA 포털 관측소 목록 조회와 주소 보강 |
| `src/khoa/exceptions.py` | 예외 계층 |
| `tests/` | 네트워크 없는 단위 테스트와 opt-in live test |
| `docs/` | 서비스 카탈로그, 테스트/디버그 가이드, 의사결정 기록 |

## 문서와 기여 규칙

- Markdown 문서는 한글로 작성합니다. 코드 식별자, API 필드명, 명령어, URL, provider 원문 용어만 예외입니다.
- 작업 전 [`AGENTS.md`](AGENTS.md)를 먼저 확인합니다.
- 새 public API, 모델, 예외, live test 정책을 추가하면 관련 문서(`README.md`, `docs/openapi-catalog.md` 등)도 같은 변경 안에서 갱신합니다.
- 구조적 의사결정은 [`docs/decisions.md`](docs/decisions.md)에 기록합니다.

## 법적 고지

이 저장소의 라이선스(GPL-3.0-or-later, [`LICENSE`](LICENSE) 참고)는 이 저장소에 포함된 소스 코드와 문서에만 적용됩니다. 이 라이브러리가 감싸는 국립해양조사원 KHOA ODMI OpenAPI, data.go.kr 게이트웨이, 공공데이터포털, VWorld 등 외부 데이터/API의 이용은 각 제공 기관의 이용약관과 재배포 조건을 따르며, 이 패키지는 그 데이터의 정확성이나 법적 효력을 보장하지 않습니다.

## 형식 변경 감지

원천이 필드 이름을 바꾸거나 빼면 그 필드가 오류 없이 `None`이 되거나(값 필드) 행이 통째로
버려지기(장소명·좌표) 쉽다. typed 메서드는 파서가 읽는 원천 키가 응답의 **모든 행에서** 없으면
`KhoaSchemaDriftError`(`KhoaParseError` 하위, `failure_kind="parse"`, `retryable=False`)를 낸다.

- 키가 있고 값이 빈 것(`""`, `null`)은 정상 `None`이다. 일부 행에서만 없는 키는 희소 필드로 본다.
- 처음 보는 새 키만으로는 실패하지 않는다. 형식 변경 예외의 `unknown_keys`(최대 10개)에 실린다.
- `include`/`exclude`로 요청에서 뺀 필드는 검사하지 않는다.
- `afetch`(모든 ODMI 서비스)는 `totalCount`로 보아 이 페이지에 행이 있어야 하는데
  `items.item`/`item`이 없으면 형식 변경으로 본다. 원문 dict를 돌려주는 `afetch`의 행 키 자체는
  검사하지 않는다(라이브러리가 필드를 해석하지 않으므로).
- 예외에는 엔드포인트, 사라진 필드와 alias(`missing_fields`), 처음 보는 키만 담고 값은 담지 않는다.
- 꼭 필요하면 `KhoaClient(..., schema_drift="warn")`로 `KhoaSchemaDriftWarning` 경고만 내고 계속
  파싱한다. 기본은 `raise`다.

필드 표는 `src/khoa/_drift.py`에 있다. 파서의 alias를 바꾸면 이 표도 같이 바꾼다.

표의 각 필드는 근거를 갖는다. 실제 응답 표본으로 확인한 필드(`verified=True`: 해수욕지수,
바다갈라짐·갯벌체험 지수, 해수욕장정보)는 사라지면 위 규칙대로 실패한다. 원천 문서로만 아는 필드
(`verified=False`: ROMS, 바다낚시·뱃멀미·스킨스쿠버·서핑·바다여행 지수, `beach/search.do`)는 문서가
틀렸을 수 있어 사라져도 `KhoaSchemaDriftWarning` 경고만 낸다. 검증된 필드가 함께 사라지면 예외 메시지에
`[미검증]` 표시로 같이 실린다. 미검증 필드를 검증으로 올리는 절차(실측 GET → `tests/data` 표본 →
표를 `_live(...)`로 변경 → 표본 대조 시험에 추가)는 `src/khoa/_drift.py` 모듈 문서에 있다.

## TPS 설정

`max_rps`로 초당 충전량을 지정한다. 소수 TPS·burst·취소 동작과
공유 범위는 [비동기 TPS 제어](docs/async-tps.md)를 참고한다.

## 저장 원문의 오프라인 재해석

`parse_beach_index_place`은 기존 HTTP client와 같은 파서의 공개 함수다.
[사용법과 단일 행/장소 신뢰 경계](docs/raw-replay.md)를 따른다.
