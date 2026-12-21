import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path):
    """可选读取 backend/.env；已存在的环境变量优先，避免覆盖命令行配置。"""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(os.path.join(BASE_DIR, ".env"))


def _env_list(name, default):
    return [item.strip() for item in os.environ.get(name, default).split(",")
            if item.strip()]


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    # 实验10：不再内置固定演示密钥。未配置时生成进程级随机密钥并告警，
    # 重启后会话失效属预期行为；生产环境应在 .env 中显式配置。
    import secrets
    import sys
    SECRET_KEY = secrets.token_urlsafe(50)
    print("[security] DJANGO_SECRET_KEY 未配置，已生成临时随机密钥（重启后失效）",
          file=sys.stderr)
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
# 本地运行时用 localhost/127.0.0.1；局域网演示可在 .env 追加本机 IP
ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'rest_framework.authtoken',
    'corsheaders',
    'profiles',
    'universities',
    'recommend',
    'rag.apps.RagConfig',
    'advisor.apps.AdvisorConfig',
    'contrib.apps.ContribConfig',
    'planning.apps.PlanningConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
]

ROOT_URLCONF = 'kaoyan.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'kaoyan.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

LANGUAGE_CODE = 'zh-hans'
TIME_ZONE = 'Asia/Shanghai'
USE_I18N = True
USE_TZ = True
STATIC_URL = 'static/'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

CORS_ALLOWED_ORIGINS = _env_list(
    "DJANGO_CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173")

# ---- 实验8：AI 任务集成配置（超时、保留期、故障注入）----
ADVISOR_TASK_TIMEOUT = int(os.environ.get("ADVISOR_TASK_TIMEOUT", "150"))
ADVISOR_RETENTION_DAYS = int(os.environ.get("ADVISOR_RETENTION_DAYS", "7"))
# 仅用于课堂演示“AI 不可用”的降级流程；默认关闭，演示时在 .env 置为 1
ADVISOR_ALLOW_FAULT_INJECTION = os.environ.get("ADVISOR_ALLOW_FAULT_INJECTION", "0") == "1"

# ---- 实验10：安全防护配置 ----
# 单访客每分钟最多创建的任务数：限制模型调用次数，防止脚本刷接口
ADVISOR_RATE_LIMIT_PER_MIN = int(os.environ.get("ADVISOR_RATE_LIMIT_PER_MIN", "40"))
# 基础安全响应头（DEBUG=0 时同样生效）
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True

LOG_DIR = os.path.join(BASE_DIR, 'logs')
os.makedirs(LOG_DIR, exist_ok=True)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'plain': {'format': '%(asctime)s %(levelname)s %(name)s %(message)s'},
    },
    'handlers': {
        'file': {
            'level': 'INFO',
            'class': 'logging.FileHandler',
            'filename': os.path.join(LOG_DIR, 'app.log'),
            'formatter': 'plain',
        },
        'advisor': {
            'level': 'INFO',
            'class': 'logging.FileHandler',
            'filename': os.path.join(LOG_DIR, 'advisor.log'),
            'formatter': 'plain',
            'encoding': 'utf-8',
        },
    },
    'loggers': {
        'recommend': {'handlers': ['file'], 'level': 'INFO'},
        'universities': {'handlers': ['file'], 'level': 'INFO'},
        'advisor': {'handlers': ['advisor'], 'level': 'INFO', 'propagate': False},
    },
}