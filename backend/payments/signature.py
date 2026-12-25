import hashlib
import hmac
from datetime import datetime

MAX_AGE_SECONDS = 5 * 60


def sign(secret: str, timestamp: int | str, raw_body: bytes) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + raw_body, hashlib.sha256).hexdigest()


def is_valid(secret: str, timestamp: str, signature: str, raw_body: bytes, now: datetime) -> bool:
    if not (timestamp.isascii() and timestamp.isdigit() and len(timestamp) <= 12):
        return False
    if abs(now.timestamp() - int(timestamp)) > MAX_AGE_SECONDS:
        return False
    # compare_digest takes the same time wherever the first difference is
    return hmac.compare_digest(sign(secret, timestamp, raw_body).encode(), signature.encode())
