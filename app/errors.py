class AppError(Exception):
    """Base for domain errors carrying an HTTP status + client message."""
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class ValidationError(AppError):
    status_code = 400
    code = "invalid_url"


class MaliciousURLError(AppError):
    status_code = 422
    code = "malicious_url"


class AliasTakenError(AppError):
    status_code = 409
    code = "alias_taken"


class AliasReservedError(AppError):
    status_code = 409
    code = "alias_reserved"


class RateLimitError(AppError):
    status_code = 429
    code = "rate_limited"

    def __init__(self, message: str, retry_after: int):
        self.retry_after = retry_after
        super().__init__(message)


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


class GoneError(AppError):
    status_code = 410
    code = "gone"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class AuthError(AppError):
    status_code = 401
    code = "unauthorized"
