"""Lets a page ask "has anything changed?" cheaply: an unchanged queue answers 304, no body."""

import hashlib
import time

from rest_framework import status
from rest_framework.response import Response


def make_etag(*parts) -> str:
    # The minute is included because waiting times change even when the queue does not.
    raw = "|".join(str(part) for part in (*parts, int(time.time() // 60)))
    return f'W/"{hashlib.sha256(raw.encode()).hexdigest()[:24]}"'


def not_modified(request, etag) -> Response | None:
    sent = [item.strip() for item in request.headers.get("If-None-Match", "").split(",")]
    # Proxies may add or remove the weak marker, so it is ignored.
    if etag.removeprefix("W/") in {item.removeprefix("W/") for item in sent}:
        return with_etag(Response(status=status.HTTP_304_NOT_MODIFIED), etag)
    return None


def with_etag(response, etag) -> Response:
    response["ETag"] = etag
    response["Cache-Control"] = "private, no-cache"
    return response
