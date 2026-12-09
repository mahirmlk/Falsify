"""Auth context, tenant derivation, errors, idempotency, audit helpers."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from fastapi import Request
from falsify_core import db as dbmod
from falsify_core.contracts import ROLE_RANK, Role, digest_of
from falsify_core.security import hash_token, verify_password, verify_token
from sqlalchemy.orm import Session

from .config import Settings


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass
class Ctx:
    db: Session
    settings: Settings
    user: dbmod.User | None = None
    tenant: dbmod.Tenant | None = None
    role: str = ""
    membership: dbmod.Membership | None = None
    auth_kind: str = "api_key"  # api_key | session_cookie | session_token
    scopes: list = field(default_factory=list)  # API-key scopes (ignored for sessions)
    request_id: str = ""

    @property
    def tenant_id(self) -> str:
        return self.tenant.id if self.tenant else ""

    @property
    def user_id(self) -> str:
        return self.user.id if self.user else ""

    def require_role(self, minimum: str) -> None:
        if ROLE_RANK.get(Role(self.role), 0) < ROLE_RANK[Role(minimum)]:
            raise ApiError(403, "forbidden", f"role {minimum} required")
        # API keys carry scopes: editor-or-higher operations are mutations
        # and require the "write" scope (or legacy "*"). Read-only keys
        # keep working for viewer-level endpoints.
        if self.auth_kind == "api_key" and ROLE_RANK[Role(minimum)] >= ROLE_RANK[Role("editor")]:
            scopes = self.scopes or ["*"]
            if "*" not in scopes and "write" not in scopes:
                raise ApiError(403, "scope_required", "API key lacks the write scope for this operation")


def _membership(db: Session, user_id: str, tenant_id: str) -> dbmod.Membership | None:
    return (
        db.query(dbmod.Membership)
        .filter_by(user_id=user_id, tenant_id=tenant_id)
        .one_or_none()
    )


def resolve_ctx(request: Request, db: Session, settings: Settings) -> Ctx:
    ctx = Ctx(db=db, settings=settings, request_id=getattr(request.state, "request_id", ""))
    auth = request.headers.get("Authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""

    if token:
        # API key?
        if token.startswith("fsk_"):
            key = (
                db.query(dbmod.ApiKey)
                .filter_by(prefix=token[:12], revoked_at=None)
                .all()
            )
            matched = next((k for k in key if verify_token(token, k.key_hash)), None)
            if matched is None:
                raise ApiError(401, "unauthenticated", "invalid API key")
            ctx.user = db.query(dbmod.User).filter_by(id=matched.user_id).one_or_none()
            ctx.tenant = db.query(dbmod.Tenant).filter_by(id=matched.tenant_id).one_or_none()
            if ctx.user is None or ctx.tenant is None:
                raise ApiError(401, "unauthenticated", "invalid API key")
            m = _membership(db, ctx.user.id, ctx.tenant.id)
            if m is None:
                raise ApiError(401, "unauthenticated", "API key owner is not a tenant member")
            ctx.membership, ctx.role, ctx.auth_kind = m, m.role, "api_key"
            ctx.scopes = list(matched.scopes or ["*"])
            return ctx
        # Session token (SDK / tests).
        sess = db.query(dbmod.Session).filter_by(token_hash=hash_token(token)).one_or_none()
        if sess is not None and _session_valid(sess):
            return _from_session(ctx, sess, "session_token", request)
        raise ApiError(401, "unauthenticated", "invalid bearer token")

    cookie_token = request.cookies.get("falsify_session", "")
    if cookie_token:
        sess = db.query(dbmod.Session).filter_by(token_hash=hash_token(cookie_token)).one_or_none()
        if sess is None or not _session_valid(sess):
            raise ApiError(401, "unauthenticated", "invalid session")
        # CSRF for cookie-authenticated mutations: the header token must
        # hash to the value the server stored on the session row at login.
        # (Comparing the client-supplied cookie against the header alone
        # would accept any self-consistent pair an attacker invents.)
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            import hmac as _hmac

            provided = request.headers.get("X-CSRF-Token", "")
            if not sess.csrf_hash or not provided or not _hmac.compare_digest(hash_token(provided), sess.csrf_hash):
                raise ApiError(403, "csrf_failed", "missing or invalid CSRF token header")
        return _from_session(ctx, sess, "session_cookie", request)

    raise ApiError(401, "unauthenticated", "authentication required")


def _session_valid(sess: dbmod.Session) -> bool:
    from falsify_core.db import utcnow

    exp = sess.expires_at
    if exp is not None and exp.tzinfo is None:
        from datetime import timezone

        exp = exp.replace(tzinfo=timezone.utc)
    return exp is None or exp > utcnow()


def _from_session(ctx: Ctx, sess: dbmod.Session, kind: str, request: Request) -> Ctx:
    ctx.user = ctx.db.query(dbmod.User).filter_by(id=sess.user_id).one_or_none()
    tenant_id = request.headers.get("X-Tenant-Id") or sess.tenant_id
    ctx.tenant = ctx.db.query(dbmod.Tenant).filter_by(id=tenant_id).one_or_none()
    if ctx.user is None or ctx.tenant is None:
        raise ApiError(401, "unauthenticated", "invalid session")
    m = _membership(ctx.db, ctx.user.id, ctx.tenant.id)
    if m is None:
        raise ApiError(401, "unauthenticated", "user is not a member of this tenant")
    ctx.membership, ctx.role, ctx.auth_kind = m, m.role, kind
    return ctx


def audit(ctx: Ctx, operation: str, target: str = "", decision: str = "allow") -> None:
    ctx.db.add(dbmod.AuditEvent(tenant_id=ctx.tenant_id, actor_id=ctx.user_id, operation=operation,
                                target=target, decision=decision, request_id=ctx.request_id))


def idempotency_lookup(ctx: Ctx, request: Request, route: str) -> tuple[int, dict] | None:
    key = request.headers.get("Idempotency-Key", "")
    if not key:
        return None
    body_hash = _body_hash(request)
    rec = (
        ctx.db.query(dbmod.IdempotencyRecord)
        .filter_by(tenant_id=ctx.tenant_id, route=route, idem_key=key)
        .one_or_none()
    )
    if rec is None:
        return None
    if rec.body_hash != body_hash:
        raise ApiError(409, "idempotency_conflict", "Idempotency-Key was already used with a different payload")
    return rec.status_code, rec.response_json


def idempotency_store(ctx: Ctx, request: Request, route: str, status: int, payload: dict) -> None:
    key = request.headers.get("Idempotency-Key", "")
    if not key:
        return
    ctx.db.add(dbmod.IdempotencyRecord(tenant_id=ctx.tenant_id, route=route, idem_key=key,
                                       body_hash=_body_hash(request), status_code=status, response_json=payload))


def _body_hash(request: Request) -> str:
    body = getattr(request.state, "raw_body", b"") or b""
    return "sha256:" + hashlib.sha256(body).hexdigest()


def paginate(q, limit: int, offset: int):
    limit = max(1, min(100, limit or 50))
    offset = max(0, offset or 0)
    total = q.count()
    return q.limit(limit).offset(offset).all(), total


def body_hash_of(payload: dict) -> str:
    return digest_of(payload)


class AuthRateLimiter:
    """Sliding-window limiter for auth endpoints, keyed by caller + identity.

    In-process by design for the single-node pilot; the window and limit are
    configurable via Settings so an edge limiter can take over in front.
    """

    def __init__(self, max_attempts: int, window_seconds: int):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._hits: dict[str, list[float]] = {}
        import threading
        import time

        self._lock = threading.Lock()
        self._time = time.monotonic

    def check(self, key: str) -> None:
        now = self._time()
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if now - t < self.window_seconds]
            if len(hits) >= self.max_attempts:
                raise ApiError(429, "rate_limited", "too many authentication attempts; try again later")
            hits.append(now)
            self._hits[key] = hits
