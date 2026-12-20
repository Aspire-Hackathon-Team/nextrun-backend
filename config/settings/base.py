"""Settings shared by every environment. Values that differ come from environment variables."""

from datetime import timedelta
from pathlib import Path

import environ
from django.templatetags.static import static
from django.urls import reverse_lazy

BASE_DIR = Path(__file__).resolve().parents[2]

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

DEBUG = False
SECRET_KEY = env("SECRET_KEY", default="")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])

INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.filters",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "axes",
    "corsheaders",
    "django_filters",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "anymail",
    "apps.common",
    "apps.accounts",
    "apps.businesses",
    "apps.services",
    "apps.appointments",
    "apps.queues",
    "apps.notifications",
    "apps.reports",
    "apps.audit",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": env.db("DATABASE_URL", default="postgres://nexturn:nexturn@127.0.0.1:5433/nexturn")
}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
# Needed when connecting through a transaction pooler such as Neon's "-pooler" address.
DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
PASSWORD_RESET_TIMEOUT = 60 * 60

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
# cloudinary://<key>:<secret>@<cloud>; empty means photos are stored on local disk.
CLOUDINARY_URL = env("CLOUDINARY_URL", default="")
if CLOUDINARY_URL:
    STORAGES["default"] = {"BACKEND": "apps.common.storage.CloudinaryStorage"}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Proxies -------------------------------------------------------------------------------
# Number of trusted proxies in front of the app. 0 ignores X-Forwarded-For completely.
TRUSTED_PROXY_COUNT = env.int("TRUSTED_PROXY_COUNT", default=0)

# --- API -----------------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.PageNumberPagination",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/min",
        "user": "240/min",
        "login": "20/min",
        "register": "10/hour",
        "email": "10/hour",
        "booking": "30/hour",
        "lookup": "30/min",
    },
    "EXCEPTION_HANDLER": "apps.common.exceptions.exception_handler",
    "NUM_PROXIES": TRUSTED_PROXY_COUNT,
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env.int("ACCESS_TOKEN_MINUTES", default=15)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env.int("REFRESH_TOKEN_DAYS", default=14)),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    # A password change makes every token issued before it invalid.
    "CHECK_REVOKE_TOKEN": True,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "NexTurn API",
    "DESCRIPTION": "Appointment booking and live queue management.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SWAGGER_UI_FAVICON_HREF": "/static/logo.svg",
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "ENUM_NAME_OVERRIDES": {
        "AppointmentStatusEnum": "apps.appointments.models.Appointment.Status",
        "AppointmentSourceEnum": "apps.appointments.models.Appointment.Source",
        "BusinessStatusEnum": "apps.businesses.models.Business.Status",
        "QueueStateEnum": "apps.queues.models.QueueDay.State",
        "DeliveryStatusEnum": "apps.notifications.models.NotificationDelivery.Status",
        "RoleEnum": "apps.businesses.models.Role",
    },
}

# --- Brute-force protection ----------------------------------------------------------------
AXES_FAILURE_LIMIT = 8
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_CLIENT_IP_CALLABLE = "apps.common.network.client_ip"
AXES_VERBOSE = False

# --- Frontend ------------------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_EXPOSE_HEADERS = ["ETag", "Retry-After", "Content-Disposition"]
CORS_ALLOW_HEADERS = [
    "accept",
    "authorization",
    "content-type",
    "if-none-match",
    "origin",
    "user-agent",
]
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# The website's address. Used to build links in emails and QR codes.
FRONTEND_BASE_URL = env("FRONTEND_BASE_URL", default="http://localhost:3000").rstrip("/")
FRONTEND_PATHS = {
    "track": env("FRONTEND_TRACK_PATH", default="/track/{secret}"),
    "verify_email": env("FRONTEND_VERIFY_EMAIL_PATH", default="/verify-email?token={token}"),
    "reset_password": env(
        "FRONTEND_RESET_PASSWORD_PATH", default="/reset-password?uid={uid}&token={token}"
    ),
    "invitation": env("FRONTEND_INVITATION_PATH", default="/invitations/accept?token={token}"),
}

# --- Email ---------------------------------------------------------------------------------
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="NexTurn <noreply@example.com>")
EMAIL_TIMEOUT = 5
EMAIL_IN_BACKGROUND = True
ANYMAIL = {
    "BREVO_API_KEY": env("BREVO_API_KEY", default=""),
    "REQUESTS_TIMEOUT": 5,
}
EMAIL_BACKEND = (
    "anymail.backends.brevo.EmailBackend"
    if ANYMAIL["BREVO_API_KEY"]
    else "django.core.mail.backends.console.EmailBackend"
)

# --- Admin panel ---------------------------------------------------------------------------
UNFOLD = {
    "SITE_TITLE": "NexTurn",
    "SITE_HEADER": "NexTurn",
    "SITE_SUBHEADER": "Platform administration",
    "SITE_URL": FRONTEND_BASE_URL,
    "SITE_ICON": lambda request: static("logo.svg"),
    "SITE_FAVICONS": [
        {"rel": "icon", "type": "image/svg+xml", "href": lambda request: static("logo.svg")}
    ],
    "STYLES": [lambda request: static("admin.css")],
    "SHOW_HISTORY": True,
    "DASHBOARD_CALLBACK": "apps.reports.admin_dashboard.dashboard_callback",
    "COLORS": {
        "primary": {
            "50": "239 244 255",
            "100": "222 232 255",
            "200": "197 214 255",
            "300": "154 183 252",
            "400": "104 141 244",
            "500": "66 101 224",
            "600": "43 73 190",
            "700": "32 56 140",
            "800": "28 47 116",
            "900": "26 41 96",
            "950": "16 24 58",
        }
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": [
            {
                "title": "Platform",
                "items": [
                    {
                        "title": "Dashboard",
                        "icon": "dashboard",
                        "link": reverse_lazy("admin:index"),
                    },
                    {
                        "title": "Businesses",
                        "icon": "storefront",
                        "link": reverse_lazy("admin:businesses_business_changelist"),
                        "badge": "apps.reports.admin_dashboard.pending_badge",
                    },
                    {
                        "title": "Categories",
                        "icon": "category",
                        "link": reverse_lazy("admin:businesses_category_changelist"),
                    },
                    {
                        "title": "Service types",
                        "icon": "sell",
                        "link": reverse_lazy("admin:services_servicetype_changelist"),
                    },
                ],
            },
            {
                "title": "People",
                "separator": True,
                "items": [
                    {
                        "title": "Users",
                        "icon": "person",
                        "link": reverse_lazy("admin:accounts_user_changelist"),
                    },
                    {
                        "title": "Business roles",
                        "icon": "badge",
                        "link": reverse_lazy("admin:businesses_membership_changelist"),
                    },
                    {
                        "title": "Professionals",
                        "icon": "medical_services",
                        "link": reverse_lazy("admin:services_professional_changelist"),
                    },
                ],
            },
            {
                "title": "Operations",
                "separator": True,
                "items": [
                    {
                        "title": "Appointments",
                        "icon": "calendar_month",
                        "link": reverse_lazy("admin:appointments_appointment_changelist"),
                    },
                    {
                        "title": "Queues",
                        "icon": "format_list_numbered",
                        "link": reverse_lazy("admin:queues_queueday_changelist"),
                    },
                    {
                        "title": "Services",
                        "icon": "design_services",
                        "link": reverse_lazy("admin:services_service_changelist"),
                    },
                ],
            },
            {
                "title": "Monitoring",
                "separator": True,
                "items": [
                    {
                        "title": "Message deliveries",
                        "icon": "outgoing_mail",
                        "link": reverse_lazy("admin:notifications_notificationdelivery_changelist"),
                    },
                    {
                        "title": "Activity log",
                        "icon": "history",
                        "link": reverse_lazy("admin:audit_activitylog_changelist"),
                    },
                    {
                        "title": "Failed sign-ins",
                        "icon": "lock_person",
                        "link": reverse_lazy("admin:axes_accessattempt_changelist"),
                    },
                ],
            },
        ],
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "{levelname} {asctime} {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
}
