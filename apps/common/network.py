from django.conf import settings


def client_ip(request) -> str:
    """The caller's address, trusting only the configured number of proxies.

    X-Forwarded-For can be forged, so only the entries our own proxies added are used.
    """
    remote = request.META.get("REMOTE_ADDR", "")
    count = settings.TRUSTED_PROXY_COUNT
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if not count or not forwarded:
        return remote
    addresses = [part.strip() for part in forwarded.split(",")]
    return addresses[-min(count, len(addresses))]
