"""Rate limits for the endpoints people could brute force (log in, sign up, reset).

In memory per process. With several API processes, point `storage_uri` at Redis.
Behind a reverse proxy run uvicorn with `--proxy-headers` so the client address is real.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import get_settings

limiter = Limiter(key_func=get_remote_address, headers_enabled=False)


def login_limit() -> str:
    return get_settings().login_rate_limit


def signup_limit() -> str:
    return get_settings().signup_rate_limit


def reset_limit() -> str:
    return get_settings().reset_rate_limit


def upload_limit() -> str:
    return get_settings().upload_rate_limit
