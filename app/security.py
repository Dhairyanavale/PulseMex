"""Password hashing (scrypt, stdlib) and JWT helpers."""
import base64
import hashlib
import hmac
import os
import time

import jwt  # PyJWT

_N, _R, _P = 2 ** 14, 8, 1


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt${}${}".format(base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_b64, dk_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(dk_b64)
        dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=len(expected))
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


DUMMY_HASH = hash_password("not-a-real-password")   # burned on unknown usernames to even out timing


def create_token(username: str, role: str, secret: str, ttl_minutes: int, tenant: str = None, extra: dict = None) -> str:
    now = int(time.time())
    claims = {"sub": username, "role": role, "iat": now, "exp": now + ttl_minutes * 60}
    if tenant:
        claims["tid"] = tenant
    if extra:
        claims.update(extra)
    return jwt.encode(claims, secret, algorithm="HS256")


def decode_token(token: str, secret: str) -> dict:
    return jwt.decode(token, secret, algorithms=["HS256"])
