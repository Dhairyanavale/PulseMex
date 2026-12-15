import secrets
import unittest

from tests.helpers import PUB

from app.config import Settings
from app import crypto


def prod(**kw):
    base = dict(env="production", jwt_secret=secrets.token_urlsafe(48), cors_origins=["https://app.hospital.example"],
                license_public_key=PUB)
    base.update(kw)
    return Settings(**base)


def cloud(**kw):
    base = dict(deployment_mode="cloud", database_url="postgresql://u:p@db/pm?sslmode=require",
                pii_encryption_keys=[crypto.generate_key()], object_store="s3", s3_bucket="b")
    base.update(kw)
    return prod(**base)


class ConfigTests(unittest.TestCase):
    def has(self, s, text):
        return any(text in p for p in s.problems())

    def test_valid_lan_and_cloud_production_configs(self):
        self.assertEqual(prod().problems(), [])
        self.assertEqual(cloud().problems(), [])
        prod().validate()

    def test_development_is_permissive(self):
        self.assertEqual(Settings().problems(), [])

    def test_jwt_secret_rules(self):
        for bad in ("", "dev-only-change-me", Settings().jwt_secret, "short", "a" * 40):
            self.assertTrue(self.has(prod(jwt_secret=bad), "JWT_SECRET"), bad)

    def test_cors_rules(self):
        self.assertTrue(self.has(prod(cors_origins=["*"]), "CORS_ORIGINS"))
        self.assertTrue(self.has(prod(cors_origins=["https://*.example.com"]), "wildcards"))
        self.assertTrue(self.has(prod(cors_origins=["not-a-url"]), "must look like"))
        self.assertTrue(self.has(cloud(cors_origins=["http://app.example.com"]), "https in cloud"))

    def test_licence_rules(self):
        self.assertTrue(self.has(prod(license_public_key=""), "LICENSE_PUBLIC_KEY is required"))
        self.assertTrue(self.has(prod(license_required=False), "ALLOW_UNLICENSED_PRODUCTION"))
        self.assertEqual(prod(license_required=False, allow_unlicensed_production=True).problems(), [])
        self.assertTrue(self.has(Settings(license_public_key="garbage"), "valid base64url Ed25519"))

    def test_cloud_mode_requirements(self):
        self.assertTrue(self.has(cloud(database_url=""), "requires DATABASE_URL=postgresql"))
        self.assertTrue(self.has(cloud(database_url="sqlite:///x.db"), "requires DATABASE_URL=postgresql"))
        self.assertTrue(self.has(cloud(database_url="postgresql://u:p@db/pm"), "sslmode"))
        self.assertEqual(cloud(database_url="postgresql://u:p@db/pm", db_allow_insecure_transport=True).problems(), [])
        self.assertTrue(self.has(cloud(pii_encryption_keys=[]), "PII_ENCRYPTION_KEYS is required"))
        self.assertTrue(self.has(cloud(object_store="local"), "OBJECT_STORE=s3"))
        self.assertTrue(self.has(cloud(state_backend="memory"), "multiple instances"))

    def test_format_checks_apply_in_every_environment(self):
        self.assertTrue(self.has(Settings(pii_encryption_keys=["nope"]), "invalid Fernet key"))
        self.assertTrue(self.has(Settings(state_backend="redis"), "REDIS_URL"))
        self.assertTrue(self.has(Settings(object_store="s3"), "S3_BUCKET"))
        self.assertTrue(self.has(Settings(database_url="mysql://x"), "DATABASE_URL"))
        self.assertTrue(self.has(Settings(db_pool_min=5, db_pool_max=2), "DB_POOL_MIN"))
        self.assertTrue(self.has(Settings(jwt_ttl_minutes=1), "JWT_TTL_MINUTES"))
        self.assertTrue(self.has(Settings(deployment_mode="edge"), "DEPLOYMENT_MODE"))

    def test_auto_export_settings_are_checked(self):
        self.assertEqual(Settings(auto_export_dir="/tmp/x", auto_export_seconds=30).problems(), [])
        self.assertTrue(self.has(Settings(auto_export_dir="/tmp/x", auto_export_seconds=1), "AUTO_EXPORT_SECONDS"))
        self.assertTrue(self.has(Settings(export_utc_offset_minutes=5000), "EXPORT_UTC_OFFSET_MINUTES"))
        self.assertTrue(self.has(Settings(auto_export_dir="/tmp/x", auto_export_full_pii=True, pii_encryption_keys=[crypto.generate_key()]), "defeats PII_ENCRYPTION_KEYS"))
        self.assertEqual(Settings(auto_export_dir="/tmp/x", auto_export_full_pii=True).problems(), [])     # allowed when you do not encrypt PII
        self.assertTrue(self.has(cloud(auto_export_dir="/data/x"), "single-node"))

    def test_all_problems_are_reported_together(self):
        with self.assertRaises(RuntimeError) as cm:
            Settings(env="production", deployment_mode="cloud").validate()
        msg = str(cm.exception)
        for needle in ("JWT_SECRET", "CORS_ORIGINS", "LICENSE_PUBLIC_KEY", "DATABASE_URL", "PII_ENCRYPTION_KEYS"):
            self.assertIn(needle, msg)


if __name__ == "__main__":
    unittest.main()
