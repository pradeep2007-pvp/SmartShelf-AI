"""Authentication, salted PBKDF2 password hashing, signed token verification, and role-based access dependencies."""

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from typing import Any

from fastapi import Depends, Request, status
import httpx

from database import db_transaction
from utils.config import get_settings
from utils.exceptions import AppException, ConflictException
from utils.logging_utils import get_security_logger

SESSION_COOKIE_NAME = "smartshelf_session"
OWNER_ROLES = {"owner", "manager"}
security_logger = get_security_logger()

_FAILED_LOGIN_ATTEMPTS: dict[str, list[float]] = {}
_RATE_LIMIT_LOCK = threading.Lock()


def reset_login_rate_limiter() -> None:
    """Clears in-memory failed login tracking (for isolated test suites)."""
    with _RATE_LIMIT_LOCK:
        _FAILED_LOGIN_ATTEMPTS.clear()


def _check_login_rate_limit(email: str) -> None:
    settings = get_settings()
    now = time.monotonic()
    cutoff = now - float(settings.auth_lockout_seconds)
    with _RATE_LIMIT_LOCK:
        recent = [ts for ts in _FAILED_LOGIN_ATTEMPTS.get(email, []) if ts >= cutoff]
        _FAILED_LOGIN_ATTEMPTS[email] = recent
        if len(recent) >= settings.auth_max_failed_attempts:
            security_logger.warning("Auth brute-force lockout triggered email=%s", email)
            raise AppException(
                message="Too many failed login attempts. Please wait before retrying.",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                code="AUTH_RATE_LIMITED",
            )


def _record_failed_login(email: str) -> None:
    now = time.monotonic()
    with _RATE_LIMIT_LOCK:
        _FAILED_LOGIN_ATTEMPTS.setdefault(email, []).append(now)


def _clear_failed_logins(email: str) -> None:
    with _RATE_LIMIT_LOCK:
        _FAILED_LOGIN_ATTEMPTS.pop(email, None)


def hash_password(password: str) -> str:
    """Computes a salted PBKDF2-HMAC-SHA256 digest; plain-text passwords are never stored."""
    salt_hex = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        120_000,
    ).hex()
    return f"pbkdf2_sha256${salt_hex}${digest}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Constant-time verification against a stored pbkdf2_sha256 digest."""
    if not stored_hash or "$" not in stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    _, salt_hex, expected_hex = parts
    try:
        salt_bytes = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    candidate_hex = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        120_000,
    ).hex()
    return hmac.compare_digest(candidate_hex, expected_hex)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * ((4 - len(encoded) % 4) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def create_access_token(user: dict[str, Any]) -> str:
    """Issues a short-lived HMAC-SHA256 signed bearer token."""
    settings = get_settings()
    now = int(time.time())
    payload = {
        "sub": int(user["id"]),
        "email": user["email"],
        "name": user["name"],
        "role": user["role"],
        "iat": now,
        "exp": now + int(settings.auth_token_ttl_seconds),
    }
    body_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(
        settings.auth_secret_key.encode("utf-8"),
        body_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{body_b64}.{_b64url_encode(sig)}"


def verify_access_token(token: str) -> dict[str, Any]:
    """Validates HMAC-SHA256 token signature and expiration."""
    settings = get_settings()
    if "." not in token:
        raise AppException(
            message="Invalid authentication token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHORIZED",
        )
    body_b64, sig_b64 = token.split(".", 1)
    expected_sig = hmac.new(
        settings.auth_secret_key.encode("utf-8"),
        body_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise AppException(
            message="Malformed authentication token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHORIZED",
        ) from exc

    if not hmac.compare_digest(actual_sig, expected_sig):
        raise AppException(
            message="Invalid authentication signature.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHORIZED",
        )

    try:
        payload = json.loads(_b64url_decode(body_b64).decode("utf-8"))
    except Exception as exc:
        raise AppException(
            message="Invalid token payload.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHORIZED",
        ) from exc

    if int(payload.get("exp", 0)) < int(time.time()):
        raise AppException(
            message="Authentication token has expired.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="TOKEN_EXPIRED",
        )
    return payload


def _public_user_dict(row: Any) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "email": row["email"],
        "role": row["role"],
        "auth_provider": row["auth_provider"],
        "created_at": row["created_at"],
    }


def register_user(*, name: str, email: str, password: str, role: str = "manager") -> dict[str, Any]:
    """Creates a new user account with salted PBKDF2 password hash and signed token."""
    normalized_email = email.strip().lower()
    password_hash = hash_password(password)
    with db_transaction() as conn:
        existing = conn.execute(
            "SELECT id FROM Users WHERE LOWER(email) = ?;", (normalized_email,)
        ).fetchone()
        if existing:
            raise ConflictException(message="An account with this email already exists.")
        cursor = conn.execute(
            """
            INSERT INTO Users (name, email, password_hash, auth_provider, role)
            VALUES (?, ?, ?, 'email', ?);
            """,
            (name.strip(), normalized_email, password_hash, role),
        )
        row = conn.execute("SELECT * FROM Users WHERE id = ?;", (cursor.lastrowid,)).fetchone()
        user = _public_user_dict(row)
    token = create_access_token(user)
    security_logger.info("User registered id=%s email=%s role=%s", user["id"], user["email"], user["role"])
    return {"user": user, "access_token": token, "token_type": "bearer"}


def authenticate_user(*, email: str, password: str) -> dict[str, Any]:
    """Authenticates an email/password account against SQLite3 with brute-force lockout protection."""
    normalized_email = email.strip().lower()
    _check_login_rate_limit(normalized_email)
    with db_transaction() as conn:
        row = conn.execute(
            "SELECT * FROM Users WHERE LOWER(email) = ?;", (normalized_email,)
        ).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            _record_failed_login(normalized_email)
            security_logger.warning("Failed login attempt email=%s", normalized_email)
            raise AppException(
                message="Invalid email or password.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="UNAUTHORIZED",
            )
        user = _public_user_dict(row)
    _clear_failed_logins(normalized_email)
    token = create_access_token(user)
    security_logger.info("User logged in id=%s email=%s role=%s", user["id"], user["email"], user["role"])
    return {"user": user, "access_token": token, "token_type": "bearer"}


GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
GOOGLE_VALID_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


def verify_google_id_token(credential: str) -> dict[str, Any]:
    """Verifies a Google Identity Services ID token via Google's tokeninfo endpoint."""
    settings = get_settings()
    client_id = settings.google_client_id.strip()
    if not client_id:
        raise AppException(
            message=(
                "Google Sign-In is not configured on the backend. "
                "Set GOOGLE_CLIENT_ID in backend/.env."
            ),
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="GOOGLE_AUTH_NOT_CONFIGURED",
        )

    try:
        resp = httpx.get(
            GOOGLE_TOKENINFO_URL,
            params={"id_token": credential},
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        security_logger.warning("Google tokeninfo network error: %s", exc)
        raise AppException(
            message="Unable to verify Google credentials at this time.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GOOGLE_VERIFICATION_UNAVAILABLE",
        ) from exc

    if resp.status_code != 200:
        raise AppException(
            message="Invalid or expired Google credential.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_GOOGLE_TOKEN",
        )

    try:
        claims = resp.json()
    except ValueError as exc:
        raise AppException(
            message="Malformed response from Google token verification.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="GOOGLE_VERIFICATION_UNAVAILABLE",
        ) from exc

    if claims.get("aud") != client_id:
        security_logger.warning("Google token audience mismatch aud=%s", claims.get("aud"))
        raise AppException(
            message="Google token was not issued for this application.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_GOOGLE_TOKEN",
        )

    if claims.get("iss") not in GOOGLE_VALID_ISSUERS:
        raise AppException(
            message="Untrusted Google token issuer.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_GOOGLE_TOKEN",
        )

    email_verified = str(claims.get("email_verified", "")).lower() == "true"
    email = str(claims.get("email", "")).strip().lower()
    if not email_verified or "@" not in email:
        raise AppException(
            message="Google account email must be verified.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_GOOGLE_TOKEN",
        )

    try:
        exp = int(claims.get("exp", 0))
    except (TypeError, ValueError):
        exp = 0
    if exp <= int(time.time()):
        raise AppException(
            message="Google credential has expired.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="INVALID_GOOGLE_TOKEN",
        )

    display_name = str(claims.get("name") or email.split("@", 1)[0]).strip()
    if len(display_name) < 2:
        display_name = "Google User"

    return {"email": email, "name": display_name}


def authenticate_with_google_credential(
    *,
    credential: str,
    role: str = "manager",
) -> dict[str, Any]:
    """Verifies Google ID token, creates or loads user in SQLite3, and issues a session token."""
    profile = verify_google_id_token(credential)
    normalized_email = profile["email"]
    display_name = profile["name"]
    created_new = False

    with db_transaction() as conn:
        row = conn.execute(
            "SELECT * FROM Users WHERE LOWER(email) = ?;", (normalized_email,)
        ).fetchone()
        if not row:
            cursor = conn.execute(
                """
                INSERT INTO Users (name, email, password_hash, auth_provider, role)
                VALUES (?, ?, NULL, 'google', ?);
                """,
                (display_name, normalized_email, role),
            )
            row = conn.execute("SELECT * FROM Users WHERE id = ?;", (cursor.lastrowid,)).fetchone()
            created_new = True
        user = _public_user_dict(row)

    token = create_access_token(user)
    security_logger.info(
        "Google user %s id=%s email=%s role=%s",
        "registered" if created_new else "logged in",
        user["id"],
        user["email"],
        user["role"],
    )
    return {
        "user": user,
        "access_token": token,
        "token_type": "bearer",
        "is_new_user": created_new,
        "message": (
            "Account created with Google."
            if created_new
            else "Signed in with Google."
        ),
    }


def extract_token_from_request(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token and cookie_token.strip():
        return cookie_token.strip()
    return None


def get_optional_authenticated_user(request: Request) -> dict[str, Any] | None:
    """Parses user session when provided; raises 401 if a malformed/invalid token was supplied."""
    token = extract_token_from_request(request)
    if not token:
        return None
    claims = verify_access_token(token)
    with db_transaction() as conn:
        row = conn.execute(
            "SELECT * FROM Users WHERE id = ?;", (int(claims["sub"]),)
        ).fetchone()
        if not row:
            raise AppException(
                message="Authenticated user no longer exists.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="UNAUTHORIZED",
            )
        return _public_user_dict(row)


def require_authenticated_user(request: Request) -> dict[str, Any]:
    """Requires a valid signed session token regardless of global require_auth setting."""
    user = get_optional_authenticated_user(request)
    if user is None:
        raise AppException(
            message="Authentication required. Provide a valid Bearer token or session cookie.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHORIZED",
        )
    return user


def require_owner_approval_role(request: Request) -> dict[str, Any] | None:
    """
    Prevents unauthorized non-owner/staff users from approving discounts or campaigns.
    If global require_auth=True, anonymous callers get 401 Unauthorized.
    If a token is supplied (even when require_auth=False), 'staff' role gets 403 Forbidden.
    """
    settings = get_settings()
    try:
        user = (
            require_authenticated_user(request)
            if settings.require_auth
            else get_optional_authenticated_user(request)
        )
    except AppException as exc:
        security_logger.warning(
            "Unauthorized approval attempt path=%s code=%s",
            request.url.path,
            exc.code,
        )
        raise
    if user is not None and user["role"] not in OWNER_ROLES:
        security_logger.warning(
            "Forbidden approval attempt path=%s user_id=%s role=%s",
            request.url.path,
            user["id"],
            user["role"],
        )
        raise AppException(
            message="Shop-owner or manager approval permission required.",
            status_code=status.HTTP_403_FORBIDDEN,
            code="INSUFFICIENT_PERMISSIONS",
        )
    return user


def require_strict_owner_user(request: Request) -> dict[str, Any]:
    """
    Strictly requires an authenticated 'owner' or 'manager' user regardless of REQUIRE_AUTH.
    Used for sensitive operations like SQLite database backup & download.
    """
    user = require_authenticated_user(request)
    if user["role"] not in OWNER_ROLES:
        security_logger.warning(
            "Forbidden database backup/download attempt path=%s user_id=%s role=%s",
            request.url.path,
            user["id"],
            user["role"],
        )
        raise AppException(
            message="Shop-owner or manager permission required for database backup operations.",
            status_code=status.HTTP_403_FORBIDDEN,
            code="INSUFFICIENT_PERMISSIONS",
        )
    return user
