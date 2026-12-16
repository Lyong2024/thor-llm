"""Passwords, session cookies, and API keys."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import datetime, timedelta, timezone

import db

COOKIE = "thor_session"
LEGACY_KEY_PREFIX = "sk-pico-"
KEY_PREFIX = "sk-thor-"
COOKIE_MAX_AGE = 14 * 24 * 60 * 60
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_DUMMY_HASH: str | None = None


class LastAdminError(Exception):
    pass


def _b64(raw: bytes) -> str:
    return urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return urlsafe_b64decode(text + pad)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=32,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    if not isinstance(password, str) or not isinstance(stored, str) or len(password) > 1024:
        return False
    try:
        kind, n, r, p, salt_s, digest_s = stored.split("$")
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(
            password.encode(),
            salt=_b64d(salt_s),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=32,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, _b64d(digest_s))


def dummy_verify(password: str) -> None:
    """Burn comparable scrypt work when a login username does not exist."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("thor-llm-timing-equalizer")
    verify_password(password, _DUMMY_HASH)


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def hash_token(token: str) -> str:
    """Return the stored hash for a session token."""
    return _sha256(token)


def new_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + timedelta(seconds=COOKIE_MAX_AGE)).isoformat()

    def op(conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (db.now(),))
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (_sha256(token), user_id, expires),
        )

    db.write(op)
    return token


def drop_session(token: str | None) -> None:
    if not token:
        return
    digest = _sha256(token)

    def op(conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (digest,))

    db.write(op)


def user_from_session(token: str | None) -> sqlite3.Row | None:
    if not token:
        return None
    row = db.one(
        """
        SELECT u.id, u.username, u.role, u.status, s.expires_at
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = ?
        """,
        (_sha256(token),),
    )
    if row is None or row["status"] != "active":
        return None
    try:
        expires = datetime.fromisoformat(str(row["expires_at"]))
    except ValueError:
        expires = datetime.fromtimestamp(0, timezone.utc)
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= datetime.now(timezone.utc):
        drop_session(token)
        return None
    return row


def set_session_cookie(response, token: str, *, secure: bool = False) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )


def clear_session_cookie(response, *, secure: bool = False) -> None:
    response.delete_cookie(COOKIE, path="/", samesite="lax", secure=secure)


def new_api_key() -> tuple[str, str, str]:
    """Return (long plaintext key, 12-char display prefix, sha256 hex).

    New keys use 64 random bytes (~94 characters total) so clients that expect
    long-lived bearer secrets get a high-entropy string. Plaintext is shown once.
    """
    raw = KEY_PREFIX + secrets.token_urlsafe(64)
    return raw, raw[:12], _sha256(raw)


def verify_api_key(token: str) -> bool:
    if not token or not (token.startswith(KEY_PREFIX) or token.startswith(LEGACY_KEY_PREFIX)):
        return False
    row = db.one(
        """
        SELECT k.key_hash FROM api_keys k
        JOIN users u ON u.id = k.user_id
        WHERE k.key_hash = ? AND k.revoked_at IS NULL AND u.status = 'active'
        """,
        (_sha256(token),),
    )
    return row is not None


def api_key_user(token: str) -> sqlite3.Row | None:
    """Resolve a live API key to its user and key ids."""
    if not token or not (token.startswith(KEY_PREFIX) or token.startswith(LEGACY_KEY_PREFIX)):
        return None
    return db.one(
        """
        SELECT u.id, u.username, k.id AS key_id FROM api_keys k
        JOIN users u ON u.id = k.user_id
        WHERE k.key_hash = ? AND k.revoked_at IS NULL AND u.status = 'active'
        """,
        (_sha256(token),),
    )


def change_password(
    user_id: int,
    old_password: str,
    new_password: str,
    keep_token_hash: str | None = None,
) -> bool:
    """Change a password after checking the old one. Drops other sessions."""
    row = db.one("SELECT password_hash FROM users WHERE id = ?", (user_id,))
    if row is None or not verify_password(old_password, row["password_hash"]):
        return False
    new_hash = hash_password(new_password)

    def op(conn: sqlite3.Connection) -> bool:
        if conn.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone() is None:
            return False
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (new_hash, user_id),
        )
        if keep_token_hash:
            conn.execute(
                "DELETE FROM sessions WHERE user_id = ? AND token_hash <> ?",
                (user_id, keep_token_hash),
            )
        else:
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        return True

    return bool(db.write(op))


def delete_user(user_id: int) -> bool:
    """Delete a user. Raise LastAdminError if that would remove the last admin.

    Returns False when the user does not exist.
    """

    def op(conn: sqlite3.Connection) -> bool:
        row = conn.execute(
            "SELECT id, role, status FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None:
            return False
        if row["role"] == "admin" and row["status"] == "active":
            count = conn.execute(
                "SELECT COUNT(*) AS n FROM users WHERE role = 'admin' AND status = 'active'"
            ).fetchone()["n"]
            if count <= 1:
                raise LastAdminError()
        conn.execute("DELETE FROM request_log WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        return True

    return db.write(op)
