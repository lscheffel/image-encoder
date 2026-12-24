"""Loopback-only session manager and anti-CSRF / DNS-rebinding security boundary (ADR-011 / W2)."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

SESSION_COOKIE_NAME = "ie_session_id"
SESSION_TOKEN_HEADER = "X-Session-Token"
MUTATING_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})
ALLOWED_BIND_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost"})
_DEV_ORIGIN_RE = re.compile(r"^http://(127\.0\.0\.1|localhost):([1-9][0-9]{0,4})$")
FORBIDDEN_QUERY_PARAMS: frozenset[str] = frozenset(
    {"session_token", "x-session-token", "nonce", "bootstrap_nonce", "token", "sid", "ie_session_id"}
)
BOOTSTRAP_PATH = "/api/v1/session/bootstrap"
BOOTSTRAP_INFO_PATH = "/api/v1/session/bootstrap-info"
NO_STORE_HEADERS: dict[str, str] = {
    "Cache-Control": "no-store, no-cache, must-revalidate",
    "Pragma": "no-cache",
}


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def validate_bind_host(host: str) -> str:
    """Reject wildcard and non-loopback bind addresses (0.0.0.0, ::, LAN IPs, hostnames)."""
    cleaned = host.strip().lower()
    if cleaned not in ALLOWED_BIND_HOSTS:
        raise ValueError(
            f"Refusing non-loopback bind host {host!r}. Only {sorted(ALLOWED_BIND_HOSTS)} are permitted."
        )
    return cleaned


class SessionError(Exception):
    """Typed session authentication error (never includes raw secrets)."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass
class SessionRecord:
    """In-memory session storing SHA-256 hashes only (never raw credentials)."""

    session_id_hash: str
    csrf_token_hash: str
    created_at: float
    last_seen_at: float
    expires_at: float


@dataclass(frozen=True)
class SessionCredentials:
    """Raw credentials returned once upon valid bootstrap exchange."""

    session_id: str
    session_token: str
    expires_in_seconds: int


class SessionManager:
    """Thread-safe loopback session manager with single-use nonce, TTLs, and attempt limit."""

    def __init__(
        self,
        *,
        absolute_ttl_seconds: float = 86400.0,
        idle_ttl_seconds: float = 14400.0,
        max_invalid_bootstrap_attempts: int = 5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if absolute_ttl_seconds <= 0 or idle_ttl_seconds <= 0:
            raise ValueError("Session TTL values must be strictly positive.")
        if max_invalid_bootstrap_attempts < 1:
            raise ValueError("max_invalid_bootstrap_attempts must be >= 1.")

        self._lock = threading.Lock()
        self._absolute_ttl = float(absolute_ttl_seconds)
        self._idle_ttl = float(idle_ttl_seconds)
        self._max_invalid_attempts = max_invalid_bootstrap_attempts
        self._clock = clock

        self._invalid_attempts = 0
        self._nonce_used = False
        self._bootstrap_nonce_raw = secrets.token_urlsafe(32)
        self._bootstrap_nonce_hash = _sha256_hex(self._bootstrap_nonce_raw)
        self._sessions: dict[str, SessionRecord] = {}

    @property
    def absolute_ttl_seconds(self) -> float:
        return self._absolute_ttl

    @property
    def idle_ttl_seconds(self) -> float:
        return self._idle_ttl

    def get_bootstrap_nonce_for_launch(self) -> str:
        """Return the single-use startup nonce for controlled local launch (never log it)."""
        return self._bootstrap_nonce_raw

    def peek_bootstrap_nonce(self) -> str:
        """Return the active single-use nonce for same-origin browser bootstrap delivery."""
        with self._lock:
            if self._invalid_attempts >= self._max_invalid_attempts:
                raise SessionError(
                    429,
                    "bootstrap_locked",
                    "Maximum invalid bootstrap attempts exceeded for this server startup.",
                )
            if self._nonce_used or not self._bootstrap_nonce_raw:
                raise SessionError(403, "nonce_already_used", "Bootstrap nonce has already been used.")
            return self._bootstrap_nonce_raw

    def _is_expired(self, rec: SessionRecord, now: float) -> bool:
        return now >= rec.expires_at or (now - rec.last_seen_at) >= self._idle_ttl

    def _prune_expired_locked(self, now: float) -> None:
        expired = [k for k, r in self._sessions.items() if self._is_expired(r, now)]
        for k in expired:
            self._sessions.pop(k, None)

    def exchange_bootstrap_nonce(self, provided_nonce: str | None) -> SessionCredentials:
        """Exchange the single-use bootstrap nonce for distinct cookie + CSRF credentials."""
        now = float(self._clock())
        with self._lock:
            self._prune_expired_locked(now)
            if self._invalid_attempts >= self._max_invalid_attempts:
                raise SessionError(
                    429,
                    "bootstrap_locked",
                    "Maximum invalid bootstrap attempts exceeded for this server startup.",
                )
            if not provided_nonce or not isinstance(provided_nonce, str):
                self._invalid_attempts += 1
                raise SessionError(403, "invalid_nonce", "Invalid or missing bootstrap nonce.")
            if self._nonce_used:
                self._invalid_attempts += 1
                raise SessionError(403, "nonce_already_used", "Bootstrap nonce has already been used.")

            provided_hash = _sha256_hex(provided_nonce)
            if not hmac.compare_digest(provided_hash, self._bootstrap_nonce_hash):
                self._invalid_attempts += 1
                raise SessionError(403, "invalid_nonce", "Invalid or missing bootstrap nonce.")

            self._nonce_used = True
            self._bootstrap_nonce_raw = ""
            sid = secrets.token_urlsafe(32)
            csrf = secrets.token_urlsafe(32)
            # Guarantee distinct CSPRNG values for cookie vs CSRF header.
            while hmac.compare_digest(sid, csrf):
                csrf = secrets.token_urlsafe(32)

            sid_hash = _sha256_hex(sid)
            csrf_hash = _sha256_hex(csrf)
            rec = SessionRecord(
                session_id_hash=sid_hash,
                csrf_token_hash=csrf_hash,
                created_at=now,
                last_seen_at=now,
                expires_at=now + self._absolute_ttl,
            )
            self._sessions[sid_hash] = rec
            return SessionCredentials(
                session_id=sid,
                session_token=csrf,
                expires_in_seconds=int(self._absolute_ttl),
            )

    def validate_session(self, raw_session_id: str | None, *, touch: bool = True) -> SessionRecord:
        """Validate session cookie hash and enforce both absolute and idle TTLs."""
        if not raw_session_id:
            raise SessionError(401, "missing_session", "Authentication session cookie is required.")
        sid_hash = _sha256_hex(raw_session_id)
        now = float(self._clock())
        with self._lock:
            rec = self._sessions.get(sid_hash)
            if rec is None:
                raise SessionError(401, "invalid_session", "Session is invalid or has been revoked.")
            if self._is_expired(rec, now):
                self._sessions.pop(sid_hash, None)
                raise SessionError(401, "session_expired", "Session has expired.")
            if touch:
                rec.last_seen_at = now
            return rec

    def validate_csrf(self, record: SessionRecord, raw_token: str | None) -> None:
        """Validate ``X-Session-Token`` header hash against the active session record."""
        if not raw_token:
            raise SessionError(403, "missing_csrf_token", f"Header {SESSION_TOKEN_HEADER} is required.")
        received_hash = _sha256_hex(raw_token)
        if not hmac.compare_digest(received_hash, record.csrf_token_hash):
            raise SessionError(403, "invalid_csrf_token", "Invalid session CSRF token.")

    def revoke_session(self, raw_session_id: str | None) -> None:
        if not raw_session_id:
            return
        sid_hash = _sha256_hex(raw_session_id)
        with self._lock:
            self._sessions.pop(sid_hash, None)


def validate_dev_origin(origin: str) -> str:
    """Validate an explicit opt-in loopback-only development Origin (no wildcards/LAN/paths)."""
    cleaned = origin.strip()
    m = _DEV_ORIGIN_RE.match(cleaned)
    if m is None:
        raise ValueError(
            f"Refusing invalid dev origin {origin!r}. Expected exact http://127.0.0.1:<port> "
            "or http://localhost:<port>."
        )
    port = int(m.group(2))
    if port < 1 or port > 65535:
        raise ValueError(f"Invalid port in dev origin {origin!r}.")
    return cleaned


def build_allowed_hosts_and_origins(
    bound_host: str,
    bound_port: int,
    *,
    dev_allowed_origins: Sequence[str] = (),
) -> tuple[frozenset[str], frozenset[str]]:
    """Build exact Host and Origin allowlists for a loopback-bound server."""
    validate_bind_host(bound_host)
    if bound_port <= 0 or bound_port > 65535:
        raise ValueError(f"Invalid bound port: {bound_port}")
    hosts = frozenset({f"127.0.0.1:{bound_port}", f"localhost:{bound_port}"})
    origins_set = {f"http://127.0.0.1:{bound_port}", f"http://localhost:{bound_port}"}
    for raw_origin in dev_allowed_origins:
        origins_set.add(validate_dev_origin(raw_origin))
    return hosts, frozenset(origins_set)
