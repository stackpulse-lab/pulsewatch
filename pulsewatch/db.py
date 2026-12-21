"""SQLite data layer for PulseWatch.

Standard library only. Timestamps are integer Unix seconds (UTC) so that
timeout arithmetic never depends on the process timezone.
"""

from __future__ import annotations

import re
import secrets
import sqlite3
import time
from typing import Any, Dict, Iterable, List, Optional

SCHEMA_VERSION = 2

FREE_MONITOR_LIMIT = 3
PRO_MONITOR_LIMIT = 50

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    email                 TEXT NOT NULL UNIQUE,
    plan                  TEXT NOT NULL DEFAULT 'free' CHECK (plan IN ('free', 'pro')),
    license_email         TEXT,
    license_fingerprint   TEXT,
    license_expires_ts    INTEGER,
    created_ts            INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    created_ts INTEGER NOT NULL,
    UNIQUE (user_id, name)
);

CREATE TABLE IF NOT EXISTS monitors (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    project_id     INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    name           TEXT NOT NULL,
    token          TEXT NOT NULL UNIQUE,
    period_seconds INTEGER NOT NULL,
    grace_seconds  INTEGER NOT NULL,
    status         TEXT NOT NULL DEFAULT 'new'
                   CHECK (status IN ('new', 'up', 'late', 'down', 'paused')),
    alert_state    TEXT NOT NULL DEFAULT 'ok' CHECK (alert_state IN ('ok', 'alerted')),
    paused         INTEGER NOT NULL DEFAULT 0 CHECK (paused IN (0, 1)),
    last_ping_ts   INTEGER,
    last_alert_ts  INTEGER,
    down_since_ts  INTEGER,
    created_ts     INTEGER NOT NULL,
    resumed_ts     INTEGER
);

CREATE INDEX IF NOT EXISTS idx_monitors_user ON monitors(user_id);
CREATE INDEX IF NOT EXISTS idx_monitors_alert ON monitors(paused, alert_state);

CREATE TABLE IF NOT EXISTS pings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    monitor_id  INTEGER NOT NULL REFERENCES monitors(id) ON DELETE CASCADE,
    ts          INTEGER NOT NULL,
    source_ip   TEXT,
    user_agent  TEXT,
    status_code INTEGER NOT NULL DEFAULT 200
);

CREATE INDEX IF NOT EXISTS idx_pings_monitor ON pings(monitor_id, ts DESC);

CREATE TABLE IF NOT EXISTS alerts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    monitor_id    INTEGER NOT NULL REFERENCES monitors(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL CHECK (kind IN ('down', 'recovered')),
    channel       TEXT NOT NULL,
    target_masked TEXT,
    ok            INTEGER NOT NULL CHECK (ok IN (0, 1)),
    error         TEXT,
    created_ts    INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_alerts_monitor ON alerts(monitor_id, created_ts DESC);

CREATE TABLE IF NOT EXISTS sessions (
    token      TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_ts INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS channels (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL CHECK (kind IN ('feishu', 'wecom', 'dingtalk')),
    target_url TEXT NOT NULL,
    secret     TEXT,
    created_ts INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_channels_user ON channels(user_id);
"""

MONITOR_FIELDS = {
    "project_id",
    "name",
    "status",
    "alert_state",
    "paused",
    "last_ping_ts",
    "last_alert_ts",
    "down_since_ts",
    "period_seconds",
    "grace_seconds",
    "resumed_ts",
}


class PulseWatchError(Exception):
    """Base error for PulseWatch."""


class ValidationError(PulseWatchError):
    """Caller supplied an invalid value."""


class NotFoundError(PulseWatchError):
    """Requested record does not exist."""


class MonitorPaused(PulseWatchError):
    """A paused monitor rejected a heartbeat."""


class QuotaExceeded(PulseWatchError):
    """Monitor quota for the account plan is exhausted."""


class LicenseError(PulseWatchError):
    """License key rejected or license secret unavailable."""


def _row(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    return dict(row) if row is not None else None


def _rows(rows: Iterable[sqlite3.Row]) -> List[Dict[str, Any]]:
    return [dict(r) for r in rows]


def effective_plan(user: Dict[str, Any], now: Optional[int] = None) -> str:
    """Return the plan that is actually usable at ``now``."""
    now = int(now if now is not None else time.time())
    expires = user.get("license_expires_ts")
    if user.get("plan") == "pro" and expires is not None and int(expires) > now:
        return "pro"
    return "free"


def monitor_limit(user: Dict[str, Any], now: Optional[int] = None) -> int:
    return PRO_MONITOR_LIMIT if effective_plan(user, now) == "pro" else FREE_MONITOR_LIMIT


class Store:
    """Thin, explicit repository around a SQLite connection."""

    def __init__(self, path: str = ":memory:"):
        self.path = path
        self.conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
            self.conn.execute("PRAGMA busy_timeout = 5000")
        self.init_schema()

    # -- lifecycle -----------------------------------------------------
    def init_schema(self) -> None:
        self.conn.executescript(SCHEMA)
        # Additive migration for databases created before schema v2: keep every
        # existing row and only add the nullable ``resumed_ts`` column.
        columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(monitors)")}
        if "resumed_ts" not in columns:
            self.conn.execute("ALTER TABLE monitors ADD COLUMN resumed_ts INTEGER")
        self.conn.execute(
            "INSERT INTO schema_meta(key, value) VALUES('version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(SCHEMA_VERSION),),
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # -- users ---------------------------------------------------------
    def create_user(self, email: str, now: Optional[int] = None) -> Dict[str, Any]:
        email = (email or "").strip().lower()
        if not _EMAIL_RE.match(email):
            raise ValidationError("a valid email address is required")
        now = int(now if now is not None else time.time())
        try:
            cur = self.conn.execute(
                "INSERT INTO users(email, created_ts) VALUES(?, ?)", (email, now)
            )
        except sqlite3.IntegrityError as exc:
            raise ValidationError("email already registered") from exc
        self.conn.commit()
        return self.get_user(int(cur.lastrowid))

    def get_user(self, user_id: int) -> Dict[str, Any]:
        row = self.conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if row is None:
            raise NotFoundError(f"user {user_id} not found")
        return dict(row)

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        row = self.conn.execute(
            "SELECT * FROM users WHERE email = ?", ((email or "").strip().lower(),)
        ).fetchone()
        return _row(row)

    def activate_license(self, user_id: int, key: str, now: Optional[int] = None) -> Dict[str, Any]:
        """Validate an offline license key and persist the entitlement.

        Only a truncated SHA-256 fingerprint is stored; the key itself is not
        written to the database.
        """
        from . import license as license_mod  # local import avoids cycles

        now = int(now if now is not None else time.time())
        info = license_mod.validate_key(key, now=now)
        if not info.valid:
            raise LicenseError(info.reason or "license key rejected")
        user = self.get_user(user_id)
        license_mod.ensure_email_match(info.email, user["email"])
        self.conn.execute(
            "UPDATE users SET plan = 'pro', license_email = ?, license_fingerprint = ?, "
            "license_expires_ts = ? WHERE id = ?",
            (info.email, license_mod.fingerprint(key), info.expires_ts, int(user_id)),
        )
        self.conn.commit()
        return self.get_user(user_id)

    # -- projects ------------------------------------------------------
    def create_project(self, user_id: int, name: str, now: Optional[int] = None) -> Dict[str, Any]:
        name = (name or "").strip()
        if not name or len(name) > 64:
            raise ValidationError("project name must be 1-64 characters")
        self.get_user(user_id)
        now = int(now if now is not None else time.time())
        try:
            cur = self.conn.execute(
                "INSERT INTO projects(user_id, name, created_ts) VALUES(?, ?, ?)",
                (int(user_id), name, now),
            )
        except sqlite3.IntegrityError as exc:
            raise ValidationError("project already exists for this user") from exc
        self.conn.commit()
        row = self.conn.execute("SELECT * FROM projects WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def list_projects(self, user_id: int) -> List[Dict[str, Any]]:
        return _rows(
            self.conn.execute(
                "SELECT * FROM projects WHERE user_id = ? ORDER BY id", (int(user_id),)
            )
        )

    # -- monitors ------------------------------------------------------
    def count_monitors(self, user_id: int) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS n FROM monitors WHERE user_id = ?", (int(user_id),)
        ).fetchone()
        return int(row["n"])

    def count_active_monitors(self, user_id: int) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS n FROM monitors WHERE user_id = ? AND paused = 0",
            (int(user_id),),
        ).fetchone()
        return int(row["n"])

    def create_monitor(
        self,
        user_id: int,
        name: str,
        period_seconds: int,
        grace_seconds: int,
        project_id: Optional[int] = None,
        token: Optional[str] = None,
        now: Optional[int] = None,
    ) -> Dict[str, Any]:
        user = self.get_user(user_id)
        now = int(now if now is not None else time.time())
        limit = monitor_limit(user, now)
        used = self.count_monitors(user_id)
        if used >= limit:
            raise QuotaExceeded(
                f"monitor quota reached ({used}/{limit}); upgrade to Pro for {PRO_MONITOR_LIMIT} slots"
            )
        if project_id is not None:
            row = self.conn.execute(
                "SELECT user_id FROM projects WHERE id = ?", (int(project_id),)
            ).fetchone()
            if row is None or int(row["user_id"]) != int(user_id):
                raise ValidationError("project does not belong to this user")

        token = token or secrets.token_urlsafe(16)
        for _ in range(5):
            try:
                cur = self.conn.execute(
                    "INSERT INTO monitors(user_id, project_id, name, token, period_seconds, "
                    "grace_seconds, status, alert_state, created_ts) "
                    "VALUES(?, ?, ?, ?, ?, ?, 'new', 'ok', ?)",
                    (int(user_id), project_id, name, token, int(period_seconds),
                     int(grace_seconds), now),
                )
                self.conn.commit()
                return self.get_monitor(int(cur.lastrowid))
            except sqlite3.IntegrityError:
                if token is not None:
                    raise ValidationError("monitor token already exists")
                token = secrets.token_urlsafe(16)
        raise PulseWatchError("could not allocate a unique monitor token")

    _MONITOR_SELECT = (
        "SELECT m.*, p.name AS project_name FROM monitors m "
        "LEFT JOIN projects p ON p.id = m.project_id "
    )

    def get_monitor(self, monitor_id: int) -> Dict[str, Any]:
        row = self.conn.execute(
            self._MONITOR_SELECT + "WHERE m.id = ?", (int(monitor_id),)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"monitor {monitor_id} not found")
        return dict(row)

    def get_monitor_by_token(self, token: str) -> Optional[Dict[str, Any]]:
        row = self.conn.execute(
            self._MONITOR_SELECT + "WHERE m.token = ?", (token,)
        ).fetchone()
        return _row(row)

    def list_monitors(self, user_id: int) -> List[Dict[str, Any]]:
        return _rows(
            self.conn.execute(
                "SELECT m.*, p.name AS project_name FROM monitors m "
                "LEFT JOIN projects p ON p.id = m.project_id "
                "WHERE m.user_id = ? ORDER BY m.id DESC",
                (int(user_id),),
            )
        )

    def list_active_monitors(self) -> List[Dict[str, Any]]:
        return _rows(
            self.conn.execute(
                "SELECT m.*, p.name AS project_name FROM monitors m "
                "LEFT JOIN projects p ON p.id = m.project_id "
                "WHERE m.paused = 0 ORDER BY m.id"
            )
        )

    def update_monitor(self, monitor_id: int, **fields: Any) -> Dict[str, Any]:
        unknown = set(fields) - MONITOR_FIELDS
        if unknown:
            raise ValidationError(f"unknown monitor fields: {sorted(unknown)}")
        if not fields:
            return self.get_monitor(monitor_id)
        assignments = ", ".join(f"{key} = ?" for key in fields)
        values = [fields[key] for key in fields]
        values.append(int(monitor_id))
        self.conn.execute(f"UPDATE monitors SET {assignments} WHERE id = ?", values)
        self.conn.commit()
        return self.get_monitor(monitor_id)

    def pause_monitor(
        self, monitor_id: int, paused: bool = True, now: Optional[int] = None
    ) -> Dict[str, Any]:
        """Pause or resume a monitor.

        Resuming starts a fresh ``period + grace`` window from ``now`` and
        clears any stale alert state, so a monitor paused during maintenance
        never fires an immediate false ``down`` alert on resume.
        """
        monitor = self.get_monitor(monitor_id)
        if bool(monitor["paused"]) == bool(paused):
            return monitor
        if paused:
            return self.update_monitor(monitor_id, paused=1, status="paused")
        now = int(now if now is not None else time.time())
        return self.update_monitor(
            monitor_id,
            paused=0,
            status="new",
            alert_state="ok",
            down_since_ts=None,
            resumed_ts=now,
        )

    def delete_monitor(self, monitor_id: int) -> None:
        self.conn.execute("DELETE FROM monitors WHERE id = ?", (int(monitor_id),))
        self.conn.commit()

    # -- pings / alerts ------------------------------------------------
    def record_ping(
        self,
        monitor_id: int,
        ts: int,
        source_ip: Optional[str] = None,
        user_agent: Optional[str] = None,
        status_code: int = 200,
    ) -> None:
        self.conn.execute(
            "INSERT INTO pings(monitor_id, ts, source_ip, user_agent, status_code) "
            "VALUES(?, ?, ?, ?, ?)",
            (int(monitor_id), int(ts), source_ip, user_agent, int(status_code)),
        )
        self.conn.commit()

    def list_pings(self, monitor_id: int, limit: int = 20) -> List[Dict[str, Any]]:
        return _rows(
            self.conn.execute(
                "SELECT * FROM pings WHERE monitor_id = ? ORDER BY ts DESC LIMIT ?",
                (int(monitor_id), int(limit)),
            )
        )

    def add_alert(
        self,
        monitor_id: int,
        kind: str,
        channel: str,
        ok: bool,
        error: Optional[str] = None,
        target_masked: Optional[str] = None,
        ts: Optional[int] = None,
    ) -> Dict[str, Any]:
        ts = int(ts if ts is not None else time.time())
        cur = self.conn.execute(
            "INSERT INTO alerts(monitor_id, kind, channel, target_masked, ok, error, created_ts) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            (int(monitor_id), kind, channel, target_masked, 1 if ok else 0, error, ts),
        )
        self.conn.commit()
        row = self.conn.execute("SELECT * FROM alerts WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def list_alerts(self, monitor_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        return _rows(
            self.conn.execute(
                "SELECT * FROM alerts WHERE monitor_id = ? ORDER BY created_ts DESC, id DESC LIMIT ?",
                (int(monitor_id), int(limit)),
            )
        )

    # -- sessions ------------------------------------------------------
    def create_session(self, user_id: int, now: Optional[int] = None) -> str:
        self.get_user(user_id)
        now = int(now if now is not None else time.time())
        token = "pwk_" + secrets.token_urlsafe(24)
        self.conn.execute(
            "INSERT INTO sessions(token, user_id, created_ts) VALUES(?, ?, ?)",
            (token, int(user_id), now),
        )
        self.conn.commit()
        return token

    def get_user_by_session(self, token: str) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        row = self.conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?",
            (token.strip(),),
        ).fetchone()
        return _row(row)

    # -- notification channels -----------------------------------------
    def add_channel(
        self,
        user_id: int,
        kind: str,
        target_url: str,
        secret: Optional[str] = None,
        now: Optional[int] = None,
    ) -> Dict[str, Any]:
        self.get_user(user_id)
        if kind not in ("feishu", "wecom", "dingtalk"):
            raise ValidationError("unsupported channel kind")
        now = int(now if now is not None else time.time())
        cur = self.conn.execute(
            "INSERT INTO channels(user_id, kind, target_url, secret, created_ts) VALUES(?, ?, ?, ?, ?)",
            (int(user_id), kind, target_url, secret or None, now),
        )
        self.conn.commit()
        row = self.conn.execute("SELECT * FROM channels WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def list_channels(self, user_id: int) -> List[Dict[str, Any]]:
        return _rows(
            self.conn.execute(
                "SELECT * FROM channels WHERE user_id = ? ORDER BY id DESC",
                (int(user_id),),
            )
        )

    def delete_channel(self, user_id: int, channel_id: int) -> bool:
        cur = self.conn.execute(
            "DELETE FROM channels WHERE id = ? AND user_id = ?",
            (int(channel_id), int(user_id)),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def list_recent_alerts_for_user(self, user_id: int, limit: int = 20) -> List[Dict[str, Any]]:
        return _rows(
            self.conn.execute(
                "SELECT a.*, m.name AS monitor_name FROM alerts a "
                "JOIN monitors m ON m.id = a.monitor_id "
                "WHERE m.user_id = ? ORDER BY a.created_ts DESC, a.id DESC LIMIT ?",
                (int(user_id), int(limit)),
            )
        )
