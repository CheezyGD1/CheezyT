import hashlib
import os
import secrets
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from backend.db import get_db, User, AccountToken
from backend.auth import csrf_check, hasher, rate_limit
from backend.emailer import send_account_email

router = APIRouter(prefix="/api/auth", tags=["Account recovery"])


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _base_url() -> str:
    return os.getenv("APP_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def _issue_token(db: Session, user: User, purpose: str) -> str:
    db.execute(delete(AccountToken).where(AccountToken.user_id == user.id, AccountToken.purpose == purpose))
    raw = secrets.token_urlsafe(36)
    db.add(AccountToken(
        user_id=user.id,
        token_hash=_token_hash(raw),
        purpose=purpose,
        expires_at=datetime.now(timezone.utc) + (timedelta(hours=24) if purpose == "verify" else timedelta(minutes=30)),
    ))
    db.commit()
    return raw


class ForgotPasswordBody(BaseModel):
    email: EmailStr


class ResetPasswordBody(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=10, max_length=128)


@router.post("/forgot-password")
async def forgot_password(body: ForgotPasswordBody, request: Request, db: Session = Depends(get_db)):
    csrf_check(request)
    rate_limit(request, "forgot:" + (request.client.host if request.client else "unknown"), 5, 900)
    email = str(body.email).strip().lower()
    user = db.scalar(select(User).where(User.email == email, User.email_verified.is_(True)))
    if user:
        token = _issue_token(db, user, "reset")
        link = _base_url() + "/?reset_token=" + token
        try:
            send_account_email(
                email,
                "Reset your CheezyT password",
                "A password reset was requested for your CheezyT account. "
                "Use this one-time link within 30 minutes:\n\n" + link +
                "\n\nIf you did not request this, you can ignore this email.",
            )
        except Exception:
            db.execute(delete(AccountToken).where(AccountToken.user_id == user.id, AccountToken.purpose == "reset"))
            db.commit()
            # Keep the public response identical to avoid exposing account existence.
    return {"message": "If that address belongs to a verified CheezyT account, a recovery email will arrive shortly."}


@router.post("/reset-password")
async def reset_password(body: ResetPasswordBody, request: Request, db: Session = Depends(get_db)):
    csrf_check(request)
    rate_limit(request, "reset:" + (request.client.host if request.client else "unknown"), 8, 900)
    row = db.scalar(select(AccountToken).where(
        AccountToken.token_hash == _token_hash(body.token),
        AccountToken.purpose == "reset",
    ))
    now = datetime.now(timezone.utc)
    if not row or row.expires_at.replace(tzinfo=timezone.utc) <= now:
        raise HTTPException(400, "This recovery link is invalid or expired. Request a new one.")
    user = db.get(User, row.user_id)
    if not user or not user.email_verified:
        raise HTTPException(400, "This recovery link is invalid or expired. Request a new one.")
    user.password_hash = hasher.hash(body.password)
    user.session_version += 1
    db.execute(delete(AccountToken).where(AccountToken.user_id == user.id))
    db.commit()
    request.session.clear()
    return {"message": "Password updated. Sign in using your new password."}


@router.get("/verify-email")
async def verify_email(token: str, request: Request, db: Session = Depends(get_db)):
    if len(token) < 20 or len(token) > 200:
        raise HTTPException(400, "This verification link is invalid or expired.")
    row = db.scalar(select(AccountToken).where(
        AccountToken.token_hash == _token_hash(token),
        AccountToken.purpose == "verify",
    ))
    now = datetime.now(timezone.utc)
    if not row or row.expires_at.replace(tzinfo=timezone.utc) <= now:
        raise HTTPException(400, "This verification link is invalid or expired.")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(400, "This verification link is invalid or expired.")
    user.email_verified = True
    db.delete(row)
    db.commit()
    return {"verified": True, "message": "Email verified. You can now use password recovery."}


class EmailUpdateBody(BaseModel):
    email: str = Field(min_length=5, max_length=320)


def _signed_in_user(request: Request, db: Session) -> User:
    user_id = request.session.get("user_id")
    user = db.get(User, user_id) if user_id else None
    if not user or request.session.get("sv", 0) != user.session_version:
        raise HTTPException(401, "Sign in to update your email.")
    return user


@router.post("/email")
async def update_account_email(body: EmailUpdateBody, request: Request, db: Session = Depends(get_db)):
    csrf_check(request)
    user = _signed_in_user(request, db)
    email = body.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Enter a valid email address.")
    if user.google_sub and email != user.email:
        raise HTTPException(409, "This account uses Google sign-in. Change the email on your Google account first.")
    existing = db.scalar(select(User).where(User.email == email, User.id != user.id))
    if existing:
        raise HTTPException(409, "That email is already linked to another account.")
    previous_email = user.email
    previous_verified = user.email_verified
    user.email = email
    user.email_verified = False
    db.commit()
    token = _issue_token(db, user, "verify")
    base = _base_url()
    try:
        send_account_email(
            email,
            "Verify your CheezyT email",
            "Verify your CheezyT email within 24 hours:\n\n"
            + base + "/api/auth/verify-email?token=" + token,
        )
    except Exception as exc:
        user.email = previous_email
        user.email_verified = previous_verified
        db.execute(delete(AccountToken).where(AccountToken.user_id == user.id, AccountToken.purpose == "verify"))
        db.commit()
        raise HTTPException(503, "Email delivery is not configured. Ask the app owner to configure SMTP, then try again.") from exc
    return {"message": "Verification email sent. Open the link in that email to verify this address."}


@router.post("/resend-verification")
async def resend_verification(request: Request, db: Session = Depends(get_db)):
    csrf_check(request)
    user = _signed_in_user(request, db)
    rate_limit(request, "verify:" + str(user.id), 3, 900)
    if not user.email:
        raise HTTPException(409, "Add an email address to your account first.")
    if user.email_verified:
        return {"message": "This email address is already verified."}
    token = _issue_token(db, user, "verify")
    try:
        send_account_email(
            user.email,
            "Verify your CheezyT email",
            "Verify your CheezyT email within 24 hours:\n\n"
            + _base_url() + "/api/auth/verify-email?token=" + token,
        )
    except Exception as exc:
        db.execute(delete(AccountToken).where(AccountToken.user_id == user.id, AccountToken.purpose == "verify"))
        db.commit()
        raise HTTPException(503, "Email delivery is not configured. Ask the app owner to configure SMTP.") from exc
    return {"message": "A new verification email has been sent."}
