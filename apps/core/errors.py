"""One error format for the whole API:

{"error": {"code": "invalid_credentials", "message": "...", "details": {...}}}
"""

from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from apps.core.i18n import resolve_language, translate


class ServiceError(Exception):
    """Raised by services for a business-rule failure. Views never catch it."""

    def __init__(self, code: str, message: str, status_code: int = status.HTTP_400_BAD_REQUEST, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


def _body(code, message, details=None):
    body = {"error": {"code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    return body


def exception_handler(exc, context):
    """Build the error response, with the message in English or Khmer (see apps.core.i18n)."""
    response = _build_response(exc, context)
    if response is not None:
        lang = resolve_language(context.get("request"))
        response.data = {"error": translate(response.data["error"], lang)}
    return response


def _build_response(exc, context):
    if isinstance(exc, ServiceError):
        return Response(_body(exc.code, exc.message, exc.details), status=exc.status_code)

    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        return Response(
            _body("validation_error", "Some fields are not valid.", response.data),
            status=response.status_code,
        )
    if isinstance(exc, exceptions.Throttled):
        return Response(
            _body("rate_limited", "Too many requests. Try again later.", {"retry_after_seconds": exc.wait}),
            status=response.status_code,
        )
    code = getattr(exc, "default_code", "error")
    detail = getattr(exc, "detail", None)
    if isinstance(detail, exceptions.ErrorDetail):
        code = detail.code or code
    message = str(detail) if detail is not None else "Request failed."
    return Response(_body(code, message), status=response.status_code)
