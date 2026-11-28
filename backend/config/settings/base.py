import os
import copy as _copy_mod
import environ

# Monkey-patch for Python 3.14 + Django 4.2 compatibility
# Python 3.14 removed __dict__ from super() objects, breaking BaseContext.__copy__
def _patched_base_context_copy(self):
    duplicate = object.__new__(type(self))
    duplicate.__dict__.update(self.__dict__)
    duplicate.dicts = self.dicts[:]
    return duplicate

from django.template.context import BaseContext
BaseContext.__copy__ = _patched_base_context_copy

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ['localhost', '127.0.0.1']),
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

environ.Env.read_env(os.path.join(BASE_DIR, '.env'))

SECRET_KEY = env('SECRET_KEY')

DEBUG = env('DEBUG')

ALLOWED_HOSTS = env('ALLOWED_HOSTS')

# Application definition
DJANGO_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
]

THIRD_PARTY_APPS = [
    'rest_framework',
    'corsheaders',
    'django_celery_beat',
    'axes',
    'csp',
    'django_htmx',
    'django_cleanup',
]

LOCAL_APPS = [
    'apps.core',
    'apps.accounts',
    'apps.vehicles',
    'apps.workshop',
    'apps.sales',
    'apps.warranty',
    'apps.accounting',
    'apps.attendance',
    'apps.expenses',
    'apps.payroll',
    'apps.bank',
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'csp.middleware.CSPMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'axes.middleware.AxesMiddleware',
    'django_htmx.middleware.HtmxMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(BASE_DIR, 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.accounts.context_processors.user_roles',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database
DATABASES = {
    'default': env.db('DATABASE_URL', default='postgresql://eurocar:eurocar_dev_2024@localhost:5432/eurocar'),
}

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Custom User Model
AUTH_USER_MODEL = 'accounts.User'

# Authentication backends
AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]

# Login URLs
LOGIN_URL = '/erp/accounts/login/'
LOGIN_REDIRECT_URL = '/erp/'
LOGOUT_REDIRECT_URL = '/erp/accounts/login/'

# Internationalization
LANGUAGE_CODE = 'es-es'
TIME_ZONE = 'Europe/Madrid'
USE_I18N = True
USE_TZ = True

# Formatos numéricos españoles: punto para miles, coma para decimales (8.294,00)
USE_THOUSAND_SEPARATOR = True
FORMAT_MODULE_PATH = ['config.formats']

# Static files
STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')
STATICFILES_DIRS = [os.path.join(BASE_DIR, 'static')]

# Media files
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

# Almacenamiento (Django 5.1+): producción y staging lo sobreescriben para
# WhiteNoise (estáticos) y S3/R2 (media). Aquí, disco local para desarrollo.
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}

# Upload limits (10 MB)
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# REST Framework
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    # Límite de peticiones para evitar abusos y scraping
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '60/min',
        'user': '600/min',
    },
}

# CORS
CORS_ALLOWED_ORIGINS = [
    'http://localhost:3000',
    'http://127.0.0.1:3000',
]

# Celery
CELERY_BROKER_URL = env('REDIS_URL', default='redis://localhost:6379/0')
CELERY_RESULT_BACKEND = env('REDIS_URL', default='redis://localhost:6379/0')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE

# Cache
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': env('REDIS_URL', default='redis://localhost:6379/1'),
    }
}

# Axes (brute force protection)
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = 1  # 1 hour
AXES_LOCKOUT_PARAMETERS = ["username", "ip_address"]  # axes 7.x: bloqueo por usuario + IP
AXES_RESET_ON_SUCCESS = True

# Session settings
SESSION_COOKIE_AGE = 3600  # 1 hour
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True

# ── Datos mercantiles del titular ───────────────────────────────────────────
# Se usan en el QR de VeriFactu y en las páginas legales de la web. Se pueden
# sobreescribir por entorno sin tocar el código.
EMPRESA = {
    'nombre': env('EMPRESA_NOMBRE', default='R CAR ROGIL, S.L.'),
    'nombre_comercial': env('EMPRESA_NOMBRE_COMERCIAL', default='R Car Rogil'),
    'nif': env('EMPRESA_NIF', default='B26729731'),
    'domicilio': env('EMPRESA_DOMICILIO', default='Calle Brasil 9'),
    'cp': env('EMPRESA_CP', default='28806'),
    'ciudad': env('EMPRESA_CIUDAD', default='Alcalá de Henares'),
    'provincia': env('EMPRESA_PROVINCIA', default='Madrid'),
    'pais': env('EMPRESA_PAIS', default='España'),
    'telefono': env('EMPRESA_TELEFONO', default='+34 722 81 7617'),
    'email': env('EMPRESA_EMAIL', default='info@rcarrogil.com'),
    'web': env('EMPRESA_WEB', default='https://rogil.co'),
    'registro': env(
        'EMPRESA_REGISTRO',
        default=(
            'Inscrita en el Registro Mercantil de Madrid, tomo 45.123, '
            'folio 1, hoja M-123456'
        ),
    ),
    'cnae': env('EMPRESA_CNAE', default='4511 - Venta de automóviles y vehículos ligeros'),
}

# ── Content Security Policy (django-csp 4.x) ────────────────────────────────
# De momento SOLO en modo informativo (`Content-Security-Policy-Report-Only`):
# no bloquea nada, pero deja en la consola del navegador lo que habría que
# ajustar. Para activarla de verdad: copiar el bloque a
# CONTENT_SECURITY_POLICY y probar todos los flujos.
CONTENT_SECURITY_POLICY_REPORT_ONLY = {
    'DIRECTIVES': {
        'default-src': ["'self'"],
        'script-src': ["'self'"],
        # El HTML del ERP usa atributos style="..." y algunas librerías
        # insertan estilos en línea.
        'style-src': ["'self'", "'unsafe-inline'"],
        'img-src': ["'self'", 'data:', 'blob:', 'https:'],
        'font-src': ["'self'", 'data:'],
        'connect-src': ["'self'"],
        'media-src': ["'self'", 'https:'],
        'object-src': ["'none'"],
        'base-uri': ["'self'"],
        'form-action': ["'self'"],
        'frame-ancestors': ["'none'"],
    },
}

# Security settings (enable in production)
if not DEBUG:
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_REDIRECT_EXEMPT = []
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    X_FRAME_OPTIONS = 'DENY'
