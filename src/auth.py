"""Local account/session authentication and explicit research-platform roles.

This authenticates application users, not clinical credentials or hospital
identities. Sessions are opaque, revocable and stored only as hashes. HTTPS is
required away from loopback. No development password is embedded or generated.
"""

from contextlib import contextmanager
import base64
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from functools import lru_cache
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.responses import JSONResponse


ROLES = {"admin", "reviewer", "researcher", "viewer"}
SESSION_COOKIE = "blockmed_session"
SESSION_SECONDS = 8 * 60 * 60
LOGIN_WINDOW_SECONDS = 15 * 60
DEFAULT_DEV_ORIGINS = {
    f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (3000, 5173)
}
DEV_PRINCIPAL = {"id": "dev-disabled", "username": "local-dev", "role": "admin", "authenticated": False}
USERNAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,63}$")


def auth_enabled():
    mode = os.environ.get("BLOCKMED_AUTH_MODE", "required").strip().lower()
    if mode not in {"required", "disabled"}:
        raise ValueError("BLOCKMED_AUTH_MODE must be required or disabled")
    return mode == "required"


def _loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _origin(value):
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username
                or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
            return None
        port = parsed.port
        hostname = parsed.hostname.lower()
        if ":" in hostname:
            hostname = f"[{hostname}]"
        port_text = f":{port}" if port and port != (443 if parsed.scheme == "https" else 80) else ""
        return f"{parsed.scheme}://{hostname}{port_text}"
    except ValueError:
        return None


def configured_origins():
    origins = set()
    for entry in os.environ.get("BLOCKMED_TRUSTED_ORIGINS", "").split(","):
        if not entry.strip():
            continue
        normalized = _origin(entry.strip())
        if normalized is None:
            raise ValueError("BLOCKMED_TRUSTED_ORIGINS contains an invalid origin")
        origins.add(normalized)
    return origins


def cors_origins():
    return sorted(DEFAULT_DEV_ORIGINS | configured_origins())


def check_request_origin(request, *, require_origin=False):
    target = _origin(str(request.base_url).rstrip("/"))
    explicit = configured_origins()
    local_target = _loopback(request.url.hostname or "")
    if target is None or not (local_target or target in explicit):
        raise HTTPException(403, "Untrusted application host")
    if not local_target and request.url.scheme != "https":
        raise HTTPException(403, "HTTPS is required for remote authentication")
    source = request.headers.get("origin")
    if source is None:
        referer = request.headers.get("referer")
        if referer:
            parsed = urlsplit(referer)
            source = f"{parsed.scheme}://{parsed.netloc}"
    if source is None:
        if require_origin:
            raise HTTPException(403, "A trusted Origin header is required")
        return
    normalized = _origin(source)
    allowed = {target} | explicit | (DEFAULT_DEV_ORIGINS if local_target else set())
    if normalized is None or normalized not in allowed:
        raise HTTPException(403, "Request origin is not trusted")


def password_hash(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=32768, r=8, p=3, dklen=32, maxmem=64 * 1024 * 1024)
    return "scrypt$32768$8$3$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def password_matches(password, stored):
    try:
        name, n, r, p, salt, expected = stored.split("$")
        if (name, n, r, p) != ("scrypt", "32768", "8", "3"):
            return False
        digest = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt, validate=True),
                                n=int(n), r=int(r), p=int(p), dklen=32, maxmem=64 * 1024 * 1024)
        return hmac.compare_digest(digest, base64.b64decode(expected, validate=True))
    except (ValueError, TypeError):
        return False


def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=15, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value):
        value = value.strip().lower()
        if not USERNAME.fullmatch(value):
            raise ValueError("Username must be 3..64 letters, digits, dots, underscores or hyphens")
        return value


class CreateUser(Credentials):
    role: str
    full_name: str | None = Field(default=None, max_length=120)
    designation: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    hospital_id: str | None = Field(default=None, max_length=64)

    @field_validator("role")
    @classmethod
    def validate_role(cls, value):
        if value not in ROLES:
            raise ValueError("Unknown account role")
        return value


class UpdateUser(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1, strict=True)
    role: str | None = None
    active: bool | None = Field(default=None, strict=True)
    full_name: str | None = Field(default=None, max_length=120)
    designation: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    hospital_id: str | None = Field(default=None, max_length=64)

    @field_validator("role")
    @classmethod
    def validate_role(cls, value):
        if value is not None and value not in ROLES:
            raise ValueError("Unknown account role")
        return value


class ChangePassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    old_password: str = Field(min_length=15, max_length=128)
    new_password: str = Field(min_length=15, max_length=128)


class AuthStore:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS auth_users (
                    id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL, role TEXT NOT NULL, active INTEGER NOT NULL,
                    revision INTEGER NOT NULL, created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS auth_sessions (
                    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL,
                    csrf_token TEXT NOT NULL, expires_at REAL NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES auth_users(id)
                );
                CREATE TABLE IF NOT EXISTS auth_attempts (
                    bucket TEXT PRIMARY KEY, started REAL NOT NULL, attempts INTEGER NOT NULL
                );
            """)
            existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(auth_users)").fetchall()}
            for col_def in ("full_name TEXT", "designation TEXT", "phone TEXT", "hospital_id TEXT"):
                col_name = col_def.split()[0]
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE auth_users ADD COLUMN {col_def}")

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @staticmethod
    def public_user(row):
        keys = set(row.keys())
        return {
            **{key: row[key] for key in ("id", "username", "role", "active", "revision", "created_at")},
            "full_name": row["full_name"] if "full_name" in keys else None,
            "designation": row["designation"] if "designation" in keys else None,
            "phone": row["phone"] if "phone" in keys else None,
            "hospital_id": row["hospital_id"] if "hospital_id" in keys else None,
        }

    def needs_setup(self):
        with self.connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM auth_users").fetchone()[0] == 0

    def create_user(
        self,
        username,
        password,
        role,
        *,
        first_admin=False,
        full_name=None,
        designation=None,
        phone=None,
        hospital_id=None,
    ):
        # Validate direct library callers as strictly as HTTP bodies.
        request = CreateUser(
            username=username,
            password=password,
            role=role,
            full_name=(full_name or "").strip()[:120] or None,
            designation=(designation or "").strip()[:120] or None,
            phone=(phone or "").strip()[:40] or None,
            hospital_id=(hospital_id or "").strip()[:64] or None,
        )
        if first_admin and not self.needs_setup():
            raise HTTPException(409, "Initial setup has already been completed")
        encoded = password_hash(request.password)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if first_admin and conn.execute("SELECT COUNT(*) FROM auth_users").fetchone()[0]:
                raise HTTPException(409, "Initial setup has already been completed")
            if first_admin and request.role != "admin":
                raise ValueError("Initial account must be an administrator")
            user_id = str(uuid4())
            try:
                conn.execute(
                    """INSERT INTO auth_users (
                        id, username, password_hash, role, active, revision, created_at,
                        full_name, designation, phone, hospital_id
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        user_id,
                        request.username,
                        encoded,
                        request.role,
                        1,
                        1,
                        time.time(),
                        request.full_name,
                        request.designation,
                        request.phone,
                        request.hospital_id,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, "Username is already registered") from exc
            return self.public_user(conn.execute("SELECT * FROM auth_users WHERE id=?", (user_id,)).fetchone())

    def list_users(self):
        with self.connect() as conn:
            users = [self.public_user(row) for row in conn.execute("SELECT * FROM auth_users ORDER BY username")]
        return {"items": users, "total": len(users)}

    def update_user(self, user_id, changes):
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM auth_users WHERE id=?", (user_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Account not found")
            if row["revision"] != changes.revision:
                raise HTTPException(409, "Account changed; reload before saving")
            role = changes.role if changes.role is not None else row["role"]
            active = changes.active if changes.active is not None else bool(row["active"])
            if row["role"] == "admin" and row["active"] and (role != "admin" or not active):
                count = conn.execute("SELECT COUNT(*) FROM auth_users WHERE role='admin' AND active=1").fetchone()[0]
                if count <= 1:
                    raise HTTPException(409, "The last active administrator cannot be disabled or demoted")
            conn.execute("UPDATE auth_users SET role=?,active=?,revision=revision+1 WHERE id=?", (role, int(active), user_id))
            conn.execute("DELETE FROM auth_sessions WHERE user_id=?", (user_id,))
            return self.public_user(conn.execute("SELECT * FROM auth_users WHERE id=?", (user_id,)).fetchone())

    def _reserve_login_attempt(self, username, client_ip):
        now = time.time()
        buckets = [(_token_hash("user:" + username), 8), (_token_hash("ip:" + client_ip), 40)]
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM auth_attempts WHERE started < ?", (now - LOGIN_WINDOW_SECONDS,))
            for bucket, limit in buckets:
                existing = conn.execute("SELECT attempts FROM auth_attempts WHERE bucket=?", (bucket,)).fetchone()
                if existing and existing["attempts"] >= limit:
                    raise HTTPException(429, "Too many sign-in attempts; retry after 15 minutes", headers={"Retry-After": "900"})
            for bucket, _ in buckets:
                conn.execute("INSERT INTO auth_attempts VALUES(?,?,1) ON CONFLICT(bucket) DO UPDATE SET attempts=attempts+1", (bucket, now))

    def login(self, username, password, client_ip):
        self._reserve_login_attempt(username, client_ip)
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM auth_users WHERE username=?", (username,)).fetchone()
        # A fixed-cost dummy hash avoids a cheap nonexistent-user branch. It is
        # never accepted as a credential and contains no usable password.
        stored = row["password_hash"] if row else "scrypt$32768$8$3$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
        valid = password_matches(password, stored)
        if row is None or not row["active"] or not valid:
            raise HTTPException(401, "Invalid username or password")
        with self.connect() as conn:
            conn.execute("DELETE FROM auth_attempts WHERE bucket=?", (_token_hash("user:" + username),))
        return self.new_session(row["id"], expected_password_hash=stored)

    def new_session(self, user_id, *, expected_password_hash=None):
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        expires_at = time.time() + SESSION_SECONDS
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user = conn.execute("SELECT * FROM auth_users WHERE id=?", (user_id,)).fetchone()
            if (not user or not user["active"] or
                    (expected_password_hash is not None and user["password_hash"] != expected_password_hash)):
                raise HTTPException(401, "Account changed; sign in again")
            conn.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (time.time(),))
            conn.execute("INSERT INTO auth_sessions VALUES(?,?,?,?)", (_token_hash(token), user_id, csrf, expires_at))
            session = {"user": self.public_user(user), "csrf_token": csrf, "expires_at": expires_at}
        return token, session

    def session(self, token):
        if not token or len(token) > 128:
            return None
        with self.connect() as conn:
            row = conn.execute("""SELECT u.*,s.csrf_token,s.expires_at FROM auth_sessions s
                JOIN auth_users u ON u.id=s.user_id WHERE token_hash=? AND expires_at > ? AND active=1""",
                (_token_hash(token), time.time())).fetchone()
        if not row:
            return None
        return {"user": self.public_user(row), "csrf_token": row["csrf_token"], "expires_at": row["expires_at"]}

    def logout(self, token):
        if token and len(token) <= 128:
            with self.connect() as conn:
                conn.execute("DELETE FROM auth_sessions WHERE token_hash=?", (_token_hash(token),))

    def change_password(self, user_id, old_password, new_password, client_ip):
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM auth_users WHERE id=? AND active=1", (user_id,)).fetchone()
        if row is None:
            raise HTTPException(401, "Authentication required")
        self._reserve_login_attempt("password:" + row["username"], client_ip)
        if not password_matches(old_password, row["password_hash"]):
            raise HTTPException(400, "Current password is incorrect")
        if hmac.compare_digest(old_password.encode("utf-8"), new_password.encode("utf-8")):
            raise HTTPException(400, "Choose a different new password")
        encoded = password_hash(new_password)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            latest = conn.execute("SELECT password_hash,active FROM auth_users WHERE id=?", (user_id,)).fetchone()
            if not latest or not latest["active"] or latest["password_hash"] != row["password_hash"]:
                raise HTTPException(409, "Account changed; sign in again before changing its password")
            conn.execute("UPDATE auth_users SET password_hash=?,revision=revision+1 WHERE id=?", (encoded, user_id))
            conn.execute("DELETE FROM auth_sessions WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM auth_attempts WHERE bucket=?", (_token_hash("user:password:" + row["username"]),))
        return self.new_session(user_id, expected_password_hash=encoded)


@lru_cache(maxsize=8)
def _cached_store(path):
    return AuthStore(path)


def get_auth_store():
    default = Path(__file__).resolve().parents[1] / "data" / "auth.sqlite3"
    return _cached_store(str(Path(os.environ.get("BLOCKMED_AUTH_DB_PATH", default)).resolve()))


def _state(enabled, store, session=None):
    if not enabled:
        return {"authenticated": True, "setup_required": False, "auth_enabled": False,
                "user": DEV_PRINCIPAL, "csrf_token": None, "expires_at": None}
    return {"authenticated": session is not None, "setup_required": store.needs_setup(), "auth_enabled": True,
            "user": session["user"] if session else None, "csrf_token": session["csrf_token"] if session else None,
            "expires_at": session["expires_at"] if session else None}


def request_principal(request):
    principal = getattr(request.state, "principal", None)
    if principal is not None:
        return principal
    if not auth_enabled():
        return dict(DEV_PRINCIPAL)
    raise HTTPException(401, "Authentication required")


def require_roles(request, *roles):
    principal = request_principal(request)
    if principal["role"] not in roles:
        raise HTTPException(403, "This account role cannot perform that action")
    return principal


class AuthenticationMiddleware:
    def __init__(self, app, store=None, enabled=None):
        self.app, self.store, self.enabled = app, store, enabled

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/") or scope["method"] == "OPTIONS":
            return await self.app(scope, receive, send)
        enabled = auth_enabled() if self.enabled is None else self.enabled
        state = scope.setdefault("state", {})
        state["auth_enabled"] = enabled
        if not enabled:
            state["principal"] = dict(DEV_PRINCIPAL)
            return await self.app(scope, receive, send)
        request = Request(scope, receive=receive)
        try:
            check_request_origin(request)
            public = {"/api/health", "/api/auth/session", "/api/auth/setup", "/api/auth/login"}
            is_machine_fed = scope["method"] == "POST" and (
                scope["path"] == "/api/federation/nodes/register"
                or bool(re.fullmatch(r"/api/federation/nodes/[A-Za-z0-9._-]+/heartbeat", scope["path"]))
            )
            if scope["path"] not in public and not is_machine_fed:
                store = self.store or get_auth_store()
                session = store.session(request.cookies.get(SESSION_COOKIE))
                if session is None:
                    raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Session"})
                principal = {**session["user"], "authenticated": True}
                state["principal"] = principal
                if scope["method"] not in {"GET", "HEAD"}:
                    token = request.headers.get("x-csrf-token", "")
                    if not token or not hmac.compare_digest(token.encode("utf-8"), session["csrf_token"].encode("utf-8")):
                        raise HTTPException(403, "Missing or invalid CSRF token")
                path = scope["path"]
                role = principal["role"]
                if path in {"/api/audit-export", "/api/annotations/export", "/api/reset"} or path.startswith("/api/daemon/"):
                    require_roles(request, "admin")
                elif path.startswith("/api/annotations") and scope["method"] == "DELETE":
                    require_roles(request, "admin")
                elif scope["method"] not in {"GET", "HEAD"} and path not in {"/api/auth/logout", "/api/auth/password"}:
                    allowed = {"admin", "researcher"} if path == "/api/simulate-step" else {"admin", "researcher", "reviewer"}
                    if role not in allowed:
                        raise HTTPException(403, "This account role cannot perform that action")
        except HTTPException as error:
            return await JSONResponse({"detail": error.detail}, status_code=error.status_code,
                                      headers={**(error.headers or {}), "Cache-Control": "no-store"})(scope, receive, send)

        async def private_send(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": list(message.get("headers", [])) +
                           [(b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff")]}
            await send(message)
        await self.app(scope, receive, private_send)


def create_auth_router(store=None, enabled=None):
    router = APIRouter(prefix="/api/auth", tags=["Local account authentication"])

    def active():
        return auth_enabled() if enabled is None else enabled

    def db():
        return store or get_auth_store()

    def response_session(request, response, token, session):
        response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                            secure=request.url.scheme == "https", samesite="strict", path="/")
        response.headers["Cache-Control"] = "no-store"
        return _state(True, db(), session)

    @router.get("/session")
    def current_session(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        if not active():
            return _state(False, None)
        return _state(True, db(), db().session(request.cookies.get(SESSION_COOKIE)))

    @router.post("/setup", status_code=201)
    def setup(body: Credentials, request: Request, response: Response):
        if not active():
            raise HTTPException(409, "Authentication is explicitly disabled")
        check_request_origin(request, require_origin=True)
        if not request.client or not _loopback(request.client.host):
            raise HTTPException(403, "Initial administrator setup is allowed only from the local machine")
        user = db().create_user(body.username, body.password, "admin", first_admin=True)
        token, session = db().new_session(user["id"])
        return response_session(request, response, token, session)

    @router.post("/login")
    def login(body: Credentials, request: Request, response: Response):
        if not active():
            raise HTTPException(409, "Authentication is explicitly disabled")
        check_request_origin(request, require_origin=True)
        # Rotate the opaque token on login; invalidate any previous cookie.
        token, session = db().login(body.username, body.password, request.client.host if request.client else "unknown")
        db().logout(request.cookies.get(SESSION_COOKIE))
        return response_session(request, response, token, session)

    @router.post("/logout")
    def logout(request: Request, response: Response):
        if active():
            db().logout(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="strict",
                               secure=request.url.scheme == "https")
        response.headers["Cache-Control"] = "no-store"
        return _state(active(), db() if active() else None)

    @router.post("/password")
    def change_password(body: ChangePassword, request: Request, response: Response):
        principal = require_roles(request, "admin", "reviewer", "researcher", "viewer")
        if not principal.get("authenticated"):
            raise HTTPException(409, "Password changes require enabled account authentication")
        token, session = db().change_password(principal["id"], body.old_password, body.new_password,
                                            request.client.host if request.client else "unknown")
        return response_session(request, response, token, session)

    @router.get("/users")
    def list_users(request: Request):
        require_roles(request, "admin")
        return db().list_users()

    @router.post("/users", status_code=201)
    def create_user(body: CreateUser, request: Request):
        require_roles(request, "admin")
        return db().create_user(
            body.username,
            body.password,
            body.role,
            full_name=body.full_name,
            designation=body.designation,
            phone=body.phone,
            hospital_id=body.hospital_id,
        )

    @router.patch("/users/{user_id}")
    def update_user(user_id: str, body: UpdateUser, request: Request):
        require_roles(request, "admin")
        return db().update_user(user_id, body)

    return router


router = create_auth_router()
