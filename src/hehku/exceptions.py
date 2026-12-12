"""Exceptions raised by the Hehku client.

Every error answer of the API has the body ``{"error": "...", "code": "..."}``;
the client raises the class of the ``code`` (see ``error_for``). Callers branch
on the class (or ``code``), never on the English ``message``.
"""

from __future__ import annotations


class HehkuError(Exception):
    """Base class of every error raised by this library."""


class HehkuConnectionError(HehkuError):
    """The service could not be reached, or answered a temporary server error.

    Network errors, timeouts and 5xx answers without a code. Retry later.
    """


class HehkuResponseError(HehkuError):
    """The answer was not what the API contract describes (not JSON, wrong shape)."""


class HehkuApiError(HehkuError):
    """An error answer with a machine-readable ``code``."""

    def __init__(self, message: str, *, status: int, code: str | None) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


class HehkuRequestError(HehkuApiError):
    """400 ``invalid_request``: the request was malformed."""


class HehkuAuthenticationError(HehkuApiError):
    """Base of the two sign-in related 401 answers."""


class HehkuInvalidCredentialsError(HehkuAuthenticationError):
    """401 ``invalid_credentials``: wrong email or password (sign-in only)."""


class HehkuUnauthorizedError(HehkuAuthenticationError):
    """401 ``unauthorized``: the credential is missing, removed or replaced.

    The user has to sign in again (Home Assistant: reauthentication).
    """


class HehkuForbiddenError(HehkuApiError):
    """403 ``forbidden``: the connection does not have the needed permission."""


class HehkuNotFoundError(HehkuApiError):
    """404 ``not_found``: the cook is not found, not the account's, or a demo cook."""


class HehkuCommandRejectedError(HehkuApiError):
    """Base of the 409 answers to a command: refresh the state."""


class HehkuNotAllowedError(HehkuCommandRejectedError):
    """409 ``not_allowed``: the command is not possible for this cook now."""


class HehkuAlertChangedError(HehkuCommandRejectedError):
    """409 ``alert_changed``: another alert is showing than the one acknowledged."""


class HehkuCookOverError(HehkuCommandRejectedError):
    """409 ``cook_over``: the cook has ended."""


class HehkuConflictError(HehkuCommandRejectedError):
    """409 ``conflict``: the cook changed since ``base_rev``, or kept changing."""


class HehkuRateLimitError(HehkuApiError):
    """429 ``rate_limited``: over a limit; ``retry_after`` seconds when known."""

    def __init__(
        self,
        message: str,
        *,
        status: int,
        code: str | None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message, status=status, code=code)
        self.retry_after = retry_after


class HehkuAuthUnavailableError(HehkuApiError, HehkuConnectionError):
    """503 ``auth_unavailable``: sign-in cannot check the password right now."""


_BY_CODE: dict[str, type[HehkuApiError]] = {
    "invalid_request": HehkuRequestError,
    "invalid_credentials": HehkuInvalidCredentialsError,
    "unauthorized": HehkuUnauthorizedError,
    "forbidden": HehkuForbiddenError,
    "not_found": HehkuNotFoundError,
    "not_allowed": HehkuNotAllowedError,
    "alert_changed": HehkuAlertChangedError,
    "cook_over": HehkuCookOverError,
    "conflict": HehkuConflictError,
    "rate_limited": HehkuRateLimitError,
    "auth_unavailable": HehkuAuthUnavailableError,
}

_BY_STATUS: dict[int, type[HehkuApiError]] = {
    400: HehkuRequestError,
    401: HehkuUnauthorizedError,
    403: HehkuForbiddenError,
    404: HehkuNotFoundError,
    409: HehkuCommandRejectedError,
    429: HehkuRateLimitError,
}


def error_for(
    status: int,
    code: str | None,
    message: str,
    *,
    retry_after: int | None = None,
) -> HehkuError:
    """Return the exception for an error answer.

    A known ``code`` wins; an unknown or missing code falls back to the HTTP
    status. Any other 5xx is a temporary ``HehkuConnectionError``.
    """
    cls = _BY_CODE.get(code or "") or _BY_STATUS.get(status)
    if cls is None:
        if status >= 500:
            return HehkuConnectionError(f"Server error {status}: {message}")
        return HehkuApiError(message, status=status, code=code)
    if issubclass(cls, HehkuRateLimitError):
        return cls(message, status=status, code=code, retry_after=retry_after)
    return cls(message, status=status, code=code)
