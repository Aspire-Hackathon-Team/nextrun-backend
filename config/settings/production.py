from django.core.exceptions import ImproperlyConfigured

from .base import *

for _name, _value in {
    "SECRET_KEY": SECRET_KEY,
    "ALLOWED_HOSTS": ALLOWED_HOSTS,
    "DATABASE_URL": env("DATABASE_URL", default=""),
    "FRONTEND_BASE_URL": env("FRONTEND_BASE_URL", default=""),
    "CORS_ALLOWED_ORIGINS": CORS_ALLOWED_ORIGINS,
}.items():
    if not _value:
        raise ImproperlyConfigured(f"Set the {_name} environment variable.")
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("SECRET_KEY must be at least 50 characters long.")

DEBUG = False

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
# The host's health checker calls this path over plain HTTP.
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/$"]
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
# Off by default: a provider subdomain (*.onrender.com) is not ours to set rules for.
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = env.bool("SECURE_HSTS_PRELOAD", default=False)
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
X_FRAME_OPTIONS = "DENY"

if not ANYMAIL["BREVO_API_KEY"]:
    EMAIL_BACKEND = "apps.common.email.NotConfiguredBackend"
