"""
Django settings for CEMS project.
"""
import hashlib
import importlib.util
import os
from pathlib import Path

import dj_database_url
from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent
IS_VERCEL = bool(os.environ.get('VERCEL'))

SECRET_KEY = config(
    'SECRET_KEY',
    default='django-insecure-r_b)!q!^y&++uppxlghqqy&ty3=$l6!*5)c2gbee(&gfii&2ej',
)

# Default to DEBUG=False on Vercel (enables cached template loader and disables
# per-request SQL query logging) and DEBUG=True for local development.
DEBUG = config('DEBUG', default=not IS_VERCEL, cast=bool)

ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='*', cast=Csv())

SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
_csrf_trusted = [
    origin for origin in config(
        'CSRF_TRUSTED_ORIGINS',
        default='https://*.vercel.app' if IS_VERCEL else '',
        cast=Csv(),
    )
    if origin
]
if _csrf_trusted:
    CSRF_TRUSTED_ORIGINS = _csrf_trusted

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    # CEMS apps
    'events',
    'registrations',
    'dashboard',
    'accounts',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    *(
        ['whitenoise.middleware.WhiteNoiseMiddleware']
        if importlib.util.find_spec('whitenoise') is not None
        else []
    ),
    'django.middleware.gzip.GZipMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'cems.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'cems.context_processors.static_version',
            ],
        },
    },
]

WSGI_APPLICATION = 'cems.wsgi.application'

_database_url = config('DATABASE_URL', default='').strip()
_db_conn_max_age = config(
    'DB_CONN_MAX_AGE',
    default=0 if IS_VERCEL else 600,
    cast=int,
)

if _database_url and _database_url.lower() not in ('sqlite', 'none'):
    _is_sqlite_url = _database_url.startswith('sqlite:')
    DATABASES = {
        'default': dj_database_url.parse(
            _database_url,
            conn_max_age=0 if _is_sqlite_url else _db_conn_max_age,
            conn_health_checks=not _is_sqlite_url,
            ssl_require=not _is_sqlite_url,
        )
    }
    if not _is_sqlite_url:
        DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# Signed-cookie sessions eliminate a django_session DB round-trip on every request.
SESSION_ENGINE = 'django.contrib.sessions.backends.signed_cookies'
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = IS_VERCEL
CSRF_COOKIE_SECURE = IS_VERCEL

# Warm-container in-memory cache for read-heavy lookup data (e.g., departments).
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'cems-locmem-cache',
        'TIMEOUT': 300,
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Manila'
USE_I18N = True
USE_TZ = True

# Static files (served efficiently by WhiteNoise even when DEBUG=False)
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
WHITENOISE_USE_FINDERS = True
WHITENOISE_MAX_AGE = 3600


def _compute_static_version(base_dir: Path) -> str:
    """Compute a deterministic 10-char content hash over bundled static assets."""
    hasher = hashlib.md5(usedforsecurity=False)
    hashed_any = False
    for rel_path in (
        'static/css/tailwind.min.css',
        'static/css/custom.css',
        'static/js/ux.js',
        'static/img/urs-logo.png',
        'static/img/favicon.png',
    ):
        asset_path = base_dir / rel_path
        if asset_path.is_file():
            hasher.update(rel_path.encode('utf-8'))
            hasher.update(asset_path.read_bytes())
            hashed_any = True
    if hashed_any:
        return hasher.hexdigest()[:10]
    return (os.environ.get('VERCEL_GIT_COMMIT_SHA') or 'dev')[:10]


STATIC_VERSION = _compute_static_version(BASE_DIR)

# Media files (uploaded images stored in PostgreSQL; bundled files in MEDIA_ROOT)
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

STORAGES = {
    'default': {
        'BACKEND': 'events.storage.DatabaseMediaStorage',
    },
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}

# Auth
LOGIN_URL = '/admin-panel/login/'
LOGIN_REDIRECT_URL = '/admin-panel/dashboard/'
LOGOUT_REDIRECT_URL = '/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
