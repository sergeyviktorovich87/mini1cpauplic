"""Private server foundation. Not a complete invoicing backend."""
import os
import re
import ipaddress
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("MINI_SECRET_KEY", "")
HOST = os.environ.get("MINI_HOST", "")
if len(SECRET_KEY) < 50 or len(HOST) > 253 or not all(re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label) for label in HOST.split(".")):
    raise ImproperlyConfigured("Set a strong MINI_SECRET_KEY and a single MINI_HOST")
DEBUG = False
PRODUCTION = os.environ.get("MINI_PRODUCTION","0") == "1"
PROXY_IP = None
if PRODUCTION:
    try:PROXY_IP=str(ipaddress.ip_address(os.environ["MINI_PROXY_IP"]))
    except (ValueError,KeyError):raise ImproperlyConfigured("Set exact MINI_PROXY_IP")
    if ipaddress.ip_address(PROXY_IP).is_loopback:raise ImproperlyConfigured("Use a dedicated non-loopback proxy IP")
    SECURE_HSTS_SECONDS=31536000
ALLOWED_HOSTS = [HOST]
CSRF_TRUSTED_ORIGINS = ["https://" + HOST]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
INSTALLED_APPS = ["django.contrib.auth","django.contrib.contenttypes","django.contrib.sessions","ledger"]
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware","ledger.middleware.PrivateApiMiddleware","ledger.middleware.EdgeGuardMiddleware",
              "django.contrib.sessions.middleware.SessionMiddleware",
              "django.middleware.csrf.CsrfViewMiddleware",
              "django.contrib.auth.middleware.AuthenticationMiddleware","ledger.middleware.ActorBindingMiddleware"]
DATABASES = {"default": {"ENGINE":"django.db.backends.sqlite3",
    "NAME": os.environ.get("MINI_DB", str(BASE_DIR / "data" / "mini.sqlite3")),
    "OPTIONS":{"timeout":5,"transaction_mode":"IMMEDIATE","init_command":"PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;"}}}
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "Asia/Yakutsk"
DATA_UPLOAD_MAX_MEMORY_SIZE = 131072
PASSWORD_HASHERS = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
  {"NAME":"django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
  {"NAME":"django.contrib.auth.password_validation.MinimumLengthValidator","OPTIONS":{"min_length":12}},
  {"NAME":"django.contrib.auth.password_validation.CommonPasswordValidator"},
  {"NAME":"django.contrib.auth.password_validation.NumericPasswordValidator"},
]
if os.environ.get("MINI_TEST_DB"):
    DATABASES["default"]["TEST"] = {"NAME":os.environ["MINI_TEST_DB"]}

INN_LOOKUP_ENABLED = os.getenv("MINI_INN_LOOKUP_ENABLED","0") == "1"

WORKSPACES_ENABLED = os.getenv("MINI_WORKSPACES_ENABLED","0") == "1"
