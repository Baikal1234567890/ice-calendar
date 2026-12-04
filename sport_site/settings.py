import os
from pathlib import Path
from django.core.mail.backends.console import EmailBackend

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = 'django-insecure-1qp6543u621k*!i831p2s9f7(^^9pf*=&n6eu5a*=v#3u*52vs'

DEBUG = True

ALLOWED_HOSTS = [
"icecalendar.ru",
"www.icecalendar.ru",
"127.0.0.1",
"localhost",
"*",
]

CSRF_TRUSTED_ORIGINS = [
"http://icecalendar.ru",
"https://icecalendar.ru",
"http://www.icecalendar.ru",
"https://www.icecalendar.ru",
]

REST_FRAMEWORK = {
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ]
}

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'users',
    'fixture',
    #'training',
    'rest_framework',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'sport_site.urls'

TEMPLATE_DIR = BASE_DIR / "templates"

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'sport_site.context_processors.vapid_public_key',
                'users.context_processors.unread_notifications',
            ],
        },
    },
]

WSGI_APPLICATION = 'sport_site.wsgi.application'

# Настройки аутентификации
LOGIN_URL = 'users:login'
LOGIN_REDIRECT_URL = 'home'
LOGOUT_REDIRECT_URL = 'users:login'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

AUTH_PASSWORD_VALIDATORS = [
    # {
    #     'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    # },
    # {
    #     'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    # },
    # {
    #     'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    # },
    # {
    #     'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    # },
]

LANGUAGE_CODE = 'ru-ru'

TIME_ZONE = 'Europe/Moscow'

USE_I18N = True
USE_L10N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [
    BASE_DIR / 'static',
]

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

class ReadableConsoleEmailBackend(EmailBackend):
    def write_message(self, message):
        msg = message.message()
        payload = msg.get_payload(decode=True)
        if payload:
            self.stream.write(payload.decode('utf-8', errors='replace') + '\n')
        else:
            super().write_message(message)


EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'smtp.yandex.ru'
EMAIL_PORT = 465
EMAIL_USE_SSL = True
EMAIL_HOST_USER = 'sportschooleks@yandex.ru'
EMAIL_HOST_PASSWORD = 'kjgxdadnvcjgbzps'
DEFAULT_FROM_EMAIL = 'Спортивная школа <sportschooleks@yandex.ru>'
EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'users.email_backend.UnisenderGoEmailBackend')
UNISENDER_GO_API_KEY = os.environ.get('UNISENDER_GO_API_KEY', '')
UNISENDER_GO_API_URL = os.environ.get(
    'UNISENDER_GO_API_URL',
    'https://go2.unisender.ru/ru/transactional/api/v1/email/send.json'
)
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'Спортивная школа <noreply@icecalendar.ru>')

VAPID_PUBLIC_KEY = os.environ.get("VAPID_PUBLIC_KEY", "")
VAPID_ADMIN_EMAIL = os.environ.get("VAPID_ADMIN_EMAIL", "mailto:admin@icecalendar.ru")

_vapid_priv_file = os.environ.get("VAPID_PRIVATE_KEY_FILE", "")
if _vapid_priv_file and os.path.exists(_vapid_priv_file):
    with open(_vapid_priv_file, "r", encoding="utf-8") as _f:
        VAPID_PRIVATE_KEY = _f.read()
else:
    VAPID_PRIVATE_KEY = os.environ.get("VAPID_PRIVATE_KEY", "")
