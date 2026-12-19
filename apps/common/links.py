from django.conf import settings


def frontend_url(name: str, **values) -> str:
    return settings.FRONTEND_BASE_URL + settings.FRONTEND_PATHS[name].format(**values)
