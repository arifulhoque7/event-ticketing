import uuid

from config.settings import *  # noqa: F403

PAYMENT_WEBHOOK_SECRET = "whsec_fullstack_test"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": f"{REDIS_URL}/15",  # noqa: F405
        "KEY_PREFIX": uuid.uuid4().hex,  # two test runs at the same time do not share counters
    }
}
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [f"{REDIS_URL}/14"], "prefix": uuid.uuid4().hex},  # noqa: F405
    }
}
# Background jobs run inline, so a test sees their effect without a worker.
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
HOLD_REQUESTS_PER_MINUTE = 100_000
LOGIN_ATTEMPTS_PER_MINUTE = 100_000
