from dataclasses import dataclass


@dataclass(slots=True)
class ServiceError(Exception):
    code: str
    message: str
    status_code: int

    def __str__(self) -> str:
        return self.message


class AuthenticationError(ServiceError):
    def __init__(self, message: str = "A valid API key is required") -> None:
        super().__init__("authentication_required", message, 401)


class AuthorizationError(ServiceError):
    def __init__(self, message: str = "The caller cannot perform this operation") -> None:
        super().__init__("forbidden", message, 403)


class ResourceNotFoundError(ServiceError):
    def __init__(self, resource: str) -> None:
        super().__init__("not_found", f"{resource} was not found", 404)


class ConflictError(ServiceError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code, message, 409)


class BusinessRuleError(ServiceError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code, message, 422)


class ServiceUnavailableError(ServiceError):
    def __init__(self, message: str) -> None:
        super().__init__("temporarily_unavailable", message, 503)
