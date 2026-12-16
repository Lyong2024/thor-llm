"""SQLite state for the thor-llm gateway. Schema matches the design, nothing else."""

from __future__ import annotations

import os
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.fernet import Fernet

DEFAULT_DB = "/zeekr_data/thor-llm/state.sqlite"
DEFAULT_SECRET = "/zeekr_data/thor-llm/secret.key"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
  status TEXT NOT NULL DEFAULT 'active',
  last_login_at TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_keys (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  prefix TEXT NOT NULL,
  key_hash TEXT NOT NULL,
  created_at TEXT NOT NULL,
  revoked_at TEXT,
  last_used_at TEXT
);
CREATE TABLE IF NOT EXISTS settings (
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS search_configs (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  provider TEXT NOT NULL,
  api_key_enc TEXT NOT NULL DEFAULT '',
  mcp_url TEXT NOT NULL DEFAULT '',
  tool_name TEXT NOT NULL DEFAULT '',
  active INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (user_id, provider)
);
CREATE TABLE IF NOT EXISTS providers (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  base_url TEXT NOT NULL,
  api_key_enc TEXT NOT NULL DEFAULT '',
  model TEXT NOT NULL DEFAULT '',
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  hash_id TEXT,
  title TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY,
  conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  search_json TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS roles (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  built_in INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS role_permissions (
  role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
  permission TEXT NOT NULL,
  PRIMARY KEY (role_id, permission)
);
CREATE TABLE IF NOT EXISTS user_roles (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role_id INTEGER NOT NULL REFERENCES roles(id),
  PRIMARY KEY (user_id, role_id)
);
CREATE TABLE IF NOT EXISTS config (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS request_log (
  id INTEGER PRIMARY KEY,
  user_id INTEGER,
  key_id INTEGER,
  path TEXT,
  status INTEGER,
  duration_ms INTEGER,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS metrics_samples (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  up INTEGER,
  in_flight INTEGER,
  waiting INTEGER,
  prompt_tokens INTEGER,
  generation_tokens INTEGER,
  decode_tps REAL
);
CREATE TABLE IF NOT EXISTS branding (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  preset TEXT NOT NULL DEFAULT 'deepseek',
  logo_mime TEXT,
  logo_data BLOB,
  icon_mime TEXT,
  icon_data BLOB,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_records (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL DEFAULT 'gguf',
  name TEXT NOT NULL,
  model_path TEXT NOT NULL,
  entry_path TEXT NOT NULL,
  root TEXT NOT NULL DEFAULT '',
  size_bytes INTEGER NOT NULL DEFAULT 0,
  shards INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  last_selected_at TEXT,
  engine TEXT NOT NULL DEFAULT '',
  profile_json TEXT NOT NULL DEFAULT '{}',
  UNIQUE (kind, model_path)
);
CREATE TABLE IF NOT EXISTS model_selection (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  model_id INTEGER REFERENCES model_records(id) ON DELETE SET NULL,
  selected_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_request_log_created ON request_log(created_at);
CREATE INDEX IF NOT EXISTS idx_metrics_samples_ts ON metrics_samples(ts);
CREATE INDEX IF NOT EXISTS idx_conversations_created ON conversations(created_at);
CREATE INDEX IF NOT EXISTS idx_messages_created ON messages(created_at);
CREATE INDEX IF NOT EXISTS idx_api_keys_user ON api_keys(user_id);
CREATE INDEX IF NOT EXISTS idx_model_records_kind ON model_records(kind);
CREATE INDEX IF NOT EXISTS idx_model_records_name ON model_records(name);
"""

def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _ensure_conversation_hash_ids(conn: sqlite3.Connection) -> None:
    columns = _columns(conn, "conversations")
    if "hash_id" not in columns:
        conn.execute("ALTER TABLE conversations ADD COLUMN hash_id TEXT")
    missing = conn.execute(
        "SELECT id FROM conversations WHERE hash_id IS NULL OR hash_id = '' ORDER BY id"
    ).fetchall()
    for row in missing:
        conn.execute(
            "UPDATE conversations SET hash_id = ? WHERE id = ?",
            (str(uuid.uuid4()), row["id"]),
        )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_conversations_hash_id ON conversations(hash_id)"
    )


def _migrate(conn: sqlite3.Connection) -> None:
    _ensure_conversation_hash_ids(conn)
    users = _columns(conn, "users")
    if "status" not in users:
        conn.execute("ALTER TABLE users ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
    if "last_login_at" not in users:
        conn.execute("ALTER TABLE users ADD COLUMN last_login_at TEXT")
    keys = _columns(conn, "api_keys")
    if "last_used_at" not in keys:
        conn.execute("ALTER TABLE api_keys ADD COLUMN last_used_at TEXT")
    log = _columns(conn, "request_log")
    if "key_id" not in log:
        conn.execute("ALTER TABLE request_log ADD COLUMN key_id INTEGER")
    records = _columns(conn, "model_records")
    if "engine" not in records:
        conn.execute("ALTER TABLE model_records ADD COLUMN engine TEXT NOT NULL DEFAULT ''")
    if "profile_json" not in records:
        conn.execute("ALTER TABLE model_records ADD COLUMN profile_json TEXT NOT NULL DEFAULT '{}'")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_request_log_key ON request_log(key_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_users_status ON users(status)")
    conn.execute("UPDATE config SET value = 'Thor LLM' WHERE key = 'site_name' AND value IN ('pico', 'thor-llm')")


DEFAULT_CONFIG = {
    "registration_open": "false",
    "site_name": "Thor LLM",
    "docs_enabled": "true",
    "test_enabled": "true",
    "api_enabled": "true",
}

PERMISSIONS = (
    "chat.use",
    "settings.write",
    "keys.self",
    "search.self",
    "users.read",
    "users.write",
    "roles.manage",
)
ROLE_GRANTS = {
    "admin": PERMISSIONS,
    "user": ("chat.use", "settings.write", "keys.self", "search.self"),
}

SEARCH_PROVIDERS = ("tavily", "brave", "exa", "bocha", "custom")

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None
_conn_path: str | None = None
_fernet: Fernet | None = None
_fernet_path: str | None = None


def db_path() -> str:
    return os.environ.get("THOR_DB", DEFAULT_DB)


def secret_path() -> str:
    return os.environ.get("THOR_SECRET", DEFAULT_SECRET)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _chmod(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def init() -> sqlite3.Connection:
    global _conn, _conn_path
    path = db_path()
    with _lock:
        if _conn is not None and _conn_path == path:
            return _conn
        if _conn is not None:
            _conn.close()
            _conn = None
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA)
        _migrate(conn)
        _seed_roles(conn)
        _seed_config(conn)
        conn.commit()
        _chmod(dest)
        _conn = conn
        _conn_path = path
        return conn


def fernet() -> Fernet:
    global _fernet, _fernet_path
    path = secret_path()
    with _lock:
        if _fernet is not None and _fernet_path == path:
            return _fernet
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            key = Fernet.generate_key()
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
            try:
                fd = os.open(path, flags, 0o600)
            except FileExistsError:
                pass
            else:
                try:
                    os.write(fd, key)
                finally:
                    os.close(fd)
        _chmod(dest)
        _fernet = Fernet(dest.read_bytes().strip())
        _fernet_path = path
        return _fernet


def _seed_roles(conn: sqlite3.Connection) -> None:
    for name, grants in ROLE_GRANTS.items():
        conn.execute(
            "INSERT INTO roles (name, built_in) VALUES (?, 1) ON CONFLICT(name) DO NOTHING",
            (name,),
        )
        role_id = conn.execute("SELECT id FROM roles WHERE name = ?", (name,)).fetchone()["id"]
        for permission in grants:
            conn.execute(
                "INSERT INTO role_permissions (role_id, permission) VALUES (?, ?) ON CONFLICT DO NOTHING",
                (role_id, permission),
            )
    conn.execute(
        """
        INSERT INTO user_roles (user_id, role_id)
        SELECT u.id, r.id FROM users u
        JOIN roles r ON r.name = u.role
        WHERE NOT EXISTS (SELECT 1 FROM user_roles ur WHERE ur.user_id = u.id)
        """
    )


def _seed_config(conn: sqlite3.Connection) -> None:
    for key, value in DEFAULT_CONFIG.items():
        conn.execute(
            "INSERT INTO config (key, value) VALUES (?, ?) ON CONFLICT(key) DO NOTHING",
            (key, value),
        )


def config_get(key: str, default: str | None = None) -> str | None:
    row = one("SELECT value FROM config WHERE key = ?", (key,))
    if row is not None:
        return row["value"]
    if key in DEFAULT_CONFIG:
        return DEFAULT_CONFIG[key]
    return default


def config_bool(key: str, default: bool = False) -> bool:
    value = config_get(key)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def config_set(key: str, value: str | bool) -> None:
    text = ("true" if value else "false") if isinstance(value, bool) else str(value)

    def op(conn: sqlite3.Connection) -> None:
        conn.execute(
            "INSERT INTO config (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, text),
        )

    write(op)


def insert_request_log(
    user_id: int | None,
    key_id: int | None,
    path: str,
    status: int,
    duration_ms: int,
) -> None:
    stamp = now()

    def op(conn: sqlite3.Connection) -> None:
        conn.execute(
            "INSERT INTO request_log "
            "(user_id, key_id, path, status, duration_ms, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, key_id, path, status, duration_ms, stamp),
        )
        if key_id is not None:
            conn.execute(
                "UPDATE api_keys SET last_used_at = ? WHERE id = ?", (stamp, key_id)
            )

    write(op)


def insert_metrics_sample(
    ts: str,
    up: int,
    in_flight: int,
    waiting: int,
    prompt_tokens: int,
    generation_tokens: int,
    decode_tps: float | None,
) -> None:
    def op(conn: sqlite3.Connection) -> None:
        conn.execute(
            "INSERT INTO metrics_samples "
            "(ts, up, in_flight, waiting, prompt_tokens, generation_tokens, decode_tps) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ts, up, in_flight, waiting, prompt_tokens, generation_tokens, decode_tps),
        )

    write(op)


def prune_request_log(days: int = 30) -> int:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

    def op(conn: sqlite3.Connection) -> int:
        cur = conn.execute("DELETE FROM request_log WHERE created_at < ?", (cutoff,))
        return cur.rowcount

    return write(op)


def prune_metrics_samples(hours: int = 48) -> int:
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()

    def op(conn: sqlite3.Connection) -> int:
        cur = conn.execute("DELETE FROM metrics_samples WHERE ts < ?", (cutoff,))
        return cur.rowcount

    return write(op)


def latest_metrics_sample() -> sqlite3.Row | None:
    return one("SELECT * FROM metrics_samples ORDER BY id DESC LIMIT 1")


def metrics_series(hours: int = 2) -> list[dict]:
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    found = rows(
        "SELECT ts, in_flight, prompt_tokens, generation_tokens, decode_tps "
        "FROM metrics_samples WHERE ts >= ? ORDER BY ts",
        (cutoff,),
    )
    return [dict(row) for row in found]


def overview_totals() -> dict:
    row = one(
        """
        SELECT
          (SELECT COUNT(*) FROM users) AS users,
          (SELECT COUNT(*) FROM users WHERE role = 'admin') AS admins,
          (SELECT COUNT(*) FROM conversations) AS conversations,
          (SELECT COUNT(*) FROM messages) AS messages,
          (SELECT COUNT(*) FROM api_keys) AS api_keys,
          (SELECT COUNT(*) FROM api_keys WHERE revoked_at IS NULL) AS active_keys
        """
    )
    return dict(row) if row is not None else {}


def today_counts() -> dict:
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    row = one(
        """
        SELECT
          (SELECT COUNT(*) FROM conversations WHERE created_at >= ?) AS conversations,
          (SELECT COUNT(*) FROM messages WHERE created_at >= ?) AS messages,
          (SELECT COUNT(*) FROM users WHERE created_at >= ?) AS new_users
        """,
        (start.isoformat(), start.isoformat(), start.isoformat()),
    )
    return dict(row) if row is not None else {}


def activity_series(days: int = 14, user_id: int | None = None) -> tuple[dict, dict]:
    start = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    ) - timedelta(days=days - 1)
    cutoff = start.isoformat()
    if user_id is None:
        conv = rows(
            "SELECT date(created_at) AS day, COUNT(*) AS n FROM conversations "
            "WHERE created_at >= ? GROUP BY day",
            (cutoff,),
        )
        msgs = rows(
            "SELECT date(m.created_at) AS day, COUNT(*) AS n FROM messages m "
            "JOIN conversations c ON c.id = m.conversation_id "
            "WHERE m.created_at >= ? GROUP BY day",
            (cutoff,),
        )
    else:
        conv = rows(
            "SELECT date(created_at) AS day, COUNT(*) AS n FROM conversations "
            "WHERE created_at >= ? AND user_id = ? GROUP BY day",
            (cutoff, user_id),
        )
        msgs = rows(
            "SELECT date(m.created_at) AS day, COUNT(*) AS n FROM messages m "
            "JOIN conversations c ON c.id = m.conversation_id "
            "WHERE m.created_at >= ? AND c.user_id = ? GROUP BY day",
            (cutoff, user_id),
        )
    return (
        {row["day"]: row["n"] for row in conv},
        {row["day"]: row["n"] for row in msgs},
    )


def top_users(limit: int = 5) -> list[dict]:
    found = rows(
        """
        SELECT u.id, u.username, u.role,
               COUNT(DISTINCT c.id) AS conversations,
               COUNT(m.id) AS messages
        FROM users u
        LEFT JOIN conversations c ON c.user_id = u.id
        LEFT JOIN messages m ON m.conversation_id = c.id
        GROUP BY u.id
        ORDER BY messages DESC, conversations DESC, u.id
        LIMIT ?
        """,
        (limit,),
    )
    return [dict(row) for row in found]


def recent_users(limit: int = 5) -> list[dict]:
    found = rows(
        "SELECT id, username, role, created_at FROM users "
        "ORDER BY created_at DESC, id DESC LIMIT ?",
        (limit,),
    )
    return [dict(row) for row in found]


def recent_request_log(limit: int = 10) -> list[dict]:
    found = rows(
        """
        SELECT r.id, r.user_id, u.username, r.path, r.status, r.duration_ms, r.created_at
        FROM request_log r
        LEFT JOIN users u ON u.id = r.user_id
        ORDER BY r.id DESC
        LIMIT ?
        """,
        (limit,),
    )
    return [dict(row) for row in found]


def user_totals(user_id: int) -> dict:
    row = one(
        """
        SELECT
          (SELECT COUNT(*) FROM conversations WHERE user_id = ?) AS conversations,
          (SELECT COUNT(*) FROM messages m JOIN conversations c ON c.id = m.conversation_id
             WHERE c.user_id = ?) AS messages,
          (SELECT COUNT(*) FROM api_keys WHERE user_id = ? AND revoked_at IS NULL) AS api_keys
        """,
        (user_id, user_id, user_id),
    )
    return dict(row) if row is not None else {}


def permissions_for(user_id: int) -> set[str]:
    found = rows(
        """
        SELECT rp.permission FROM user_roles ur
        JOIN role_permissions rp ON rp.role_id = ur.role_id
        WHERE ur.user_id = ?
        """,
        (user_id,),
    )
    return {row["permission"] for row in found}


def has_permission(user_id: int, permission: str) -> bool:
    return permission in permissions_for(user_id)


def assign_role(conn: sqlite3.Connection, user_id: int, role_name: str) -> None:
    role = conn.execute("SELECT id, name FROM roles WHERE name = ?", (role_name,)).fetchone()
    if role is None:
        raise ValueError("unknown role")
    conn.execute("DELETE FROM user_roles WHERE user_id = ?", (user_id,))
    conn.execute(
        "INSERT INTO user_roles (user_id, role_id) VALUES (?, ?)",
        (user_id, role["id"]),
    )
    grants = {
        row["permission"]
        for row in conn.execute(
            "SELECT permission FROM role_permissions WHERE role_id = ?",
            (role["id"],),
        )
    }
    account = "admin" if "users.write" in grants else "user"
    conn.execute("UPDATE users SET role = ? WHERE id = ?", (account, user_id))


def encrypt_secret(value: str) -> str:
    if not value:
        return ""
    return fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str:
    if not value:
        return ""
    return fernet().decrypt(value.encode()).decode()


def rows(sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    conn = init()
    with _lock:
        return list(conn.execute(sql, args).fetchall())


def one(sql: str, args: tuple = ()) -> sqlite3.Row | None:
    conn = init()
    with _lock:
        return conn.execute(sql, args).fetchone()


def write(fn):
    conn = init()
    with _lock:
        try:
            result = fn(conn)
            conn.commit()
            return result
        except Exception:
            conn.rollback()
            raise
