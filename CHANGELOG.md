# Changelog

## 2026-12-12 — httpx transport 주입

`KhoaClient(http_transport=...)`(`AsyncKhoaClient`·`KhoaHttp`도 같은 인자)와 포털 함수
`afetch_openapi_info`·`afetch_observatory_list`·`afetch_beach_observatories`의 `http_transport=`로
라이브러리가 만드는 httpx client(호출마다 만드는 client, redirect 후속 요청 포함)가 쓸
`httpx.AsyncBaseTransport`를 주입한다 — 호출 로그 래퍼 같은 관측 계층용. User-Agent·timeout·redirect
설정은 라이브러리 것을 그대로 쓰고, 주입 transport는 **빌려 쓴다**(닫지 않는다, 수명·연결 한도는
호출자 몫). `session`과 함께 주면 `ValueError`. 생략하면 종전과 같다.

## 2026-12-02 — 원천 형식 변경 감지

typed 파서(`aroms`, `abeach_index`, 레저 지수 7종, `aoceans_beach_info`, `abeach_search`)가 읽는
원천 키가 응답의 **모든 행에서** 없으면 `KhoaSchemaDriftError`(`KhoaParseError` 하위)를 낸다. 키가
있고 값이 빈 것은 그대로 `None`이다. 지금까지는 장소명 키가 바뀌면 행이 전부 조용히 버려져 빈 페이지가
됐다. `afetch`와 `aoceans_beach_info`는 `totalCount`로 보아 행이 있어야 하는데 `items`/`item`을 찾지 못하면
같은 예외를 낸다(결과 없음 `resultCode=03`은 제외). `abeach_search`는 `result.data`가 없으면 경고한다.
`include`/`exclude` 요청 파라미터로 뺀 필드는 검사하지 않는다. `KhoaClient(schema_drift="warn")`로
경고만 낼 수 있다(기본 `raise`). 2026-12-02 실측 표본(`tests/data/khoa_responses_2026-12.json`)은 현재
파서 alias와 어긋나지 않는다. 실측하지 못하고 원천 문서로만 아는 필드(ROMS, 레저 지수 5종,
`beach/search.do`)는 `verified=False`로 표시해 사라져도 경고만 낸다.

## 2026-10-23 — 원문 재해석 API 공개

기존 파서를 `parse_beach_index_place`로 공개하고 HTTP client도 같은 함수를 사용한다.
DTO·raw·코드·시각·기존 오류 의미를 유지하며 네트워크 호출은 추가하지 않는다.
[단일 행/장소 계약과 신뢰 경계](docs/raw-replay.md)를 명시하고 오프라인 회귀를 추가했다.


이 프로젝트의 사용자 가시 변경 사항을 기록합니다. 형식은
[Keep a Changelog](https://keepachangelog.com/ko/1.0.0/)를 따릅니다.

## [Unreleased]

- Python 기준을 3.12로 올렸다(`requires-python >=3.12`). 쓰는 앱이 모두 3.12다. CI도 3.12 하나로 돌린다. 공개 API와 해석 결과는 그대로다.

### TPS 제어 변경

- 공통 `AsyncTokenBucket`으로 FIFO·취소·유한한 수치 검증·1 TPS 미만 설정을 지원한다.
- ODMI 재시도별 토큰 과금을 유지하고 포털 함수에 max_rps와 공유 rate_limiter를 추가했다. 동기 HTTP/VWorld 세션 주입을 거부하고 requests 의존성을 제거했다.
- 사용법과 범위: `docs/async-tps.md`.

### Added

- `LICENSE`(GPL-3.0-or-later 전문)를 추가했습니다.
- `afetch_openapi_info()`, `afetch_observatory_list()`, `afetch_beach_observatories()`,
  `aenrich_observatory_addresses()`를 추가했습니다. KHOA 포털 관측소 목록 조회와 VWorld
  주소 보강을 `httpx.AsyncClient`/`AsyncVworldClient` 기반으로 완전히 비동기 실행할 수
  있습니다.

### Removed (Breaking)

- `khoa`를 asyncio 전용 라이브러리로 전환했습니다. `KhoaClient`의 모든 sync
  메서드(`fetch()`, `items()`, `debug_fetch()`, `iter_pages()`, `roms()`,
  `beach_index()`, `beach_search()`, `oceans_beach_info()`,
  `iter_oceans_beach_info_pages()`, `sea_split_index()`/`fishing_index()`/
  `seasickness_index()`/`skin_scuba_index()`/`mudflat_index()`/`surfing_index()`/
  `sea_trip_index()`, `first()`, `close()`, `__enter__`/`__exit__`)를 제거했습니다.
  `observatories.py`의 `fetch_openapi_info()`, `fetch_observatory_list()`,
  `fetch_beach_observatories()`, `enrich_observatory_addresses()`와
  `_http.py`의 `run_async()`, `KhoaHttp.get()`/`get_url()`/`close()`,
  `pagination.py`의 `paginate()`/`paginate_many()`도 함께 제거했습니다.
  각 기능의 `a` 접두 비동기 버전(`afetch()`, `abeach_index()`,
  `afetch_observatory_list()` 등)은 그대로 남아 있으며, 이제 이것이 유일한
  진입점입니다. `KhoaClient`는 `async with`로 여닫습니다
  (`__aenter__`/`__aexit__`가 `__enter__`/`__exit__`를 대체).
  접두사 없는 이름이 필요하면 기존처럼 `KhoaClient.aio()`(`AsyncKhoaClient`)를
  사용합니다.

  마이그레이션 예시:

  ```python
  # 이전 (sync, 제거됨)
  client = KhoaClient(api_key="...")
  page = client.fetch("roms", ymin=34.0, ymax=34.1, xmin=123.2, xmax=123.3)
  client.close()

  # 이후 (async 전용)
  async with KhoaClient(api_key="...") as client:
      page = await client.afetch("roms", ymin=34.0, ymax=34.1, xmin=123.2, xmax=123.3)
  ```

  페이지 순회(`iter_pages()`/`iter_oceans_beach_info_pages()`)는 `for` 대신
  `async for`로 `aiter_pages()`/`aiter_oceans_beach_info_pages()`를 순회합니다.

### Fixed

- `abeach_index()`, `asurfing_index()` 등 `a` 접두 typed helper에서 `include_address=True`와
  live VWorld 옵션을 함께 쓰면 동기 주소 보강 호출이 코루틴 안에서 그대로 실행되어
  호출자의 이벤트 루프를 막던 문제를 수정했습니다. 이제 `AsyncVworldClient`처럼 실제
  async 클라이언트를 `vworld_client`로 넘겨도 정상 동작합니다.
- `vworld_client`를 넘기지 않고 `python-vworld-api`가 `AsyncVworldClient`를 제공하지
  않는 구버전일 때, 불명확한 `AttributeError` 대신 안내 메시지가 있는
  `KhoaRequestError`를 던지도록 수정했습니다.
- `examples/streamlit_debug_ui.py`가 제거된 `KhoaClient.debug_fetch()`(sync)를
  호출해 실행하면 바로 예외가 나던 문제를 `asyncio.run()`으로 `adebug_fetch()`를
  호출하도록 수정했습니다.

### Changed

- 문서 구조를 저장소 간 컨벤션(kor-travel-geo 기준)에 맞춰 정리했습니다.
  README에 배지, "제공 표면"/"먼저 읽을 문서" 표, 데이터·외부 API 출처, 디렉터리
  개요, 법적 고지를 추가하고, `AGENTS.md`에 다섯 개 표준 헤더(Think Before Coding /
  Simplicity First / Surgical Changes / Goal-Driven Execution / Practical Bias)와
  식별자 표를 추가했습니다. `CLAUDE.md`는 정본 문서로의 짧은 포인터로 정리했습니다.
- `docs/decisions.md`를 신설해 기존에 `CLAUDE.md`에 비공식으로만 남아 있던 구조적
  결정(문서 한글화, replay 기반 단위 테스트, `items.item` 정규화, 선행 0 식별자 보존,
  HTTPS-only 전송)을 정식 ADR로 승격했습니다.
