class AppError(Exception):
    status = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class Unauthorized(AppError): status = 401
class PaymentRequired(AppError): status = 402
class Forbidden(AppError): status = 403
class NotFound(AppError): status = 404
class Conflict(AppError): status = 409
class Invalid(AppError): status = 422
class TooManyAttempts(AppError): status = 429
