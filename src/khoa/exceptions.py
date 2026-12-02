"""khoa가 발생시키는 예외."""

from __future__ import annotations


class KhoaError(Exception):
    """khoa 예외의 공통 기반 클래스."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "data.go.kr",
        endpoint: str | None = None,
        service: str | None = None,
        status_code: int | None = None,
        result_code: str | None = None,
        failure_kind: str | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.endpoint = endpoint
        self.service = service
        self.status_code = status_code
        self.result_code = result_code
        self.failure_kind = failure_kind
        self.retryable = retryable


class KhoaAuthError(KhoaError):
    """인증 실패 또는 serviceKey 누락 오류."""


class KhoaRateLimitError(KhoaError):
    """quota 또는 traffic limit 오류."""


class KhoaRequestError(KhoaError):
    """잘못된 요청 또는 파라미터 오류."""


class KhoaServerError(KhoaError):
    """상위 KHOA/data.go.kr 서버 오류."""


class KhoaParseError(KhoaError):
    """예상하지 못한 응답 형태 또는 파싱 오류."""


class KhoaNoDataError(KhoaError):
    """최소 한 개 item이 필요한 helper에서 발생하는 오류."""


class KhoaSchemaDriftError(KhoaParseError):
    """원천 응답 형식이 바뀐 것으로 보일 때 발생합니다.

    응답의 행이 1개 이상인데 파서가 읽는 원천 필드의 키(alias 중 어느 것도)가 **모든 행에서**
    없으면 형식 변경으로 판정합니다. 메시지·속성에는 키 이름만 담고 값은 담지 않습니다.
    """

    def __init__(
        self,
        message: str,
        *,
        provider: str = "data.go.kr",
        endpoint: str | None = None,
        service: str | None = None,
        missing_fields: tuple[tuple[str, tuple[str, ...]], ...] = (),
        unknown_keys: tuple[str, ...] = (),
        row_count: int = 0,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            endpoint=endpoint,
            service=service,
            failure_kind="parse",
            retryable=False,
        )
        self.missing_fields = missing_fields
        self.unknown_keys = unknown_keys
        self.row_count = row_count


class KhoaSchemaDriftWarning(UserWarning):
    """`schema_drift="warn"`일 때 형식 변경을 예외 대신 경고로 알립니다."""
