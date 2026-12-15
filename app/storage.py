"""Object storage for attachments and backups: local disk (LAN) or S3-compatible (cloud/MinIO)."""
import os
import re
import tempfile


class ObjectStore:
    name = "base"

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: raise NotImplementedError
    def get(self, key: str) -> bytes: raise NotImplementedError
    def delete(self, key: str) -> None: raise NotImplementedError
    def list(self, prefix: str = "") -> list: raise NotImplementedError
    def ping(self) -> bool: raise NotImplementedError


_SAFE_KEY = re.compile(r"^[A-Za-z0-9._/\-]+$")


def _check_key(key: str) -> str:
    if not _SAFE_KEY.match(key) or ".." in key.split("/") or key.startswith("/"):
        raise ValueError(f"unsafe object key: {key!r}")
    return key


class LocalStore(ObjectStore):
    name = "local"

    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        os.makedirs(self.root, exist_ok=True)

    def _path(self, key):
        p = os.path.abspath(os.path.join(self.root, _check_key(key)))
        if not p.startswith(self.root + os.sep):
            raise ValueError("key escapes storage root")
        return p

    def put(self, key, data, content_type="application/octet-stream"):
        p = self._path(key)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p))
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, p)                                   # atomic

    def get(self, key):
        with open(self._path(key), "rb") as f:
            return f.read()

    def delete(self, key):
        try:
            os.remove(self._path(key))
        except FileNotFoundError:
            pass

    def list(self, prefix=""):
        out = []
        for d, _, files in os.walk(self.root):
            for fn in files:
                k = os.path.relpath(os.path.join(d, fn), self.root).replace(os.sep, "/")
                if k.startswith(prefix):
                    out.append(k)
        return sorted(out)

    def ping(self):
        return os.access(self.root, os.W_OK)


class S3Store(ObjectStore):
    name = "s3"

    def __init__(self, bucket, prefix="", endpoint_url="", region="", sse="", client=None):
        if client is None:
            import boto3  # pip install boto3
            client = boto3.client("s3", endpoint_url=endpoint_url or None, region_name=region or None)
        self.c, self.bucket, self.sse = client, bucket, sse
        self.prefix = prefix if prefix.endswith("/") or not prefix else prefix + "/"

    def _k(self, key):
        return self.prefix + _check_key(key)

    def put(self, key, data, content_type="application/octet-stream"):
        extra = {"ServerSideEncryption": self.sse} if self.sse else {}
        self.c.put_object(Bucket=self.bucket, Key=self._k(key), Body=data, ContentType=content_type, **extra)

    def get(self, key):
        return self.c.get_object(Bucket=self.bucket, Key=self._k(key))["Body"].read()

    def delete(self, key):
        self.c.delete_object(Bucket=self.bucket, Key=self._k(key))

    def list(self, prefix=""):
        out, token = [], None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": self.prefix + prefix}
            if token:
                kw["ContinuationToken"] = token
            r = self.c.list_objects_v2(**kw)
            out += [o["Key"][len(self.prefix):] for o in r.get("Contents", [])]
            if not r.get("IsTruncated"):
                return sorted(out)
            token = r["NextContinuationToken"]

    def ping(self):
        self.c.head_bucket(Bucket=self.bucket)
        return True


def make_store(settings) -> ObjectStore:
    if settings.object_store == "s3":
        return S3Store(settings.s3_bucket, settings.s3_prefix, settings.s3_endpoint_url,
                       settings.s3_region, settings.s3_sse)
    return LocalStore(settings.local_storage_dir)
