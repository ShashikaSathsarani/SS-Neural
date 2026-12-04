"""Auth routes: sign up, log in, log out, current user.

These are the only /api routes that don't require a signed-in user
(except /me, which reports who is signed in).
"""
from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel

from ..config import settings
from ..services import auth, user_store
from ..services.user_store import User

router = APIRouter(prefix="/api/auth", tags=["auth"])


class SignupBody(BaseModel):
    email: str
    password: str
    display_name: str
    invite_code: str


class LoginBody(BaseModel):
    email: str
    password: str


class PasswordBody(BaseModel):
    current_password: str
    new_password: str


@router.get("/config")
async def auth_config():
    """Lets the login screen know whether to show the sign-up form."""
    return {"signupEnabled": bool(settings.signup_code)}


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(body: SignupBody, request: Request, response: Response):
    if not settings.signup_code:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Sign-up is disabled. Ask the app owner to create your account.",
        )
    # Throttle invite-code guessing per client address
    key = f"signup:{request.client.host if request.client else 'unknown'}"
    left = auth._locked_seconds_left(key)
    if left:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again later.")
    if not hmac.compare_digest(body.invite_code.strip(), settings.signup_code):
        auth._record_failure(key)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid invite code.")

    email = auth.validate_email(body.email)
    name = auth.validate_display_name(body.display_name)
    auth.validate_new_password(body.password)
    user = user_store.create_user(email, name, auth.hash_password(body.password))
    if user is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    auth.set_session_cookie(response, user)   # signed in straight away
    return {"user": user.to_public()}


@router.post("/login")
def login(body: LoginBody, response: Response):
    user = auth.authenticate(body.email, body.password)
    auth.set_session_cookie(response, user)
    return {"user": user.to_public()}


@router.post("/logout")
async def logout(response: Response):
    auth.clear_session_cookie(response)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(auth.require_user)):
    return {"user": user.to_public()}


@router.post("/password")
def change_password(
    body: PasswordBody, response: Response, user: User = Depends(auth.require_user)
):
    """Change the signed-in user's own password.

    Needs the current password (same lockout as login). Every other session
    of this account is signed out (session_version is bumped); this browser
    gets a fresh session cookie so it stays signed in.
    """
    auth.verify_current_password(user, body.current_password)
    auth.validate_new_password(body.new_password)
    if body.new_password == body.current_password:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "The new password must be different from the current one."
        )
    user_store.set_password_hash(user.email, auth.hash_password(body.new_password))
    fresh = user_store.get_by_id(user.id)
    auth.set_session_cookie(response, fresh)
    return {"ok": True, "user": fresh.to_public()}
