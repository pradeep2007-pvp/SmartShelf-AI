"""Security & reliability verification suite covering hashing, RBAC, CORS, SQLi resistance, secret redaction, and .gitignore."""

import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app
from database import create_sqlite_connection, init_db
from services import auth_service
from utils.config import Settings, get_settings
from utils.logging_utils import get_error_logger, get_security_logger, redact_secrets


class SmartShelfSecurityHardeningTests(unittest.TestCase):
    """Tests all 10 SmartShelf AI security controls plus .gitignore & secret-commit hygiene."""

    def setUp(self) -> None:
        self._orig_env = {
            k: os.environ.get(k)
            for k in (
                "DATABASE_URL",
                "SEMANTIC_INDEX_PATH",
                "SEMANTIC_RETRIEVAL_ENABLED",
                "ALERT_SCHEDULER_ENABLED",
                "REQUIRE_AUTH",
                "CORS_ORIGINS",
                "GROQ_API_KEY",
                "AUTH_MAX_FAILED_ATTEMPTS",
                "AUTH_LOCKOUT_SECONDS",
                "GOOGLE_CLIENT_ID",
            )
        }
        os.environ.pop("GOOGLE_CLIENT_ID", None)
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="smartshelf_sec_"))
        self.db_path = self.tmp_dir / "sec.db"

        os.environ["DATABASE_URL"] = f"sqlite:///{self.db_path.as_posix()}"
        os.environ["SEMANTIC_INDEX_PATH"] = str(self.tmp_dir / "sec.faiss")
        os.environ["SEMANTIC_RETRIEVAL_ENABLED"] = "false"
        os.environ["ALERT_SCHEDULER_ENABLED"] = "false"
        os.environ["REQUIRE_AUTH"] = "false"
        os.environ["CORS_ORIGINS"] = "http://localhost:5173,http://127.0.0.1:5173,*"
        os.environ["AUTH_MAX_FAILED_ATTEMPTS"] = "3"
        os.environ["AUTH_LOCKOUT_SECONDS"] = "60"
        get_settings.cache_clear()
        auth_service.reset_login_rate_limiter()

        init_db()
        self.app = create_app()
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        auth_service.reset_login_rate_limiter()
        for key, prev in self._orig_env.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    # 1. Secure password hashing & complexity validation
    def test_password_hashing_salted_pbkdf2_and_weak_password_rejection(self) -> None:
        h1 = auth_service.hash_password("SecurePass123!")
        h2 = auth_service.hash_password("SecurePass123!")
        self.assertTrue(h1.startswith("pbkdf2_sha256$"))
        self.assertNotEqual(h1, h2)  # Random 16-byte salt per hash
        self.assertTrue(auth_service.verify_password("SecurePass123!", h1))
        self.assertFalse(auth_service.verify_password("WrongPass123!", h1))

        # Weak passwords rejected with 422
        for weak in ("12345678", "onlyletters", "        ", "short1"):
            r = self.client.post(
                "/api/auth/register",
                json={
                    "name": "Weak Test",
                    "email": "weak@smartshelf.ai",
                    "password": weak,
                    "role": "staff",
                },
            )
            self.assertEqual(r.status_code, 422, f"Weak password unexpectedly accepted: {weak}")

        # Valid registration never returns password_hash
        ok = self.client.post(
            "/api/auth/register",
            json={
                "name": "Valid User",
                "email": "valid@smartshelf.ai",
                "password": "ValidPassword99",
                "role": "manager",
            },
        )
        self.assertEqual(ok.status_code, 201)
        self.assertNotIn("password_hash", ok.json()["user"])
        self.assertNotIn("ValidPassword99", json.dumps(ok.json()))

    # 2 & 10. Authentication, brute-force lockout, RBAC & unauthorized campaign/recommendation approval
    def test_auth_lockout_and_unauthorized_campaign_approval_blocked(self) -> None:
        staff_res = self.client.post(
            "/api/auth/register",
            json={
                "name": "Cashier Staff",
                "email": "cashier@smartshelf.ai",
                "password": "StaffPassword1",
                "role": "staff",
            },
        )
        self.assertEqual(staff_res.status_code, 201)
        staff_token = staff_res.json()["access_token"]

        owner_res = self.client.post(
            "/api/auth/register",
            json={
                "name": "Store Owner",
                "email": "boss@smartshelf.ai",
                "password": "OwnerPassword1",
                "role": "owner",
            },
        )
        self.assertEqual(owner_res.status_code, 201)
        owner_token = owner_res.json()["access_token"]

        # Brute-force rate limiter kicks in after 3 failed login attempts
        for _ in range(3):
            bad = self.client.post(
                "/api/auth/login",
                json={"email": "boss@smartshelf.ai", "password": "WrongPassword9"},
            )
            self.assertEqual(bad.status_code, 401)

        locked = self.client.post(
            "/api/auth/login",
            json={"email": "boss@smartshelf.ai", "password": "OwnerPassword1"},
        )
        self.assertEqual(locked.status_code, 429)
        self.assertEqual(locked.json()["error"]["code"], "AUTH_RATE_LIMITED")

        # Create product & pending draft campaign + recommendation
        prod = self.client.post(
            "/api/products",
            json={
                "sku": "SEC-P1",
                "name": "Cold Yogurt",
                "barcode": "890555111222",
                "category": "Dairy",
                "purchase_cost": 2.0,
                "selling_price": 4.5,
            },
        ).json()
        camp = self.client.post(
            "/api/campaigns",
            json={
                "title": "Flash Combo",
                "channel": "In-Store",
                "target_product_id": prod["id"],
                "discount_pct": 20.0,
            },
        ).json()
        rec = self.client.post(
            "/api/recommendations",
            json={
                "product_id": prod["id"],
                "recommendation_type": "markdown",
                "recommended_action": "Propose 20% off",
                "rationale": "Near expiry",
                "discount_pct": 20.0,
            },
        ).json()

        # Staff user blocked from ALL approval endpoints (403 Forbidden)
        for path in (
            f"/api/campaigns/{camp['id']}/approval",
            f"/api/workflow/approvals/campaigns/{camp['id']}",
            f"/api/recommendations/{rec['id']}/approval",
            f"/api/workflow/approvals/recommendations/{rec['id']}",
        ):
            r = self.client.patch(
                path,
                headers={"Authorization": f"Bearer {staff_token}"},
                json={"approval_status": "approved"},
            )
            self.assertEqual(r.status_code, 403, f"Expected 403 for staff on {path}: {r.text}")

        # Invalid/tampered bearer token rejected on approval endpoints (401)
        bad_tok = self.client.patch(
            f"/api/campaigns/{camp['id']}/approval",
            headers={"Authorization": f"Bearer {owner_token}_forged"},
            json={"approval_status": "approved"},
        )
        self.assertEqual(bad_tok.status_code, 401)

        # Strict global REQUIRE_AUTH=true blocks unauthenticated campaign approval too (401)
        self.client.post("/api/auth/logout")
        os.environ["REQUIRE_AUTH"] = "true"
        get_settings.cache_clear()
        with TestClient(self.app) as anon:
            r_anon = anon.patch(
                f"/api/campaigns/{camp['id']}/approval",
                json={"approval_status": "approved"},
            )
            self.assertEqual(r_anon.status_code, 401)

            # Owner token succeeds
            r_ok = anon.patch(
                f"/api/workflow/approvals/campaigns/{camp['id']}",
                headers={"Authorization": f"Bearer {owner_token}"},
                json={"approval_status": "approved"},
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.json()["approval_status"], "approved")

    # 3 & 4. Input validation + Parameterized SQLite injection resistance
    def test_parameterized_sqlite_neutralizes_sql_injection(self) -> None:
        sqli_name = "Milk'); DROP TABLE Products; DROP TABLE Batches; --"
        create = self.client.post(
            "/api/products",
            json={
                "sku": "SQLI-01",
                "name": sqli_name,
                "barcode": "890555999000",
                "category": "Dairy",
                "description": "' OR 1=1; --",
                "purchase_cost": 1.5,
                "selling_price": 3.0,
            },
        )
        self.assertEqual(create.status_code, 201, create.text)
        self.assertEqual(create.json()["name"], sqli_name)

        # Search query with SQLi payload must NOT break or drop tables
        search = self.client.get("/api/products", params={"search": "'; DROP TABLE Products; --"})
        self.assertEqual(search.status_code, 200)

        conn = create_sqlite_connection()
        try:
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table';"
                ).fetchall()
            }
            self.assertIn("Products", tables)
            self.assertIn("Batches", tables)
            cnt = conn.execute("SELECT COUNT(*) FROM Products;").fetchone()[0]
            self.assertEqual(cnt, 1)
        finally:
            conn.close()

    # 5, 6, 8 & 9. Dynamic secret fallback, Groq secret redaction, security headers & redacted logging
    def test_env_secret_protection_and_security_headers(self) -> None:
        # Unset/default secret is random per process, never static string
        s = Settings()
        self.assertNotIn("change-in-production", s.auth_secret_key)
        self.assertGreaterEqual(len(s.auth_secret_key), 32)

        # Secret redaction across groq, error, and security loggers
        secret = "gsk_" + "liveLeakCheckSecret12345"
        os.environ["GROQ_API_KEY"] = secret
        get_settings.cache_clear()
        redacted = redact_secrets(f"Failure header Authorization: Bearer {secret} GROQ_API_KEY={secret}")
        self.assertNotIn(secret, redacted)
        self.assertNotIn(secret, json.dumps(self.client.get("/api/ai/status").json()))
        self.assertTrue(len(get_error_logger().handlers[0].filters) >= 1)
        self.assertTrue(len(get_security_logger().handlers[0].filters) >= 1)

        # Security HTTP headers & Cache-Control on /api/auth/*
        h = self.client.get("/health")
        self.assertEqual(h.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(h.headers.get("x-frame-options"), "DENY")

        me_err = self.client.get("/api/auth/me")
        self.assertEqual(me_err.status_code, 401)
        self.assertEqual(me_err.headers.get("cache-control"), "no-store")

    # 7. CORS restrictions (wildcard stripped + untrusted origins blocked)
    def test_cors_restrictions_block_untrusted_origins(self) -> None:
        self.assertNotIn("*", get_settings().cors_origin_list)

        allowed = self.client.options(
            "/api/products",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type,Authorization",
            },
        )
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.headers.get("access-control-allow-origin"), "http://localhost:5173")

        blocked = self.client.options(
            "/api/products",
            headers={
                "Origin": "https://evil-attacker.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        self.assertIsNone(blocked.headers.get("access-control-allow-origin"))

    # .gitignore & zero committed secrets hygiene
    def test_gitignore_exclusions_and_no_repo_secrets(self) -> None:
        project_root = Path(__file__).resolve().parents[2]
        gitignore = (project_root / ".gitignore").read_text(encoding="utf-8")
        for required_entry in (
            ".env",
            ".env.*",
            "!.env.example",
            ".venv/",
            "venv/",
            "*.db",
            "*.sqlite",
            "*.sqlite3",
            "*.faiss",
            "__pycache__/",
            "*.py[cod]",
            "node_modules/",
            "dist/",
            "build/",
        ):
            self.assertIn(required_entry, gitignore, f"Missing '{required_entry}' in .gitignore")

        # Scan source files (excluding .env, .venv, node_modules) for any real gsk_ secret literals
        leaked = []
        for path in project_root.rglob("*"):
            if not path.is_file():
                continue
            if any(part in {".venv", "venv", "node_modules", "__pycache__", "dist"} for part in path.parts):
                continue
            if path.name == ".env" or path.suffix not in {".py", ".js", ".jsx", ".sql", ".json", ".md", ".example"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if re.search(r"gsk_[A-Za-z0-9_-]{12,}", text):
                leaked.append(str(path))
        self.assertEqual(leaked, [], f"Potential API key literal found in source files: {leaked}")

    # Google Sign-Up / Sign-In verified token flow & validation
    def test_google_oauth_signup_login_and_token_validation(self) -> None:
        cfg_off = self.client.get("/api/auth/config")
        self.assertEqual(cfg_off.status_code, 200)
        self.assertFalse(cfg_off.json()["google_oauth_enabled"])

        unconfigured = self.client.post(
            "/api/auth/google",
            json={"credential": "header.payload.signature_placeholder_token"},
        )
        self.assertEqual(unconfigured.status_code, 503)
        self.assertEqual(unconfigured.json()["error"]["code"], "GOOGLE_AUTH_NOT_CONFIGURED")

        os.environ["GOOGLE_CLIENT_ID"] = "test-google-client-id.apps.googleusercontent.com"
        get_settings.cache_clear()

        cfg_on = self.client.get("/api/auth/config")
        self.assertEqual(cfg_on.status_code, 200)
        self.assertTrue(cfg_on.json()["google_oauth_enabled"])
        self.assertEqual(
            cfg_on.json()["google_client_id"],
            "test-google-client-id.apps.googleusercontent.com",
        )

        class _FakeResp:
            def __init__(self, status_code: int, payload: dict) -> None:
                self.status_code = status_code
                self._payload = payload

            def json(self) -> dict:
                return self._payload

        future_exp = str(int(time.time()) + 3600)

        # Wrong audience rejected
        with patch(
            "services.auth_service.httpx.get",
            return_value=_FakeResp(
                200,
                {
                    "aud": "wrong-client-id.apps.googleusercontent.com",
                    "iss": "https://accounts.google.com",
                    "email": "priya@gmail.com",
                    "email_verified": "true",
                    "exp": future_exp,
                    "name": "Priya Sharma",
                },
            ),
        ):
            wrong_aud = self.client.post(
                "/api/auth/google",
                json={"credential": "header.payload.signature_placeholder_token"},
            )
            self.assertEqual(wrong_aud.status_code, 401)
            self.assertEqual(wrong_aud.json()["error"]["code"], "INVALID_GOOGLE_TOKEN")

        # Unverified email rejected
        with patch(
            "services.auth_service.httpx.get",
            return_value=_FakeResp(
                200,
                {
                    "aud": "test-google-client-id.apps.googleusercontent.com",
                    "iss": "https://accounts.google.com",
                    "email": "unverified@gmail.com",
                    "email_verified": "false",
                    "exp": future_exp,
                    "name": "Unverified User",
                },
            ),
        ):
            unverified = self.client.post(
                "/api/auth/google",
                json={"credential": "header.payload.signature_placeholder_token"},
            )
            self.assertEqual(unverified.status_code, 401)

        # Valid Google credential registers new user (auth_provider='google') then signs in cleanly
        valid_claims = {
            "aud": "test-google-client-id.apps.googleusercontent.com",
            "iss": "https://accounts.google.com",
            "email": "Priya.Sharma@gmail.com",
            "email_verified": "true",
            "exp": future_exp,
            "name": "Priya Sharma",
        }
        with patch(
            "services.auth_service.httpx.get",
            return_value=_FakeResp(200, valid_claims),
        ):
            signup = self.client.post(
                "/api/auth/google",
                json={"credential": "valid.google.id_token_value"},
            )
            self.assertEqual(signup.status_code, 200, signup.text)
            sdata = signup.json()
            self.assertTrue(sdata["is_new_user"])
            self.assertEqual(sdata["user"]["email"], "priya.sharma@gmail.com")
            self.assertEqual(sdata["user"]["auth_provider"], "google")

            me = self.client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {sdata['access_token']}"},
            )
            self.assertEqual(me.status_code, 200)
            self.assertEqual(me.json()["user"]["email"], "priya.sharma@gmail.com")

            # Subsequent login reuses existing account without creating duplicate
            login_again = self.client.post(
                "/api/auth/google",
                json={"credential": "valid.google.id_token_value"},
            )
            self.assertEqual(login_again.status_code, 200)
            self.assertFalse(login_again.json()["is_new_user"])

        # Google-only user cannot log in with an empty/arbitrary password
        pw_login = self.client.post(
            "/api/auth/login",
            json={"email": "priya.sharma@gmail.com", "password": "SomePassword1"},
        )
        self.assertEqual(pw_login.status_code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
