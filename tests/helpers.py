import base64
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ed25519  # noqa: E402

from app import license as lic  # noqa: E402

KEY = ed25519.Ed25519PrivateKey.generate()
PUB = lic._b64e(KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))
PNG = b"\x89PNG\r\n\x1a\n" + b"fake-image-bytes" * 4


def issue(days=30, tenant=None, lid="lic-1"):
    p = {"type": "licence", "id": lid, "hospital": "Test Hospital", "plan": "standard",
         "issued": date.today().isoformat(), "expires": (date.today() + timedelta(days=days)).isoformat()}
    if tenant:
        p["tenant"] = tenant
    return lic.sign(KEY, p)


def actor(role, tenant="default"):
    return {"username": role, "role": role, "tenant": tenant}
