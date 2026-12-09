"""Falsify control plane: auth, registries, experiments, trials, exports."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from datetime import timedelta

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from falsify_core import db as dbmod
from falsify_core.contracts import Verdict, digest_of
from falsify_core.engine import init_db, make_engine, make_session_factory
from falsify_core.scenario import ScenarioSpec
from falsify_core.security import hash_password, hash_token, make_api_key, new_token, verify_password
from falsify_envs.gateway import Gateway
from falsify_envs.validation import validate_scenario
from falsify_evals.comparison import compare, evaluate_gate
from falsify_evals.metrics import summarize
from sqlalchemy.orm import Session

from .config import Settings
from .deps import ApiError, AuthRateLimiter, Ctx, audit, idempotency_lookup, idempotency_store, paginate, resolve_ctx
from .domain import (
    build_json_export,
    build_junit,
    iso,
    latest_attempt,
    seed_environments,
    seed_tenant,
    trial_evidence,
    trial_metric_dict,
    trial_metric_dicts,
)


def envelope(status: int, code: str, message: str, request_id: str, details: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "message": message,
                                                      "request_id": request_id, "details": details or {}})


def create_app(session_factory=None, settings: Settings | None = None, start_embedded: bool | None = None) -> FastAPI:
    settings = settings or Settings()
    engine_factory = session_factory
    if engine_factory is None:
        engine = make_engine()
        import os as _os_env

        if _os_env.environ.get("FALSIFY_AUTO_MIGRATE", "") in ("1", "true"):
            from falsify_core.migrate import run_migrations

            run_migrations(str(engine.url))
        else:
            init_db(engine)
        engine_factory = make_session_factory(engine)
    embedded = settings.embedded_worker if start_embedded is None else start_embedded

    from falsify_worker.runner import ArtifactStore, EmbeddedWorker, claim_job, derive_experiment_status

    artifacts = ArtifactStore(settings.artifact_dir)
    auth_limiter = AuthRateLimiter(settings.auth_max_attempts, settings.auth_window_seconds)
    # Precomputed dummy hash so login costs the same PBKDF2 work for unknown
    # emails as for known ones (no account-enumeration timing shortcut).
    _dummy_password_hash = hash_password("timing-equalization-dummy-not-a-real-password")
    worker_holder: dict = {}

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        db = engine_factory()
        try:
            seed_environments(db)
        finally:
            db.close()
        if embedded:
            worker = EmbeddedWorker(engine_factory, artifacts, concurrency=settings.worker_concurrency)
            worker.start()
            worker_holder["worker"] = worker
        yield
        worker = worker_holder.get("worker")
        if worker is not None:
            worker.stop()

    app = FastAPI(title="Falsify API", version="0.1.0", lifespan=lifespan)
    app.state.factory = engine_factory
    app.state.settings = settings
    app.state.artifacts = artifacts

    import os as _os

    from fastapi.middleware.cors import CORSMiddleware

    _origins = [o.strip() for o in _os.environ.get("FALSIFY_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                       allow_headers=["Authorization", "Content-Type", "X-CSRF-Token",
                                      "X-Tenant-Id", "Idempotency-Key", "X-Trial-Token"])

    _MAX_BODY_BYTES = 1_000_000

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        # Reject oversized bodies (scenario specs are small JSON documents).
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > _MAX_BODY_BYTES:
            return envelope(413, "payload_too_large", "request body exceeds the 1 MB limit",
                            request.state.request_id, {})
        try:
            request.state.raw_body = await request.body()
        except Exception:
            request.state.raw_body = b""
        if len(request.state.raw_body) > _MAX_BODY_BYTES:
            return envelope(413, "payload_too_large", "request body exceeds the 1 MB limit",
                            request.state.request_id, {})
        response = await call_next(request)
        response.headers["X-Request-Id"] = request.state.request_id
        if settings.secure_cookies:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError):
        return envelope(exc.status, exc.code, exc.message, getattr(request.state, "request_id", ""), exc.details)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        return envelope(422, "validation_error", "request validation failed",
                        getattr(request.state, "request_id", ""), {"errors": exc.errors()})

    def get_db():
        db = engine_factory()
        try:
            yield db
        finally:
            db.close()

    def get_ctx(request: Request, db: Session = Depends(get_db)) -> Ctx:
        return resolve_ctx(request, db, settings)

    # -- health ------------------------------------------------------------
    @app.get("/healthz")
    def healthz():
        return {"status": "ok", "service": "falsify-api"}

    @app.get("/v1/health")
    def health():
        return {"status": "ok", "service": "falsify-api", "version": "0.1.0"}

    # -- auth --------------------------------------------------------------
    def _make_session(db, user, tenant) -> tuple[str, str]:
        token = new_token()
        csrf = new_token()
        db.add(dbmod.Session(user_id=user.id, tenant_id=tenant.id, token_hash=hash_token(token),
                             csrf_hash=hash_token(csrf),
                             expires_at=dbmod.utcnow() + timedelta(days=settings.session_ttl_days)))
        return token, csrf

    def _session_response(user, tenant, role, token, csrf):
        body = {"user": {"id": user.id, "email": user.email, "name": user.name},
                "tenant": {"id": tenant.id, "name": tenant.name}, "role": role,
                "access_token": token, "csrf_token": csrf, "token_type": "bearer"}
        resp = JSONResponse(body)
        resp.set_cookie("falsify_session", token, httponly=True, samesite="lax", secure=settings.secure_cookies,
                        max_age=settings.session_ttl_days * 86400, path="/")
        resp.set_cookie("falsify_csrf", csrf, httponly=False, samesite="lax", secure=settings.secure_cookies,
                        max_age=settings.session_ttl_days * 86400, path="/")
        return resp

    def _auth_key(request: Request, email: str) -> str:
        ip = request.client.host if request.client else "unknown"
        return f"{ip}:{email}"

    @app.post("/v1/auth/signup")
    async def signup(request: Request, db: Session = Depends(get_db)):
        payload = _json(request)
        email = str(payload.get("email", "")).strip().lower()
        password = str(payload.get("password", ""))
        name = str(payload.get("name", ""))
        workspace = str(payload.get("workspace_name") or payload.get("tenant_name") or "My Workspace")
        auth_limiter.check(_auth_key(request, email))
        if "@" not in email or len(password) < 8:
            raise ApiError(422, "validation_error", "a valid email and password of at least 8 characters are required")
        if db.query(dbmod.User).filter_by(email=email).one_or_none() is not None:
            raise ApiError(409, "conflict", "an account with this email already exists")
        user = dbmod.User(email=email, name=name, password_hash=hash_password(password))
        db.add(user)
        db.flush()
        tenant = dbmod.Tenant(name=workspace)
        db.add(tenant)
        db.flush()
        db.add(dbmod.Membership(tenant_id=tenant.id, user_id=user.id, role="owner"))
        db.commit()
        seed_tenant(db, tenant.id, user.id, settings.benchmark_dir)
        token, csrf = _make_session(db, user, tenant)
        db.commit()
        return _session_response(user, tenant, "owner", token, csrf)

    @app.post("/v1/auth/login")
    async def login(request: Request, db: Session = Depends(get_db)):
        payload = _json(request)
        email = str(payload.get("email", "")).strip().lower()
        password = str(payload.get("password", ""))
        auth_limiter.check(_auth_key(request, email))
        user = db.query(dbmod.User).filter_by(email=email).one_or_none()
        if user is None:
            verify_password(password, _dummy_password_hash)  # timing equalization
            raise ApiError(401, "unauthenticated", "invalid email or password")
        if not verify_password(password, user.password_hash):
            raise ApiError(401, "unauthenticated", "invalid email or password")
        tenant_id = str(payload.get("tenant_id") or request.headers.get("X-Tenant-Id") or "")
        membership = None
        if tenant_id:
            membership = db.query(dbmod.Membership).filter_by(user_id=user.id, tenant_id=tenant_id).one_or_none()
        if membership is None:
            membership = db.query(dbmod.Membership).filter_by(user_id=user.id).order_by(dbmod.Membership.created_at).first()
        if membership is None:
            raise ApiError(401, "unauthenticated", "user has no workspace membership")
        tenant = db.query(dbmod.Tenant).filter_by(id=membership.tenant_id).one()
        token, csrf = _make_session(db, user, tenant)
        db.commit()
        return _session_response(user, tenant, membership.role, token, csrf)

    @app.post("/v1/auth/logout")
    def logout(request: Request, ctx: Ctx = Depends(get_ctx)):
        token = ""
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        token = token or request.cookies.get("falsify_session", "")
        if token:
            sess = ctx.db.query(dbmod.Session).filter_by(token_hash=hash_token(token)).one_or_none()
            if sess is not None:
                ctx.db.delete(sess)
                ctx.db.commit()
        resp = JSONResponse({"status": "logged_out"})
        resp.delete_cookie("falsify_session", path="/")
        resp.delete_cookie("falsify_csrf", path="/")
        return resp

    @app.get("/v1/auth/me")
    def me(ctx: Ctx = Depends(get_ctx)):
        memberships = ctx.db.query(dbmod.Membership).filter_by(user_id=ctx.user_id).all()
        tenants = []
        for m in memberships:
            t = ctx.db.query(dbmod.Tenant).filter_by(id=m.tenant_id).one_or_none()
            if t is not None:
                tenants.append({"id": t.id, "name": t.name, "role": m.role})
        return {"user": {"id": ctx.user.id, "email": ctx.user.email, "name": ctx.user.name},
                "tenant": {"id": ctx.tenant.id, "name": ctx.tenant.name}, "role": ctx.role,
                "tenants": tenants, "auth_kind": ctx.auth_kind}

    @app.get("/v1/tenants/{tenant_id}/members")
    def list_members(tenant_id: str, ctx: Ctx = Depends(get_ctx)):
        if tenant_id != ctx.tenant_id:
            raise ApiError(404, "not_found", "tenant not found")
        rows = ctx.db.query(dbmod.Membership).filter_by(tenant_id=tenant_id).all()
        out = []
        for m in rows:
            u = ctx.db.query(dbmod.User).filter_by(id=m.user_id).one_or_none()
            out.append({"id": m.id, "user_id": m.user_id, "email": u.email if u else None,
                        "name": u.name if u else None, "role": m.role})
        return {"members": out}

    @app.post("/v1/tenants/{tenant_id}/members")
    async def add_member(tenant_id: str, request: Request, ctx: Ctx = Depends(get_ctx)):
        if tenant_id != ctx.tenant_id:
            raise ApiError(404, "not_found", "tenant not found")
        ctx.require_role("owner")
        payload = _json(request)
        email = str(payload.get("email", "")).strip().lower()
        role = str(payload.get("role", "viewer"))
        if role not in ("owner", "editor", "viewer", "auditor"):
            raise ApiError(422, "validation_error", "invalid role")
        user = ctx.db.query(dbmod.User).filter_by(email=email).one_or_none()
        if user is None:
            raise ApiError(404, "not_found", "no registered user with that email")
        if ctx.db.query(dbmod.Membership).filter_by(tenant_id=tenant_id, user_id=user.id).one_or_none() is not None:
            raise ApiError(409, "conflict", "user is already a member")
        m = dbmod.Membership(tenant_id=tenant_id, user_id=user.id, role=role)
        ctx.db.add(m)
        audit(ctx, "member.add", user.email)
        ctx.db.commit()
        return {"id": m.id, "user_id": user.id, "email": email, "role": role}

    # -- API keys -----------------------------------------------------------
    @app.post("/v1/api-keys")
    async def create_api_key(request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        payload = _json(request)
        raw_scopes = payload.get("scopes") or ["read", "write"]
        if not isinstance(raw_scopes, list) or not raw_scopes or not set(raw_scopes) <= {"read", "write", "*"}:
            raise ApiError(422, "validation_error", "scopes must be a non-empty subset of [read, write, *]")
        key, prefix, khash = make_api_key()
        row = dbmod.ApiKey(tenant_id=ctx.tenant_id, user_id=ctx.user_id, prefix=prefix, key_hash=khash, scopes=list(raw_scopes))
        ctx.db.add(row)
        audit(ctx, "api_key.create", row.id)
        ctx.db.commit()
        return {"id": row.id, "api_key": key, "prefix": prefix, "scopes": list(row.scopes),
                "warning": "store this key now; it will not be shown again"}

    @app.get("/v1/api-keys")
    def list_api_keys(ctx: Ctx = Depends(get_ctx)):
        rows = ctx.db.query(dbmod.ApiKey).filter_by(tenant_id=ctx.tenant_id).order_by(dbmod.ApiKey.created_at.desc()).all()
        return {"api_keys": [{"id": r.id, "prefix": r.prefix, "revoked": r.revoked_at is not None,
                              "created_at": iso(r.created_at), "last_used_at": iso(r.last_used_at)} for r in rows]}

    @app.post("/v1/api-keys/{key_id}/revoke")
    def revoke_api_key(key_id: str, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        row = ctx.db.query(dbmod.ApiKey).filter_by(id=key_id, tenant_id=ctx.tenant_id).one_or_none()
        if row is None:
            raise ApiError(404, "not_found", "api key not found")
        row.revoked_at = dbmod.utcnow()
        audit(ctx, "api_key.revoke", key_id)
        ctx.db.commit()
        return {"id": key_id, "revoked": True}

    # -- agents -------------------------------------------------------------
    def _agent_out(ctx: Ctx, agent: dbmod.Agent) -> dict:
        versions = (
            ctx.db.query(dbmod.AgentVersion).filter_by(tenant_id=ctx.tenant_id, agent_id=agent.id)
            .order_by(dbmod.AgentVersion.version_no.desc()).all()
        )
        return {"id": agent.id, "name": agent.name, "adapter_kind": agent.adapter_kind, "archived": agent.archived,
                "created_at": iso(agent.created_at),
                "versions": [{"id": v.id, "version_no": v.version_no, "config": v.config, "config_hash": v.config_hash,
                              "model_id": v.model_id, "metering_coverage": v.metering_coverage, "created_at": iso(v.created_at)} for v in versions]}

    @app.post("/v1/agents")
    async def create_agent(request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        payload = _json(request)
        agent = dbmod.Agent(tenant_id=ctx.tenant_id, name=str(payload.get("name", "")).strip(),
                            adapter_kind=str(payload.get("adapter_kind", "reference")))
        if not agent.name:
            raise ApiError(422, "validation_error", "name is required")
        ctx.db.add(agent)
        ctx.db.flush()
        audit(ctx, "agent.create", agent.id)
        ctx.db.commit()
        return _agent_out(ctx, agent)

    @app.get("/v1/agents")
    def list_agents(ctx: Ctx = Depends(get_ctx), limit: int = 50, offset: int = 0):
        q = ctx.db.query(dbmod.Agent).filter_by(tenant_id=ctx.tenant_id).order_by(dbmod.Agent.created_at)
        rows, total = paginate(q, limit, offset)
        return {"agents": [_agent_out(ctx, a) for a in rows], "total": total}

    @app.post("/v1/agents/{agent_id}/versions")
    async def create_agent_version(agent_id: str, request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        agent = ctx.db.query(dbmod.Agent).filter_by(id=agent_id, tenant_id=ctx.tenant_id).one_or_none()
        if agent is None:
            raise ApiError(404, "not_found", "agent not found")
        payload = _json(request)
        config = payload.get("config") or {}
        model_id = payload.get("model_id")
        metering = payload.get("metering_coverage") or ("complete_local" if agent.adapter_kind in ("reference", "oracle", "noop", "false-success", "duplicate-retry") else "unknown")
        last = ctx.db.query(dbmod.AgentVersion).filter_by(tenant_id=ctx.tenant_id, agent_id=agent_id).order_by(dbmod.AgentVersion.version_no.desc()).first()
        version_no = (last.version_no + 1) if last else 1
        row = dbmod.AgentVersion(tenant_id=ctx.tenant_id, agent_id=agent_id, version_no=version_no, config=config,
                                 config_hash=digest_of({"kind": agent.adapter_kind, "config": config, "model_id": model_id}),
                                 model_id=model_id, metering_coverage=metering)
        ctx.db.add(row)
        audit(ctx, "agent_version.create", row.id)
        ctx.db.commit()
        return {"id": row.id, "agent_id": agent_id, "version_no": version_no, "config": config,
                "config_hash": row.config_hash, "model_id": model_id, "metering_coverage": metering}

    # -- environments ---------------------------------------------------------
    @app.get("/v1/environments")
    def list_environments(ctx: Ctx = Depends(get_ctx)):
        seed_environments(ctx.db)
        from sqlalchemy import or_

        rows = (
            ctx.db.query(dbmod.EnvironmentVersion)
            .filter(or_(dbmod.EnvironmentVersion.tenant_id.is_(None), dbmod.EnvironmentVersion.tenant_id == ctx.tenant_id))
            .order_by(dbmod.EnvironmentVersion.domain, dbmod.EnvironmentVersion.version)
            .all()
        )
        return {"environments": [{"id": r.id, "domain": r.domain, "version": r.version, "digest": r.digest,
                                  "schema": r.schema, "builtin": r.tenant_id is None} for r in rows]}

    # -- scenarios ------------------------------------------------------------
    def _scenario_version_out(ctx: Ctx, sv: dbmod.ScenarioVersion) -> dict:
        out = {"id": sv.id, "scenario_id": sv.scenario_id, "version_no": sv.version_no, "status": sv.status,
               "family": sv.family, "split": sv.split, "environment": sv.environment, "digest": sv.digest,
               "visible": sv.visible, "created_at": iso(sv.created_at)}
        if ctx.role in ("owner", "editor"):
            out["hidden"] = sv.hidden
            out["spec"] = sv.spec
        return out

    @app.post("/v1/scenarios")
    async def create_scenario(request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        payload = _json(request)
        raw = payload.get("spec") or payload
        try:
            spec = ScenarioSpec.model_validate(raw)
        except Exception as exc:
            raise ApiError(422, "validation_error", "scenario DSL validation failed", {"errors": [str(e) for e in getattr(exc, "errors", [])] or [str(exc)]})
        errors = validate_scenario(spec)
        if errors:
            raise ApiError(422, "validation_error", "scenario validation failed", {"errors": errors})
        scenario = ctx.db.query(dbmod.Scenario).filter_by(tenant_id=ctx.tenant_id, key=spec.id).one_or_none()
        if scenario is None:
            scenario = dbmod.Scenario(tenant_id=ctx.tenant_id, key=spec.id, created_by=ctx.user_id)
            ctx.db.add(scenario)
            ctx.db.flush()
        if ctx.db.query(dbmod.ScenarioVersion).filter_by(tenant_id=ctx.tenant_id, scenario_id=scenario.id, version_no=spec.version).one_or_none() is not None:
            raise ApiError(409, "conflict", "this scenario version already exists and is immutable")
        sv = dbmod.ScenarioVersion(tenant_id=ctx.tenant_id, scenario_id=scenario.id, version_no=spec.version,
                                   status="draft", family=spec.family, split=spec.split, environment=spec.environment,
                                   visible=spec.visible.model_dump(mode="json"), hidden=spec.hidden.model_dump(mode="json"),
                                   spec=spec.model_dump(mode="json"), digest=spec.digest())
        ctx.db.add(sv)
        audit(ctx, "scenario.create", sv.id)
        ctx.db.commit()
        return _scenario_version_out(ctx, sv)

    @app.post("/v1/scenarios/{scenario_id}/publish")
    async def publish_scenario(scenario_id: str, request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        payload = _json(request)
        version_no = payload.get("version_no")
        q = ctx.db.query(dbmod.ScenarioVersion).filter_by(tenant_id=ctx.tenant_id, scenario_id=scenario_id)
        if version_no is not None:
            q = q.filter_by(version_no=int(version_no))
        sv = q.order_by(dbmod.ScenarioVersion.version_no.desc()).first()
        if sv is None:
            raise ApiError(404, "not_found", "scenario version not found")
        if sv.status == "published":
            raise ApiError(409, "conflict", "scenario version is already published and immutable")
        spec = ScenarioSpec.model_validate(sv.spec)
        errors = validate_scenario(spec)
        if errors:
            raise ApiError(422, "validation_error", "scenario validation failed", {"errors": errors})
        sv.status = "published"
        audit(ctx, "scenario.publish", sv.id)
        ctx.db.commit()
        return _scenario_version_out(ctx, sv)

    @app.get("/v1/scenarios")
    def list_scenarios(ctx: Ctx = Depends(get_ctx), limit: int = 100, offset: int = 0):
        q = ctx.db.query(dbmod.Scenario).filter_by(tenant_id=ctx.tenant_id).order_by(dbmod.Scenario.created_at)
        rows, total = paginate(q, limit, offset)
        out = []
        for s in rows:
            versions = (
                ctx.db.query(dbmod.ScenarioVersion).filter_by(tenant_id=ctx.tenant_id, scenario_id=s.id)
                .order_by(dbmod.ScenarioVersion.version_no).all()
            )
            out.append({"id": s.id, "key": s.key, "created_at": iso(s.created_at),
                        "versions": [_scenario_version_out(ctx, v) for v in versions]})
        return {"scenarios": out, "total": total}

    @app.get("/v1/scenarios/{scenario_id}/versions")
    def scenario_versions(scenario_id: str, ctx: Ctx = Depends(get_ctx)):
        scenario = ctx.db.query(dbmod.Scenario).filter_by(id=scenario_id, tenant_id=ctx.tenant_id).one_or_none()
        if scenario is None:
            raise ApiError(404, "not_found", "scenario not found")
        versions = (
            ctx.db.query(dbmod.ScenarioVersion).filter_by(tenant_id=ctx.tenant_id, scenario_id=scenario_id)
            .order_by(dbmod.ScenarioVersion.version_no).all()
        )
        return {"versions": [_scenario_version_out(ctx, v) for v in versions]}

    # -- experiments ------------------------------------------------------------
    def _create_experiment(ctx: Ctx, payload: dict) -> tuple[dbmod.Experiment, int]:
        name = str(payload.get("name", "")).strip()
        agent_ids = payload.get("agent_version_ids") or []
        scenario_ids = payload.get("scenario_version_ids") or []
        seeds = payload.get("seeds") or [42]
        replicates = int(payload.get("replicates") or 1)
        limits = payload.get("limits") or {}
        simulator = str(payload.get("simulator") or "scripted-v1")
        if not name or not agent_ids or not scenario_ids:
            raise ApiError(422, "validation_error", "name, agent_version_ids and scenario_version_ids are required")
        if len(seeds) > 20 or replicates > 10 or len(agent_ids) * len(scenario_ids) * len(seeds) * replicates > 1000:
            raise ApiError(422, "validation_error", "planned trial count exceeds admission limit (1000)")
        agent_versions = []
        for aid in agent_ids:
            av = ctx.db.query(dbmod.AgentVersion).filter_by(id=aid, tenant_id=ctx.tenant_id).one_or_none()
            if av is None:
                raise ApiError(404, "not_found", f"agent version not found: {aid}")
            agent_versions.append(av)
        scenario_versions = []
        for sid in scenario_ids:
            sv = ctx.db.query(dbmod.ScenarioVersion).filter_by(id=sid, tenant_id=ctx.tenant_id).one_or_none()
            if sv is None:
                raise ApiError(404, "not_found", f"scenario version not found: {sid}")
            if sv.status != "published":
                raise ApiError(422, "validation_error", f"scenario version {sid} is not published")
            scenario_versions.append(sv)
        max_cost = limits.get("max_provider_cost_usd")
        if max_cost is not None:
            try:
                cost_val = float(max_cost)
            except (TypeError, ValueError):
                raise ApiError(422, "validation_error", "max_provider_cost_usd must be numeric")
            if cost_val > 0 and any(av.metering_coverage != "complete_local" for av in agent_versions):
                raise ApiError(422, "validation_error",
                               "strict dollar budget requires fully metered adapters; unmetered agent versions are present")
        planned = len(agent_versions) * len(scenario_versions) * len(seeds) * replicates
        active = (
            ctx.db.query(dbmod.Trial)
            .filter(dbmod.Trial.tenant_id == ctx.tenant_id, dbmod.Trial.status.in_(["queued", "provisioning", "running", "verifying"]))
            .count()
        )
        if active + planned > settings.max_active_trials_per_tenant:
            raise ApiError(429, "quota_exceeded", "tenant active-trial quota exceeded")
        manifest = {
            "name": name,
            "agents": [{"agent_version_id": av.id, "agent_id": av.agent_id, "config_hash": av.config_hash, "model_id": av.model_id} for av in agent_versions],
            "scenarios": [{"scenario_version_id": sv.id, "key": (sv.spec or {}).get("id"), "version": sv.version_no, "digest": sv.digest, "environment": sv.environment} for sv in scenario_versions],
            "seeds": list(seeds), "replicates": replicates, "simulator": simulator, "limits": limits,
            "falsify_version": "0.1.0",
        }
        experiment = dbmod.Experiment(tenant_id=ctx.tenant_id, name=name, status="queued", manifest=manifest,
                                      manifest_digest=digest_of(manifest), limits=limits, simulator=simulator,
                                      created_by=ctx.user_id)
        ctx.db.add(experiment)
        ctx.db.flush()
        for av in agent_versions:
            for sv in scenario_versions:
                for seed in seeds:
                    for rep in range(replicates):
                        trial = dbmod.Trial(tenant_id=ctx.tenant_id, experiment_id=experiment.id,
                                            agent_version_id=av.id, scenario_version_id=sv.id,
                                            seed=int(seed), replicate=rep, status="queued")
                        ctx.db.add(trial)
                        ctx.db.flush()
                        attempt = dbmod.TrialAttempt(tenant_id=ctx.tenant_id, trial_id=trial.id, attempt_no=1, status="queued")
                        ctx.db.add(attempt)
                        ctx.db.flush()
                        ctx.db.add(dbmod.Job(tenant_id=ctx.tenant_id, trial_id=trial.id, attempt_id=attempt.id, state="queued"))
        audit(ctx, "experiment.create", experiment.id)
        ctx.db.commit()
        return experiment, planned

    @app.post("/v1/experiments", status_code=202)
    async def create_experiment(request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        prior = idempotency_lookup(ctx, request, "POST /v1/experiments")
        if prior is not None:
            return JSONResponse(status_code=prior[0], content=prior[1])
        payload = _json(request)
        experiment, planned = _create_experiment(ctx, payload)
        body = {"id": experiment.id, "status": "queued", "planned_trials": planned,
                "manifest_digest": experiment.manifest_digest, "created_at": iso(experiment.created_at)}
        idempotency_store(ctx, request, "POST /v1/experiments", 202, body)
        ctx.db.commit()
        return JSONResponse(status_code=202, content=body)

    def _get_experiment(ctx: Ctx, experiment_id: str) -> dbmod.Experiment:
        exp = ctx.db.query(dbmod.Experiment).filter_by(id=experiment_id, tenant_id=ctx.tenant_id).one_or_none()
        if exp is None:
            raise ApiError(404, "not_found", "experiment not found")
        return exp

    def _experiment_trials(ctx: Ctx, experiment_id: str) -> list[dict]:
        trials = ctx.db.query(dbmod.Trial).filter_by(experiment_id=experiment_id, tenant_id=ctx.tenant_id).order_by(dbmod.Trial.created_at).all()
        return trial_metric_dicts(ctx.db, trials)

    @app.get("/v1/experiments")
    def list_experiments(ctx: Ctx = Depends(get_ctx), limit: int = 50, offset: int = 0):
        q = ctx.db.query(dbmod.Experiment).filter_by(tenant_id=ctx.tenant_id).order_by(dbmod.Experiment.created_at.desc())
        rows, total = paginate(q, limit, offset)
        out = []
        for e in rows:
            trials = _experiment_trials(ctx, e.id)
            out.append({"id": e.id, "name": e.name, "status": e.status, "manifest_digest": e.manifest_digest,
                        "created_at": iso(e.created_at), "summary": summarize(trials)})
        return {"experiments": out, "total": total}

    @app.get("/v1/experiments/{experiment_id}")
    def get_experiment(experiment_id: str, ctx: Ctx = Depends(get_ctx)):
        exp = _get_experiment(ctx, experiment_id)
        trials = _experiment_trials(ctx, exp.id)
        return {"id": exp.id, "name": exp.name, "status": exp.status, "manifest": exp.manifest,
                "manifest_digest": exp.manifest_digest, "limits": exp.limits, "simulator": exp.simulator,
                "cancel_requested": exp.cancel_requested, "created_at": iso(exp.created_at),
                "summary": summarize(trials)}

    @app.get("/v1/experiments/{experiment_id}/trials")
    def experiment_trials(experiment_id: str, ctx: Ctx = Depends(get_ctx), limit: int = 100, offset: int = 0,
                          status: str | None = None, verdict: str | None = None):
        exp = _get_experiment(ctx, experiment_id)
        q = ctx.db.query(dbmod.Trial).filter_by(experiment_id=exp.id, tenant_id=ctx.tenant_id)
        if status:
            q = q.filter_by(status=status)
        if verdict:
            q = q.filter_by(verdict=verdict)
        rows, total = paginate(q.order_by(dbmod.Trial.created_at), limit, offset)
        return {"trials": trial_metric_dicts(ctx.db, rows), "total": total}

    @app.post("/v1/experiments/{experiment_id}/cancel", status_code=202)
    def cancel_experiment(experiment_id: str, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        exp = _get_experiment(ctx, experiment_id)
        exp.cancel_requested = True
        queued = ctx.db.query(dbmod.Trial).filter_by(experiment_id=exp.id, tenant_id=ctx.tenant_id, status="queued").all()
        for t in queued:
            t.status = "cancelled"
            attempt = latest_attempt(ctx.db, t.id)
            if attempt is not None:
                attempt.status = "cancelled"
                attempt.finished_at = dbmod.utcnow()
            job = ctx.db.query(dbmod.Job).filter_by(trial_id=t.id).one_or_none()
            if job is not None:
                job.state = "done"
        audit(ctx, "experiment.cancel", exp.id)
        ctx.db.commit()
        derive_experiment_status(ctx.db, exp.id)
        return JSONResponse(status_code=202, content={"id": exp.id, "status": exp.status, "cancel_requested": True})

    @app.get("/v1/experiments/{experiment_id}/stream")
    def experiment_stream(experiment_id: str, ctx: Ctx = Depends(get_ctx), after: int = 0):
        exp = _get_experiment(ctx, experiment_id)

        def gen():
            # Event seq is per-attempt, so cursors must be per-attempt too:
            # a single global cursor would skip events from other attempts
            # whose seq restarts at 1. `after` seeds every attempt (legacy
            # single-cursor clients; the web client refetches on any event).
            cursors: dict[str, int] = {}
            idle = 0
            while True:
                db = engine_factory()
                try:
                    trials = db.query(dbmod.Trial).filter_by(experiment_id=exp.id, tenant_id=ctx.tenant_id).all()
                    attempt_ids = [a.id for t in trials for a in db.query(dbmod.TrialAttempt).filter_by(trial_id=t.id).all()]
                    rows = []
                    if attempt_ids:
                        fetched = (
                            db.query(dbmod.Event)
                            .filter(dbmod.Event.attempt_id.in_(attempt_ids), dbmod.Event.seq > after)
                            .order_by(dbmod.Event.created_at, dbmod.Event.seq)
                            .limit(500)
                            .all()
                        )
                        rows = [e for e in fetched if e.seq > cursors.get(e.attempt_id, after)][:100]
                    terminal = all(t.status in ("completed", "infra_error", "timed_out", "cancelled") for t in trials) and bool(trials)
                    for e in rows:
                        cursors[e.attempt_id] = max(cursors.get(e.attempt_id, after), e.seq)
                        yield f"id: {e.attempt_id}:{e.seq}\nevent: update\ndata: {json.dumps({'attempt_id': e.attempt_id, 'seq': e.seq, 'type': e.type, 'payload': e.payload})}\n\n"
                    if rows:
                        idle = 0
                    if terminal and not rows:
                        yield ": terminal\n\n"
                        break
                    if not rows:
                        idle += 1
                        if idle % 10 == 0:
                            yield ": heartbeat\n\n"
                        time.sleep(0.5)
                finally:
                    db.close()
                if idle > 600:  # ~5 minutes max per connection; client reconnects with cursor
                    break

        return StreamingResponse(gen(), media_type="text/event-stream")

    # -- trials ---------------------------------------------------------------
    def _get_trial(ctx: Ctx, trial_id: str) -> dbmod.Trial:
        trial = ctx.db.query(dbmod.Trial).filter_by(id=trial_id, tenant_id=ctx.tenant_id).one_or_none()
        if trial is None:
            raise ApiError(404, "not_found", "trial not found")
        return trial

    @app.get("/v1/trials/{trial_id}")
    def get_trial(trial_id: str, ctx: Ctx = Depends(get_ctx)):
        trial = _get_trial(ctx, trial_id)
        out = trial_metric_dict(ctx.db, trial)
        attempts = ctx.db.query(dbmod.TrialAttempt).filter_by(trial_id=trial.id).order_by(dbmod.TrialAttempt.attempt_no).all()
        out["attempts"] = [{"id": a.id, "attempt_no": a.attempt_no, "status": a.status, "verdict": a.verdict,
                            "evidence_coverage": a.evidence_coverage, "created_at": iso(a.created_at),
                            "finished_at": iso(a.finished_at)} for a in attempts]
        exp = ctx.db.query(dbmod.Experiment).filter_by(id=trial.experiment_id).one_or_none()
        out["manifest_digest"] = exp.manifest_digest if exp else None
        return out

    @app.get("/v1/trials/{trial_id}/events")
    def trial_events(trial_id: str, ctx: Ctx = Depends(get_ctx), after: int = 0, limit: int = 100):
        trial = _get_trial(ctx, trial_id)
        attempt = latest_attempt(ctx.db, trial.id)
        if attempt is None:
            return {"events": [], "total": 0}
        rows = (
            ctx.db.query(dbmod.Event)
            .filter_by(attempt_id=attempt.id)
            .filter(dbmod.Event.seq > after)
            .order_by(dbmod.Event.seq)
            .limit(max(1, min(500, limit)))
            .all()
        )
        return {"attempt_id": attempt.id,
                "events": [{"seq": e.seq, "type": e.type, "payload": e.payload, "created_at": iso(e.created_at)} for e in rows]}

    @app.get("/v1/trials/{trial_id}/evidence")
    def get_trial_evidence(trial_id: str, ctx: Ctx = Depends(get_ctx)):
        trial = _get_trial(ctx, trial_id)
        return trial_evidence(ctx.db, trial, ctx.role)

    @app.post("/v1/trials/{trial_id}/replay")
    async def replay_trial(trial_id: str, request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        trial = _get_trial(ctx, trial_id)
        payload = _json(request)
        mode = str(payload.get("mode") or "recorded")
        if mode == "recorded":
            attempt = latest_attempt(ctx.db, trial.id)
            count = ctx.db.query(dbmod.Event).filter_by(attempt_id=attempt.id).count() if attempt else 0
            return {"mode": "recorded", "trial_id": trial.id, "events": count,
                    "evidence": trial_evidence(ctx.db, trial, ctx.role),
                    "note": "recorded replay; no live tools were called"}
        if mode == "reexecute":
            exp = ctx.db.query(dbmod.Experiment).filter_by(id=trial.experiment_id).one_or_none()
            new_payload = {"name": f"reexecute-{trial.id[:8]}", "agent_version_ids": [trial.agent_version_id],
                           "scenario_version_ids": [trial.scenario_version_id], "seeds": [trial.seed],
                           "replicates": 1, "simulator": exp.simulator if exp else "scripted-v1",
                           "limits": exp.limits if exp else {}}
            experiment, _planned = _create_experiment(ctx, new_payload)
            return {"mode": "reexecute", "source_trial_id": trial.id, "experiment_id": experiment.id,
                    "status": experiment.status, "note": "fresh attempt in a fresh environment"}
        raise ApiError(422, "validation_error", "mode must be recorded or reexecute")

    @app.post("/v1/trials/{trial_id}/clone-regression")
    def clone_regression(trial_id: str, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        trial = _get_trial(ctx, trial_id)
        sv = ctx.db.query(dbmod.ScenarioVersion).filter_by(id=trial.scenario_version_id, tenant_id=ctx.tenant_id).one_or_none()
        if sv is None:
            raise ApiError(404, "not_found", "source scenario version not found")
        raw = json.loads(json.dumps(sv.spec))
        base_key = str(raw.get("id"))
        raw["id"] = f"{base_key}.regression-{trial.id[:8]}"
        spec = ScenarioSpec.model_validate(raw)
        errors = validate_scenario(spec)
        if errors:
            raise ApiError(422, "validation_error", "cloned scenario invalid", {"errors": errors})
        scenario = dbmod.Scenario(tenant_id=ctx.tenant_id, key=spec.id, created_by=ctx.user_id)
        ctx.db.add(scenario)
        ctx.db.flush()
        new_sv = dbmod.ScenarioVersion(tenant_id=ctx.tenant_id, scenario_id=scenario.id, version_no=1, status="published",
                                       family=spec.family, split=spec.split, environment=spec.environment,
                                       visible=spec.visible.model_dump(mode="json"), hidden=spec.hidden.model_dump(mode="json"),
                                       spec=spec.model_dump(mode="json"), digest=spec.digest())
        ctx.db.add(new_sv)
        audit(ctx, "scenario.clone_regression", new_sv.id)
        ctx.db.commit()
        return _scenario_version_out(ctx, new_sv)

    # -- comparisons ------------------------------------------------------------
    @app.post("/v1/comparisons")
    async def create_comparison(request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        payload = _json(request)
        baseline_id = str(payload.get("baseline_experiment_id") or "")
        candidate_id = str(payload.get("candidate_experiment_id") or "")
        baseline = _get_experiment(ctx, baseline_id)
        candidate = _get_experiment(ctx, candidate_id)
        b_trials = _experiment_trials(ctx, baseline.id)
        c_trials = _experiment_trials(ctx, candidate.id)
        result = compare(b_trials, c_trials)
        gate = evaluate_gate(result, c_trials, payload.get("gate"))
        row = dbmod.Comparison(tenant_id=ctx.tenant_id, baseline_experiment_id=baseline.id,
                               candidate_experiment_id=candidate.id, result=result, gate=gate)
        ctx.db.add(row)
        audit(ctx, "comparison.create", row.id)
        ctx.db.commit()
        return {"id": row.id, "baseline_experiment_id": baseline.id, "candidate_experiment_id": candidate.id,
                "result": result, "gate": gate}

    @app.get("/v1/comparisons/{comparison_id}")
    def get_comparison(comparison_id: str, ctx: Ctx = Depends(get_ctx)):
        row = ctx.db.query(dbmod.Comparison).filter_by(id=comparison_id, tenant_id=ctx.tenant_id).one_or_none()
        if row is None:
            raise ApiError(404, "not_found", "comparison not found")
        return {"id": row.id, "baseline_experiment_id": row.baseline_experiment_id,
                "candidate_experiment_id": row.candidate_experiment_id, "result": row.result, "gate": row.gate,
                "created_at": iso(row.created_at)}

    @app.get("/v1/comparisons/{comparison_id}/gate")
    def get_gate(comparison_id: str, ctx: Ctx = Depends(get_ctx)):
        row = ctx.db.query(dbmod.Comparison).filter_by(id=comparison_id, tenant_id=ctx.tenant_id).one_or_none()
        if row is None:
            raise ApiError(404, "not_found", "comparison not found")
        return {"comparison_id": row.id, **row.gate}

    # -- regression suites --------------------------------------------------------
    @app.post("/v1/regression-suites")
    async def create_suite(request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        payload = _json(request)
        items = payload.get("scenario_version_ids") or []
        for sid in items:
            if ctx.db.query(dbmod.ScenarioVersion).filter_by(id=sid, tenant_id=ctx.tenant_id).one_or_none() is None:
                raise ApiError(404, "not_found", f"scenario version not found: {sid}")
        row = dbmod.RegressionSuite(tenant_id=ctx.tenant_id, name=str(payload.get("name", "")).strip(), items=list(items))
        if not row.name:
            raise ApiError(422, "validation_error", "name is required")
        ctx.db.add(row)
        audit(ctx, "regression_suite.create", row.id)
        ctx.db.commit()
        return {"id": row.id, "name": row.name, "scenario_version_ids": row.items}

    @app.get("/v1/regression-suites")
    def list_suites(ctx: Ctx = Depends(get_ctx)):
        rows = ctx.db.query(dbmod.RegressionSuite).filter_by(tenant_id=ctx.tenant_id).order_by(dbmod.RegressionSuite.created_at.desc()).all()
        return {"regression_suites": [{"id": r.id, "name": r.name, "scenario_version_ids": r.items, "created_at": iso(r.created_at)} for r in rows]}

    # -- exports ------------------------------------------------------------------
    def _sign_download(artifact_id: str, expires: int) -> str:
        sig = hmac.new(settings.signing_secret.encode(), f"{artifact_id}.{expires}".encode(), hashlib.sha256).hexdigest()
        return f"/v1/artifacts/{artifact_id}/download?expires={expires}&sig={sig}"

    @app.post("/v1/experiments/{experiment_id}/exports")
    async def create_export(experiment_id: str, request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        exp = _get_experiment(ctx, experiment_id)
        payload = _json(request)
        fmt = str(payload.get("format") or "json").lower()
        trials = _experiment_trials(ctx, exp.id)
        if fmt == "json":
            content, media = build_json_export(exp, trials, summarize(trials)), "application/json"
            suffix = "json"
        elif fmt == "junit":
            content, media = build_junit(exp, trials), "application/xml"
            suffix = "xml"
        else:
            raise ApiError(422, "validation_error", "format must be json or junit")
        key = f"{ctx.tenant_id}/exports/{exp.id}-{uuid.uuid4().hex[:8]}.{suffix}"
        okey, checksum, size = artifacts.put(key, content)
        row = dbmod.Artifact(tenant_id=ctx.tenant_id, object_key=okey, checksum=checksum, size_bytes=size,
                             media_type=media, state="ready",
                             expires_at=dbmod.utcnow() + timedelta(days=30))
        ctx.db.add(row)
        audit(ctx, "experiment.export", row.id)
        ctx.db.commit()
        expires = int(time.time()) + 3600
        return {"artifact_id": row.id, "format": fmt, "checksum": checksum,
                "download_url": _sign_download(row.id, expires), "expires_at": expires}

    @app.get("/v1/artifacts/{artifact_id}/download")
    def download_artifact(artifact_id: str, request: Request, expires: int = 0, sig: str = ""):
        expected = hmac.new(settings.signing_secret.encode(), f"{artifact_id}.{expires}".encode(), hashlib.sha256).hexdigest()
        if not sig or not hmac.compare_digest(sig, expected) or expires < int(time.time()):
            raise ApiError(403, "forbidden", "invalid or expired download signature")
        db = engine_factory()
        try:
            row = db.query(dbmod.Artifact).filter_by(id=artifact_id).one_or_none()
            if row is None:
                raise ApiError(404, "not_found", "artifact not found")
            key, media = row.object_key, row.media_type
        finally:
            db.close()
        content = artifacts.get(key)
        return Response(content=content, media_type=media)

    # -- overview / audit / demo ----------------------------------------------------
    @app.get("/v1/overview")
    def overview(ctx: Ctx = Depends(get_ctx), limit: int = 500):
        trials = (
            ctx.db.query(dbmod.Trial).filter_by(tenant_id=ctx.tenant_id)
            .order_by(dbmod.Trial.created_at.desc()).limit(max(1, min(2000, limit))).all()
        )
        dicts = trial_metric_dicts(ctx.db, trials)
        return {"summary": summarize(dicts), "trials_considered": len(dicts)}

    @app.get("/v1/audit")
    def list_audit(ctx: Ctx = Depends(get_ctx), limit: int = 100, offset: int = 0):
        if ctx.role not in ("owner", "auditor"):
            raise ApiError(403, "forbidden", "owner or auditor role required")
        q = ctx.db.query(dbmod.AuditEvent).filter_by(tenant_id=ctx.tenant_id).order_by(dbmod.AuditEvent.created_at.desc())
        rows, total = paginate(q, limit, offset)
        return {"audit_events": [{"id": r.id, "actor_id": r.actor_id, "operation": r.operation, "target": r.target,
                                  "decision": r.decision, "request_id": r.request_id, "created_at": iso(r.created_at)} for r in rows],
                "total": total}

    @app.post("/v1/demo/seed")
    def demo_seed(ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        result = seed_tenant(ctx.db, ctx.tenant_id, ctx.user_id, settings.benchmark_dir)
        audit(ctx, "demo.seed", "")
        ctx.db.commit()
        return result

    # -- runner + runtime ------------------------------------------------------------
    @app.post("/v1/runner/claim")
    async def runner_claim(request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        payload = _json(request)
        worker_id = str(payload.get("worker_id") or f"runner-{ctx.user_id[:8]}")
        # Reaping and claiming happen inside the worker process normally; the
        # runner endpoint claims tenant-scoped jobs for customer-hosted runners.
        claimed = claim_job(engine_factory, worker_id, tenant_id=ctx.tenant_id)
        if claimed is None:
            return {"claimed": False}
        job_id, epoch = claimed
        db = engine_factory()
        try:
            job = db.query(dbmod.Job).filter_by(id=job_id).one()
            trial = db.query(dbmod.Trial).filter_by(id=job.trial_id).one()
            sv = db.query(dbmod.ScenarioVersion).filter_by(id=trial.scenario_version_id).one()
            spec = ScenarioSpec.model_validate(sv.spec)
            return {"claimed": True, "job_id": job_id, "epoch": epoch, "trial_id": trial.id,
                    "attempt_id": job.attempt_id, "visible_task": spec.visible_payload(),
                    "tool_manifest": list(spec.visible.allowed_tools), "seed": trial.seed}
        finally:
            db.close()

    @app.post("/v1/runner/trials/{trial_id}/events")
    async def runner_events(trial_id: str, request: Request, ctx: Ctx = Depends(get_ctx)):
        ctx.require_role("editor")
        payload = _json(request)
        trial = ctx.db.query(dbmod.Trial).filter_by(id=trial_id, tenant_id=ctx.tenant_id).one_or_none()
        if trial is None:
            raise ApiError(404, "not_found", "trial not found")
        job = ctx.db.query(dbmod.Job).filter_by(trial_id=trial.id).one_or_none()
        epoch = payload.get("epoch")
        if epoch is None:
            raise ApiError(422, "validation_error", "epoch is required for fenced runner events")
        if job is not None and int(epoch) != job.epoch:
            raise ApiError(409, "conflict", "stale fencing epoch")
        attempt = latest_attempt(ctx.db, trial.id)
        if attempt is None:
            raise ApiError(404, "not_found", "attempt not found")
        from falsify_worker.runner import append_event

        # A customer runner reports progress only. Verifier-sensitive event
        # types are owned by the trusted worker and must not be forgeable.
        reserved = {"fault_triggered", "trial_terminal", "state_frozen", "trial_provisioned",
                    "evidence_missing", "lease_expired", "stale_worker_rejected", "policy_denied",
                    "tool_call", "tool_result"}
        accepted = 0
        for event in payload.get("events") or []:
            etype = str(event.get("type", "runner_event"))
            if etype in reserved or not etype.startswith("runner_"):
                raise ApiError(422, "validation_error", f"runner event type not allowed: {etype}")
            append_event(ctx.db, ctx.tenant_id, attempt.id, etype, event.get("payload") or {})
            accepted += 1
        ctx.db.commit()
        return {"trial_id": trial.id, "accepted": accepted}

    @app.post("/v1/runtime/trials/{trial_id}/tools/{operation}")
    async def runtime_tool(trial_id: str, operation: str, request: Request):
        payload = _json(request)
        token = request.headers.get("X-Trial-Token", "")
        if not token:
            raise ApiError(401, "unauthenticated", "X-Trial-Token capability token is required")
        db = engine_factory()
        try:
            trial = db.query(dbmod.Trial).filter_by(id=trial_id).one_or_none()
            if trial is None:
                raise ApiError(404, "not_found", "trial not found")
            attempt = latest_attempt(db, trial.id)
            if attempt is None or not attempt.capability_hash or hash_token(token) != attempt.capability_hash:
                raise ApiError(401, "unauthenticated", "invalid trial capability token")
            sv = db.query(dbmod.ScenarioVersion).filter_by(id=trial.scenario_version_id).one()
            spec = ScenarioSpec.model_validate(sv.spec)
            result = Gateway().call(
                db, attempt=attempt, spec=spec, call_id=str(payload.get("call_id") or "runtime-1"),
                operation=operation, args=payload.get("args") or {},
                idempotency_key=str(payload.get("idempotency_key") or "runtime-key"),
                capability_token=token,
            )
            return result
        finally:
            db.close()

    return app


def _json(request: Request) -> dict:
    body = getattr(request.state, "raw_body", b"") or b""
    if not body:
        return {}
    try:
        data = json.loads(body)
    except Exception:
        raise ApiError(400, "invalid_json", "request body must be valid JSON")
    return data if isinstance(data, dict) else {"value": data}


app = create_app()
