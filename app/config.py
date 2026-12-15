"""Runtime configuration (environment variables). See .env.example and docs/DEPLOYMENT.md.

Settings() can be built directly (tests, scripts) with no validation; load_settings() reads the
environment and runs validate(), which in APP_ENV=production refuses to start on unsafe config
and reports *all* problems at once.
"""
import os
import re
from dataclasses import dataclass, field
from typing import List

STATE_BACKENDS = ("auto", "memory", "db", "redis")
# Dev-only default. 32+ bytes so PyJWT does not warn about a short HMAC key; production refuses it.
DEV_JWT_SECRET = "dev-only-change-me-dev-only-change-me"
KNOWN_DEV_SECRETS = ("", "dev-only-change-me", DEV_JWT_SECRET)
TENANT_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        raise RuntimeError(f"{name} must be an integer")


def _list(name: str) -> List[str]:
    return [x.strip() for x in os.getenv(name, "").split(",") if x.strip()]


@dataclass
class Settings:
    env: str = "development"
    deployment_mode: str = "lan"            # "lan" (single node, SQLite ok) | "cloud" (multi-instance)
    # --- database ---
    database_url: str = ""                  # postgresql://... | sqlite:///path ; empty -> db_path
    db_path: str = "./data/pulsemex.db"     # SQLite file (or ":memory:")
    db_pool_min: int = 1
    db_pool_max: int = 10
    db_connect_timeout: int = 10
    db_allow_insecure_transport: bool = False
    auto_migrate: bool = True
    # --- auth ---
    jwt_secret: str = DEV_JWT_SECRET
    jwt_ttl_minutes: int = 480
    # --- tenancy / licensing ---
    multi_tenant: bool = False
    default_tenant: str = "default"
    license_required: bool = True
    license_public_key: str = ""
    license_grace_days: int = 7
    allow_unlicensed_production: bool = False
    license_revocation_url: str = ""
    # --- web ---
    cors_origins: list = field(default_factory=lambda: ["*"])
    frontend_dir: str = "./frontend"
    # --- shared transient state / rate limiting ---
    redis_url: str = ""
    state_backend: str = "auto"             # auto = redis if REDIS_URL else database
    rate_limit_per_minute: int = 0          # per client IP, all endpoints; 0 = off
    login_ip_limit_per_minute: int = 30
    # --- PII / PHI protection ---
    pii_encryption_keys: list = field(default_factory=list)   # Fernet keys, newest first
    encrypt_phi: bool = False               # also encrypt clinical free text + report text
    # --- object storage (attachments, backups) ---
    object_store: str = "local"             # local | s3
    local_storage_dir: str = "./data/objects"
    s3_bucket: str = ""
    s3_prefix: str = "pulsemex/"
    s3_endpoint_url: str = ""               # MinIO / other S3-compatible
    s3_region: str = ""
    s3_sse: str = ""                        # "AES256" or "aws:kms"
    allow_local_storage_in_cloud: bool = False
    max_attachment_mb: int = 10
    # --- Excel export ---
    export_utc_offset_minutes: int = 0       # e.g. 330 for India (IST) so Excel shows local time
    auto_export_dir: str = ""                # folder kept up to date with .xlsx files (single-node installs)
    auto_export_seconds: int = 30
    auto_export_full_pii: bool = False       # False = patient names/phones masked in the auto-export files

    @property
    def db_target(self) -> str:
        return self.database_url or self.db_path

    @property
    def uses_postgres(self) -> bool:
        return self.db_target.startswith(("postgres://", "postgresql://"))

    def problems(self) -> List[str]:
        p: List[str] = []
        prod = self.env == "production"
        if self.deployment_mode not in ("lan", "cloud"):
            p.append("DEPLOYMENT_MODE must be 'lan' or 'cloud'")
        if self.state_backend not in STATE_BACKENDS:
            p.append(f"STATE_BACKEND must be one of {STATE_BACKENDS}")
        if self.state_backend == "redis" and not self.redis_url:
            p.append("STATE_BACKEND=redis needs REDIS_URL")
        if self.object_store not in ("local", "s3"):
            p.append("OBJECT_STORE must be 'local' or 's3'")
        if self.object_store == "s3" and not self.s3_bucket:
            p.append("OBJECT_STORE=s3 needs S3_BUCKET")
        if self.database_url and not self.database_url.startswith(("postgres://", "postgresql://", "sqlite:///")):
            p.append("DATABASE_URL must start with postgresql://, postgres:// or sqlite:///")
        if not 5 <= self.jwt_ttl_minutes <= 1440:
            p.append("JWT_TTL_MINUTES must be between 5 and 1440")
        if not 1 <= self.db_pool_min <= self.db_pool_max:
            p.append("DB_POOL_MIN must be >= 1 and <= DB_POOL_MAX")
        if not TENANT_RE.match(self.default_tenant) and self.default_tenant != "default":
            p.append("DEFAULT_TENANT must match [a-z0-9][a-z0-9-]{1,40}")
        if not -840 <= self.export_utc_offset_minutes <= 840:
            p.append("EXPORT_UTC_OFFSET_MINUTES must be between -840 and 840")
        if self.auto_export_dir and not 5 <= self.auto_export_seconds <= 3600:
            p.append("AUTO_EXPORT_SECONDS must be between 5 and 3600")
        if self.auto_export_dir and self.auto_export_full_pii and self.pii_encryption_keys:
            p.append("AUTO_EXPORT_FULL_PII writes plaintext patient names to disk and defeats PII_ENCRYPTION_KEYS; leave it off")
        if self.auto_export_dir and self.deployment_mode == "cloud":
            p.append("AUTO_EXPORT_DIR is for single-node installs; in cloud mode use the live links instead")
        if not 1 <= self.max_attachment_mb <= 100:
            p.append("MAX_ATTACHMENT_MB must be 1..100")
        for k in self.pii_encryption_keys:
            try:
                from cryptography.fernet import Fernet
                Fernet(k.encode())
            except Exception:
                p.append("PII_ENCRYPTION_KEYS holds an invalid Fernet key "
                         "(generate: python -m app.cli gen-key)")
                break
        if self.license_public_key:
            try:
                import base64
                raw = base64.urlsafe_b64decode(self.license_public_key + "=" * (-len(self.license_public_key) % 4))
                if len(raw) != 32:
                    raise ValueError
            except Exception:
                p.append("LICENSE_PUBLIC_KEY is not a valid base64url Ed25519 public key")
        if not prod:
            return p

        # ---- production-only rules ----
        if self.jwt_secret in KNOWN_DEV_SECRETS or len(self.jwt_secret) < 32 or len(set(self.jwt_secret)) < 10:
            p.append("JWT_SECRET must be 32+ random characters (python -c \"import secrets;print(secrets.token_urlsafe(48))\")")
        if "*" in self.cors_origins or not self.cors_origins:
            p.append("CORS_ORIGINS must list your frontend origin(s); '*' is not allowed in production")
        for o in self.cors_origins:
            if o != "*" and not re.match(r"^https?://[^*\s]+$", o):
                p.append(f"CORS_ORIGINS entry '{o}' must look like https://host[:port] (no wildcards)")
            if self.deployment_mode == "cloud" and o.startswith("http://") and "localhost" not in o:
                p.append(f"CORS_ORIGINS entry '{o}' must be https in cloud mode")
        if self.license_required:
            if not self.license_public_key:
                p.append("LICENSE_PUBLIC_KEY is required when LICENSE_REQUIRED=true")
        elif not self.allow_unlicensed_production:
            p.append("LICENSE_REQUIRED=false in production needs ALLOW_UNLICENSED_PRODUCTION=true (explicit opt-in)")
        if self.deployment_mode == "cloud":
            if not self.uses_postgres:
                p.append("DEPLOYMENT_MODE=cloud requires DATABASE_URL=postgresql://... (SQLite cannot be shared by replicas)")
            elif "sslmode=" not in self.database_url and not self.db_allow_insecure_transport:
                p.append("DATABASE_URL needs ?sslmode=require (or verify-full); set DB_ALLOW_INSECURE_TRANSPORT=true only on a private network")
            if not self.pii_encryption_keys:
                p.append("PII_ENCRYPTION_KEYS is required in cloud mode (patient PII must be encrypted at rest)")
            if self.object_store == "local" and not self.allow_local_storage_in_cloud:
                p.append("OBJECT_STORE=s3 is required in cloud mode (local disk is not shared between replicas)")
            if self.state_backend == "memory":
                p.append("STATE_BACKEND=memory cannot be used with multiple instances")
        return p

    def validate(self) -> None:
        probs = self.problems()
        if probs:
            raise RuntimeError("Invalid configuration:\n  - " + "\n  - ".join(probs))


def load_settings() -> Settings:
    origins = _list("CORS_ORIGINS") or ["*"]
    s = Settings(
        env=os.getenv("APP_ENV", "development"),
        deployment_mode=os.getenv("DEPLOYMENT_MODE", "lan"),
        database_url=os.getenv("DATABASE_URL", ""),
        db_path=os.getenv("DB_PATH", "./data/pulsemex.db"),
        db_pool_min=_int("DB_POOL_MIN", 1),
        db_pool_max=_int("DB_POOL_MAX", 10),
        db_connect_timeout=_int("DB_CONNECT_TIMEOUT", 10),
        db_allow_insecure_transport=_bool("DB_ALLOW_INSECURE_TRANSPORT", False),
        auto_migrate=_bool("AUTO_MIGRATE", True),
        jwt_secret=os.getenv("JWT_SECRET", DEV_JWT_SECRET),
        jwt_ttl_minutes=_int("JWT_TTL_MINUTES", 480),
        multi_tenant=_bool("MULTI_TENANT", False),
        default_tenant=os.getenv("DEFAULT_TENANT", "default"),
        license_required=_bool("LICENSE_REQUIRED", True),
        license_public_key=os.getenv("LICENSE_PUBLIC_KEY", ""),
        license_grace_days=_int("LICENSE_GRACE_DAYS", 7),
        allow_unlicensed_production=_bool("ALLOW_UNLICENSED_PRODUCTION", False),
        license_revocation_url=os.getenv("LICENSE_REVOCATION_URL", ""),
        cors_origins=origins,
        frontend_dir=os.getenv("FRONTEND_DIR", "./frontend"),
        redis_url=os.getenv("REDIS_URL", ""),
        state_backend=os.getenv("STATE_BACKEND", "auto"),
        rate_limit_per_minute=_int("RATE_LIMIT_PER_MINUTE", 0),
        login_ip_limit_per_minute=_int("LOGIN_IP_LIMIT_PER_MINUTE", 30),
        pii_encryption_keys=_list("PII_ENCRYPTION_KEYS"),
        encrypt_phi=_bool("ENCRYPT_PHI", False),
        object_store=os.getenv("OBJECT_STORE", "local"),
        local_storage_dir=os.getenv("LOCAL_STORAGE_DIR", "./data/objects"),
        s3_bucket=os.getenv("S3_BUCKET", ""),
        s3_prefix=os.getenv("S3_PREFIX", "pulsemex/"),
        s3_endpoint_url=os.getenv("S3_ENDPOINT_URL", ""),
        s3_region=os.getenv("S3_REGION", ""),
        s3_sse=os.getenv("S3_SSE", ""),
        allow_local_storage_in_cloud=_bool("ALLOW_LOCAL_STORAGE_IN_CLOUD", False),
        max_attachment_mb=_int("MAX_ATTACHMENT_MB", 10),
        export_utc_offset_minutes=_int("EXPORT_UTC_OFFSET_MINUTES", 0),
        auto_export_dir=os.getenv("AUTO_EXPORT_DIR", ""),
        auto_export_seconds=_int("AUTO_EXPORT_SECONDS", 30),
        auto_export_full_pii=_bool("AUTO_EXPORT_FULL_PII", False),
    )
    s.validate()
    return s
