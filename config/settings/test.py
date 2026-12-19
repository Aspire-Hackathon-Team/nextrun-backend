from .base import *

SECRET_KEY = "test-only-key-that-is-long-enough-for-hs256"  # noqa: S105
ALLOWED_HOSTS = ["testserver"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
FRONTEND_BASE_URL = "https://app.test"
CORS_ALLOWED_ORIGINS = ["https://app.test"]
# Limits stay active but high; dedicated tests lower them.
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = dict.fromkeys(
    REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "100000/min"
)
EMAIL_IN_BACKGROUND = False
