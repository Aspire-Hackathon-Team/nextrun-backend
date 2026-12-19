from .base import *

DEBUG = True
SECRET_KEY = SECRET_KEY or "local-development-only-key-do-not-use-in-production"
ALLOWED_HOSTS = ALLOWED_HOSTS or ["localhost", "127.0.0.1", "0.0.0.0"]  # noqa: S104
# The React dev server runs on port 3000. 5173 is the Vite default.
CORS_ALLOWED_ORIGINS = [
    *CORS_ALLOWED_ORIGINS,
    *(f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (3000, 5173)),
]
STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}
