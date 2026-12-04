"""Authentication: password hashing, login tokens and route protection.

How a login works
-----------------
1. POST /api/auth/login with email + password.
2. The password is checked against the stored Argon2id hash.
3. On success the backend issues a JWT (signed with JWT_SECRET, HS256) and
   puts it in an **httpOnly cookie** named ``ssn_session``:
     * httpOnly       - page JavaScript can't read it (protects against XSS
                        stealing the login);
     * SameSite=Strict - the browser won't send it from other websites
                        (protects against CSRF);
     * Secure         - only over HTTPS, when COOKIE_SECURE=true.
   The browser then sends the cookie automatically with every /api request
   and with the /ws WebSocket connection.
4. ``require_user`` (a FastAPI dependency on every protected router) reads
   the cookie, verifies the signature and expiry, loads the user and checks
   the account is active and the token's session_version is current.

Login hardening
---------------
* Unknown emails still run a full hash check, so response time doesn't
  reveal which emails are registered, and the error message is the same.
* 5 failed attempts for one email within 15 minutes lock that email for
  15 minutes (in memory; resets when the backend restarts).

Accounts are for access only: every signed-in user sees the same data.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException, Request, Response, WebSocket, status

from ..config import settings
from . import user_store
from .user_store import User

COOKIE_NAME = "ssn_session"
JWT_ALGORITHM = "HS256"

MIN_PASSWORD_LEN = 10
MAX_PASSWORD_LEN = 256          # don't hash megabyte-sized "passwords"
MAX_NAME_LEN = 50
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

MAX_FAILURES = 5
FAILURE_WINDOW_S = 15 * 60
LOCKOUT_S = 15 * 60

_hasher = PasswordHasher()      # Argon2id with the library's recommended parameters
# Pre-computed hash used when the email doesn't exist (equalises timing).
_DUMMY_HASH = _hasher.hash("not-a-real-password-just-for-timing")


class AuthConfigError(RuntimeError):
    pass


def check_config() -> None:
    """Fail fast at startup if auth can't work safely."""
    secret = settings.jwt_secret
    if not secret:
        raise AuthConfigError(
            "JWT_SECRET is not set. Add a long random value to backend/.env, e.g. run:\n"
            '  python -c "import secrets; print(secrets.token_urlsafe(48))"\n'
            "and put JWT_SECRET=<that value> in backend/.env "
            "(start_app.bat does this automatically)."
        )
    if len(secret) < 32:
        raise AuthConfigError("JWT_SECRET is too short; use at least 32 random characters.")


# ── passwords ────────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    return _hasher.hash(password)


def validate_new_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LEN:
        raise HTTPException(400, f"Password must be at least {MIN_PASSWORD_LEN} characters.")
    if len(password) > MAX_PASSWORD_LEN:
        raise HTTPException(400, "Password is too long.")


def validate_email(email: str) -> str:
    email = user_store.normalise_email(email)
    if not _EMAIL_RE.match(email) or len(email) > 254:
        raise HTTPException(400, "Enter a valid email address.")
    return email


def validate_display_name(name: str) -> str:
    name = name.strip()
    if not name or len(name) > MAX_NAME_LEN:
        raise HTTPException(400, f"Name must be 1-{MAX_NAME_LEN} characters.")
    return name


# ── failed-login lockout (in memory) ─────────────────────────────────────────

@dataclass
class _Failures:
    count: int
    first_at: float
    locked_until: float = 0.0


_failures: dict[str, _Failures] = {}
_failures_lock = threading.Lock()


def _locked_seconds_left(email: str) -> int:
    with _failures_lock:
        f = _failures.get(email)
        if f and f.locked_until > time.time():
            return int(f.locked_until - time.time()) + 1
        return 0


def _record_failure(email: str) -> None:
    now = time.time()
    with _failures_lock:
        f = _failures.get(email)
        if f is None or now - f.first_at > FAILURE_WINDOW_S:
            f = _Failures(count=0, first_at=now)
            _failures[email] = f
        f.count += 1
        if f.count >= MAX_FAILURES:
            f.locked_until = now + LOCKOUT_S


def _clear_failures(email: str) -> None:
    with _failures_lock:
        _failures.pop(email, None)


def authenticate(email: str, password: str) -> User:
    """Check credentials. Raises 401 (bad credentials) or 429 (locked)."""
    email = user_store.normalise_email(email)
    left = _locked_seconds_left(email)
    if left:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Too many failed attempts. Try again in {max(1, left // 60)} minute(s).",
        )
    found = user_store.get_by_email(email)
    stored_hash = found[1] if found else _DUMMY_HASH
    try:
        _hasher.verify(stored_hash, password[:MAX_PASSWORD_LEN])
        ok = found is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        ok = False
    if not ok or not found[0].is_active:
        _record_failure(email)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password.")
    user, stored_hash = found
    _clear_failures(email)
    if _hasher.check_needs_rehash(stored_hash):  # parameters upgraded since sign-up
        user_store.update_password_hash(user.id, hash_password(password))
    user_store.touch_login(user.id)
    return user


def verify_current_password(user: User, password: str) -> None:
    """Re-check a signed-in user's password (before changing it).

    Shares the login lockout. Raises 400 (not 401) on a wrong password so the
    frontend does not treat it as an expired session and sign the user out.
    """
    left = _locked_seconds_left(user.email)
    if left:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Too many failed attempts. Try again in {max(1, left // 60)} minute(s).",
        )
    found = user_store.get_by_email(user.email)
    try:
        _hasher.verify(found[1] if found else _DUMMY_HASH, password[:MAX_PASSWORD_LEN])
        ok = found is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        ok = False
    if not ok:
        _record_failure(user.email)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect.")
    _clear_failures(user.email)


# ── tokens and cookies ───────────────────────────────────────────────────────

def create_token(user: User) -> str:
    now = int(time.time())
    payload = {
        "sub": str(user.id),
        "sv": user.session_version,
        "iat": now,
        "exp": now + settings.session_hours * 3600,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)


def set_session_cookie(response: Response, user: User) -> None:
    response.set_cookie(
        COOKIE_NAME,
        create_token(user),
        max_age=settings.session_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME, path="/", httponly=True, secure=settings.cookie_secure, samesite="strict"
    )


def user_from_token(token: str | None) -> User | None:
    """Verify a token and return the active user it belongs to, else None."""
    if not token:
        return None
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[JWT_ALGORITHM],      # never accept "none" or other algorithms
            options={"require": ["sub", "exp", "iat"]},
        )
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        return None
    user = user_store.get_by_id(user_id)
    if user is None or not user.is_active or payload.get("sv") != user.session_version:
        return None
    return user


# ── FastAPI dependencies ─────────────────────────────────────────────────────

def require_user(request: Request) -> User:
    """Dependency for protected HTTP routes: 401 unless signed in."""
    user = user_from_token(request.cookies.get(COOKIE_NAME))
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Not signed in or session expired.",
        )
    request.state.user = user
    return user


def websocket_user(websocket: WebSocket) -> User | None:
    """For the /ws endpoint (dependencies there can't return HTTP 401)."""
    return user_from_token(websocket.cookies.get(COOKIE_NAME))
