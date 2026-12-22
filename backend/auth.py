import os
import re
import secrets
from collections import defaultdict, deque
from time import monotonic
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.db import get_db, User

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
hasher = PasswordHasher()
attempts = defaultdict(deque)

class GoogleCredential(BaseModel):
    credential: str = Field(min_length=100, max_length=10000)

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
        from urllib.parse import urlparse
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


@router.get("/google/config")
async def google_config():
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    return {"enabled": bool(client_id), "client_id": client_id or None}

@router.post("/google")
async def google_login(body: GoogleCredential, request: Request, db: Session = Depends(get_db)):
    csrf_check(request)
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    if not client_id:
        raise HTTPException(503, "Google sign-in is not configured yet.")
    rate_limit(request, "google:" + (request.client.host if request.client else "unknown"), 10)
    try:
        claims = await run_in_threadpool(
            id_token.verify_oauth2_token, body.credential, GoogleRequest(), client_id
        )
    except Exception:
        raise HTTPException(401, "Google could not verify this sign-in. Please try again.")
    subject = claims.get("sub")
    email = (claims.get("email") or "").strip().lower()
    if not subject or not email or claims.get("email_verified") is not True:
        raise HTTPException(401, "Google did not provide a verified email for this account.")

    user = db.scalar(select(User).where(User.google_sub == subject))
    if user is None:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None and user.google_sub not in (None, subject):
            raise HTTPException(409, "This email is already linked to another Google account.")
        if user is not None:
            user.google_sub = subject
        else:
            local = re.sub(r"[^a-z0-9_]", "_", email.split("@", 1)[0].lower()).strip("_")
            base = (local or "googleuser")[:17]
            username = base
            while db.scalar(select(User.id).where(User.username == username)):
                username = f"{base[:17]}_{secrets.token_hex(2)}"
            user = User(
                username=username,
                email=email,
                google_sub=subject,
                password_hash=hasher.hash(secrets.token_urlsafe(48)),
            )
            db.add(user)
    elif user.email != email:
        user.email = email

    try:
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        raise HTTPException(409, "Could not create this CheezyT account. Please try again.")
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["csrf"] = secrets.token_urlsafe(32)
    return {
        "user": {"id": user.id, "username": user.username},
        "csrf_token": request.session["csrf"],
    }
