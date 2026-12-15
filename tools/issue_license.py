"""VENDOR-ONLY tool. Never ship this file or the private key to a hospital.

  python tools/issue_license.py keygen
      -> writes vendor_private.key (KEEP SECRET, back it up); prints LICENSE_PUBLIC_KEY for server .env

  python tools/issue_license.py issue --hospital "City Care" --plan standard --months 12 [--tenant city-care]
      -> prints a licence string. --tenant binds it to one hospital (tenant id) so it cannot be reused for another.
         The licence id is printed to stderr; keep it if you may need to revoke.

  python tools/issue_license.py revoke --id <licence-id> [--list-file revoked_ids.txt]
      -> prints a signed, cumulative revocation list (all ids in the list file + this one). Send it to servers
         (POST /api/license/revocations), or host it at the URL set in LICENSE_REVOCATION_URL.
"""
import argparse
import base64
import os
import sys
import time
import uuid
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ed25519  # noqa: E402

from app import license as lic  # noqa: E402

KEYFILE = "vendor_private.key"


def _load(path):
    return ed25519.Ed25519PrivateKey.from_private_bytes(base64.b64decode(open(path, "rb").read()))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen")
    i = sub.add_parser("issue")
    i.add_argument("--hospital", required=True)
    i.add_argument("--plan", default="standard")
    i.add_argument("--months", type=int, default=12)
    i.add_argument("--tenant", default=None)
    i.add_argument("--keyfile", default=KEYFILE)
    r = sub.add_parser("revoke")
    r.add_argument("--id", required=True)
    r.add_argument("--list-file", default="revoked_ids.txt")
    r.add_argument("--keyfile", default=KEYFILE)
    a = ap.parse_args()

    if a.cmd == "keygen":
        if os.path.exists(KEYFILE):
            sys.exit(f"{KEYFILE} already exists; refusing to overwrite")
        k = ed25519.Ed25519PrivateKey.generate()
        raw = k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
        with open(KEYFILE, "wb") as f:
            f.write(base64.b64encode(raw))
        os.chmod(KEYFILE, 0o600)
        pub = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        print("Private key saved to", KEYFILE, "(back it up; never share it)")
        print("LICENSE_PUBLIC_KEY=" + lic._b64e(pub))
    elif a.cmd == "issue":
        today = date.today()
        payload = {"type": "licence", "id": str(uuid.uuid4()), "hospital": a.hospital, "plan": a.plan,
                   "issued": today.isoformat(), "expires": (today + timedelta(days=30 * a.months)).isoformat()}
        if a.tenant:
            payload["tenant"] = a.tenant
        print("licence id:", payload["id"], file=sys.stderr)
        print(lic.sign(_load(a.keyfile), payload))
    else:
        ids = set()
        if os.path.exists(a.list_file):
            ids = {x.strip() for x in open(a.list_file) if x.strip()}
        ids.add(a.id)
        with open(a.list_file, "w") as f:
            f.write("\n".join(sorted(ids)) + "\n")
        print(lic.sign(_load(a.keyfile), {"type": "revocations", "seq": int(time.time()),
                                          "revoked": sorted(ids), "issued": date.today().isoformat()}))


if __name__ == "__main__":
    main()
