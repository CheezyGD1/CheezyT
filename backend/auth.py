import os
import re
import secrets
from collections import defaultdict, deque
from time import monotonic
from urllib.parse import urlparse
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.db import get_db, User

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
hasher = PasswordHasher()
attempts = defaultdict(deque)
oauth = OAuth()
oauth.register(
    name="google",
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    client_kwargs={"scope": "openid email profile"},
)

class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=24, pattern=r"^[A-Za-z0-9_]+$")
    password: str = Field(min_length=10, max_length=128)

def csrf_check(request: Request):
    token = request.headers.get("x-csrf-token", "")
    expected = request.session.get("csrf")
    if not expected or not secrets.compare_digest(token, expected):
        raise HTTPException(403, "Session security check failed. Refresh and try again.")
    origin = request.headers.get("origin")
    if origin:
        parsed = urlparse(origin)
        host = request.headers.get("host", "")
        if parsed.netloc.lower() != host.lower():
            raise HTTPException(403, "Cross-site request blocked.")

def rate_limit(request: Request, key: str, limit: int = 8, window: int = 300):
    now = monotonic()
    bucket = attempts[key]
    while bucket and now - bucket[0] > window:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    bucket.append(now)

@router.get("/csrf")
async def csrf(request: Request):
    if not request.session.get("csrf"):
        request.session["csrf"] = secrets.token_urlsafe(32)
    return {"csrf_token": request.session["csrf"]}

@router.get("/google")
async def google_login(request: Request):
    client_id = os.getenv("GOOGLE_CLIENT_ID")
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise HTTPException(503, "Google sign-in is not configured yet.")
    redirect_uri = os.getenv("GOOGLE_REDIRECT_URI") or str(request.url_for("google_callback"))
    if request.url.scheme != "https" and os.getenv("RENDER"):
        raise HTTPException(500, "Google sign-in requires the HTTPS callback URL.")
    return await oauth.google.authorize_redirect(request, redirect_uri, prompt="select_account")

@router.get("/google/callback", name="google_callback")
async def google_callback(request: Request, db: Session = Depends(get_db)):
    try:
        token = await oauth.google.authorize_access_token(request)
        profile = token.get("userinfo")
        if not profile:
            raise HTTPException(401, "Google did not return a verified profile.")
        subject = profile.get("sub")
        email = (profile.get("email") or "").strip().lower()
        if not subject or not email or profile.get("email_verified") is not True:
            raise HTTPException(401, "Use a Google account with a verified email address.")
        user = db.scalar(select(User).where(User.google_sub == subject))
        if not user:
            # Never silently merge a Google identity into an existing password account.
            existing_email = db.scalar(select(User).where(User.email == email))
            if existing_email:
                raise HTTPException(409, "An account already uses this email. Sign in with its username first.")
            base = re.sub(r"[^a-z0-9_]", "_", email.split("@", 1)[0].lower()).strip("_")[:18] or "google_user"
            username = base
            while db.scalar(select(User.id).where(User.username == username)):
                username = f"{base[:18]}_{secrets.token_hex(2)}"
            user = User(username=username, email=email, google_sub=subject,
                        password_hash=hasher.hash(secrets.token_urlsafe(48)))
            db.add(user)
            db.commit()
            db.refresh(user)
        request.session.clear()
        request.session["user_id"] = user.id
        request.session["csrf"] = secrets.token_urlsafe(32)
        return RedirectResponse("/", status_code=303)
    except OAuthError:
        request.session.clear()
        return RedirectResponse("/?auth_error=google", status_code=303)

@router.post("/register")
async def register(body: Credentials, request: Request, db: Session = Depends(get_db)):
    csrf_check(request)
    username = body.username.lower()
    rate_limit(request, "register:" + (request.client.host if request.client else "unknown"), 5)
    if db.scalar(select(User).where(User.username == username)):
        raise HTTPException(409, "That username is already taken.")
    user = User(username=username, password_hash=hasher.hash(body.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["csrf"] = secrets.token_urlsafe(32)
    return {"user": {"id": user.id, "username": user.username}, "csrf_token": request.session["csrf"]}

@router.post("/login")
async def login(body: Credentials, request: Request, db: Session = Depends(get_db)):
    csrf_check(request)
    username = body.username.lower()
    rate_limit(request, "login:" + (request.client.host if request.client else "unknown"))
    user = db.scalar(select(User).where(User.username == username))
    valid = False
    if user:
        try:
            valid = hasher.verify(user.password_hash, body.password)
        except (VerifyMismatchError, InvalidHashError):
            valid = False
    if not valid:
        raise HTTPException(401, "Incorrect username or password.")
    if hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hasher.hash(body.password)
        db.commit()
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["csrf"] = secrets.token_urlsafe(32)
    return {"user": {"id": user.id, "username": user.username}, "csrf_token": request.session["csrf"]}

@router.post("/logout")
async def logout(request: Request):
    csrf_check(request)
    request.session.clear()
    return {"ok": True}

@router.get("/me")
async def me(request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if not user_id:
        return {"user": None}
    user = db.get(User, user_id)
    if not user:
        request.session.clear()
        return {"user": None}
    return {"user": {"id": user.id, "username": user.username}}
