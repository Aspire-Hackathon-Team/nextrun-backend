"""One error shape for the whole API: {"error": {"code", "message", "fields"}}."""

import logging

from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.views import exception_handler as drf_exception_handler
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

logger = logging.getLogger(__name__)


class Conflict(exceptions.APIException):
    """The request is valid but clashes with the current state."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"
    default_detail = "This action is not possible right now."

    def __init__(self, code: str, message: str):
        super().__init__(detail=message, code=code)


class Forbidden(exceptions.PermissionDenied):
    def __init__(self, code: str, message: str):
        super().__init__(detail=message, code=code)


def _first_message(detail) -> str:
    while isinstance(detail, dict | list) and detail:
        detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
    return str(detail) if detail else "Invalid input."


def exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(
            exc.message_dict if hasattr(exc, "error_dict") else {"non_field_errors": exc.messages}
        )
    elif isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, PermissionDenied):
        exc = exceptions.PermissionDenied()
    elif isinstance(exc, TokenError):
        exc = InvalidToken()

    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    fields = {}
    if isinstance(exc, exceptions.ValidationError):
        detail = exc.detail
        fields = detail if isinstance(detail, dict) else {"non_field_errors": detail}
        code, message = "validation_error", _first_message(detail)
    elif isinstance(exc, InvalidToken):
        code, message = "token_invalid", "Your session is invalid or has expired."
    elif isinstance(exc, exceptions.Throttled):
        code, message = "rate_limited", "Too many requests. Please wait and try again."
    else:
        codes = exc.get_codes()
        code = codes if isinstance(codes, str) else "error"
        message = _first_message(exc.detail)
    response.data = {"error": {"code": code, "message": message, "fields": fields}}
    return response
