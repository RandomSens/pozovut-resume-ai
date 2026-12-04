class ServiceError(Exception):
    """Ошибка с понятным пользователю текстом (на русском)."""

    status_code = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ExternalServiceError(ServiceError):
    status_code = 502


class PaymentRequired(ServiceError):
    status_code = 402


class RateLimited(ServiceError):
    status_code = 429


class NotFound(ServiceError):
    status_code = 404
