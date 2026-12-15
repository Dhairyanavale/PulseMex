"""Field-level encryption for patient PII (and optionally clinical free text / attachments).

Fernet (AES-128-CBC + HMAC-SHA256). PII_ENCRYPTION_KEYS is a comma list, NEWEST FIRST: new data is
written with the first key, any listed key can decrypt (rotation = prepend a new key, then run
`python -m app.cli rotate-pii-key`, then remove the old key). Stored values look like
'enc:v1:<token>'; legacy plaintext rows stay readable, so you can switch it on for a live system and
backfill with `python -m app.cli encrypt-pii`.
Record digests / ledger hashes are always computed on PLAINTEXT, so they survive key rotation.
Encryption protects against database/backup/disk leaks, not against a compromised application server.
"""
from cryptography.fernet import Fernet, InvalidToken, MultiFernet

PREFIX = "enc:v1:"
PII_FIELDS = ("name", "phone")
PHI_FIELDS = ("symptoms", "notes", "other_advice", "diagnosis")


class CryptoError(Exception):
    pass


class PiiCipher:
    def __init__(self, keys=None, encrypt_phi: bool = False):
        keys = [k for k in (keys or []) if k]
        self.enabled = bool(keys)
        self._f = MultiFernet([Fernet(k.encode() if isinstance(k, str) else k) for k in keys]) if keys else None
        self.encrypt_phi = encrypt_phi and self.enabled

    @property
    def fields(self):
        return PII_FIELDS + (PHI_FIELDS if self.encrypt_phi else ())

    def enc(self, value: str) -> str:
        if not self.enabled or value is None or value == "":
            return value
        return PREFIX + self._f.encrypt(value.encode()).decode()

    def dec(self, value: str) -> str:
        if not isinstance(value, str) or not value.startswith(PREFIX):
            return value                                  # plaintext / legacy / empty
        if not self.enabled:
            raise CryptoError("Encrypted data found but PII_ENCRYPTION_KEYS is not configured")
        try:
            return self._f.decrypt(value[len(PREFIX):].encode()).decode()
        except InvalidToken:
            raise CryptoError("Cannot decrypt value: wrong or missing key")

    def rotate(self, value: str) -> str:
        """Re-encrypt with the newest key (plaintext values get encrypted)."""
        if not self.enabled or not value:
            return value
        if value.startswith(PREFIX):
            try:
                return PREFIX + self._f.rotate(value[len(PREFIX):].encode()).decode()
            except InvalidToken:
                raise CryptoError("Cannot rotate value: wrong or missing key")
        return self.enc(value)

    def enc_bytes(self, data: bytes) -> bytes:
        return self._f.encrypt(data) if self.enabled else data

    def dec_bytes(self, data: bytes) -> bytes:
        try:
            return self._f.decrypt(data)
        except InvalidToken:
            raise CryptoError("Cannot decrypt attachment: wrong or missing key")


_cipher = PiiCipher()


def configure(settings) -> PiiCipher:
    global _cipher
    _cipher = PiiCipher(settings.pii_encryption_keys, settings.encrypt_phi)
    return _cipher


def cipher() -> PiiCipher:
    return _cipher


def generate_key() -> str:
    return Fernet.generate_key().decode()
