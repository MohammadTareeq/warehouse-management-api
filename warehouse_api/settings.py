import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

from .database import database_settings


BASE_DIR = Path(__file__).resolve().parent.parent
PRODUCTION = os.environ.get("WAREHOUSE_PRODUCTION") == "1" or os.environ.get("RENDER") == "true"
RENDER_GIT_COMMIT = os.environ.get("RENDER_GIT_COMMIT", "")

SESSION_COOKIE_SECURE = PRODUCTION or os.environ.get("DJANGO_SECURE_COOKIES") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if PRODUCTION and (not SECRET_KEY or len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5
                   or SECRET_KEY.startswith("django-insecure-")):
    raise ImproperlyConfigured("Set a stable, randomly generated DJANGO_SECRET_KEY of at least 50 characters.")
if not SECRET_KEY:
    if SESSION_COOKIE_SECURE:
        raise ImproperlyConfigured("Set DJANGO_SECRET_KEY when enabling secure cookies.")
    SECRET_KEY = get_random_secret_key()
DEBUG = not PRODUCTION and os.environ.get("DJANGO_DEBUG") == "1"
host_default = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "") if PRODUCTION else "127.0.0.1,localhost,[::1]"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", host_default).split(",")
    if host.strip()
]
if PRODUCTION and (not ALLOWED_HOSTS or any("*" in host or host.startswith(".") for host in ALLOWED_HOSTS)):
    raise ImproperlyConfigured("Use exact hostnames in DJANGO_ALLOWED_HOSTS or RENDER_EXTERNAL_HOSTNAME.")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "rest_framework",
    "warehouse",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "warehouse_api.urls"
WSGI_APPLICATION = "warehouse_api.wsgi.application"

DATABASES = {"default": database_settings(BASE_DIR, os.environ, production=PRODUCTION)}
TEST_RUNNER = "warehouse_api.test_runner.WarehouseTestRunner"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["warehouse.permissions.WarehouseAccess"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

CSRF_FAILURE_VIEW = "warehouse.views.csrf_failure"
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"

if PRODUCTION:
    for origin in CSRF_TRUSTED_ORIGINS:
        try:
            parsed = urlsplit(origin)
        except ValueError:
            raise ImproperlyConfigured("Use exact HTTPS origins in DJANGO_CSRF_TRUSTED_ORIGINS.") from None
        if (parsed.scheme != "https" or not parsed.hostname or parsed.hostname.startswith(".")
                or "*" in parsed.netloc or "@" in parsed.netloc or origin != f"https://{parsed.netloc}"):
            raise ImproperlyConfigured("Use exact HTTPS origins in DJANGO_CSRF_TRUSTED_ORIGINS.")

    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    # Render's edge redirects public HTTP. Internal health probes still need to query the database.
    SECURE_REDIRECT_EXEMPT = [r"\Aapi/health/\Z"]
    SECURE_HSTS_SECONDS = 86400

TIME_ZONE = "UTC"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
