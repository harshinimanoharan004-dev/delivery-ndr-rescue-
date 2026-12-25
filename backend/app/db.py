import json
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .config import settings
from .brand_config import DEFAULT_BRAND_CONFIG, SEEDED_BRAND_CONFIGS

_lock = threading.RLock()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or settings.DATABASE_PATH
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    with _lock:
        conn = get_conn(db_path)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    awb TEXT NOT NULL,
                    ndr_id TEXT,
                    tms_api_key_hash TEXT,
                    brand TEXT NOT NULL,
                    reason_code TEXT NOT NULL,
                    courier_remark TEXT,
                    attempt_no INTEGER DEFAULT 1,
                    attempted_at TEXT,
                    payment_mode TEXT DEFAULT 'COD',
                    cod_amount REAL DEFAULT 0,
                    customer_name_masked TEXT,
                    customer_phone_masked TEXT,
                    customer_phone_hash TEXT,
                    customer_city TEXT,
                    customer_pincode TEXT,
                    customer_address_masked TEXT,
                    language TEXT DEFAULT 'en',
                    status TEXT DEFAULT 'open',
                    -- open | awaiting_confirmation | resolved | rto | opted_out | closed_abuse | handed_to_ops | human_takeover
                    human_takeover INTEGER DEFAULT 0,
                    opted_out INTEGER DEFAULT 0,
                    reminder_count INTEGER DEFAULT 0,
                    voice_call_triggered INTEGER DEFAULT 0,
                    outcome_action TEXT,
                    outcome_payload_json TEXT,
                    pending_action TEXT,
                    pending_payload_json TEXT,
                    awaiting_pincode_fix INTEGER DEFAULT 0,
                    estimated_cost_inr REAL DEFAULT 0,
                    is_eval INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    resolved_at TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_conversations_awb ON conversations(awb);
                CREATE INDEX IF NOT EXISTS idx_conversations_status ON conversations(status);
                CREATE INDEX IF NOT EXISTS idx_conversations_brand ON conversations(brand);

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    sender TEXT NOT NULL, -- agent | customer | ops | system
                    text TEXT NOT NULL,
                    masked_text TEXT,
                    language TEXT,
                    metadata_json TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id);

                CREATE TABLE IF NOT EXISTS timeline_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    awb TEXT NOT NULL,
                    conversation_id TEXT,
                    event_type TEXT NOT NULL,
                    actor TEXT NOT NULL, -- tms | agent | customer | ops | system
                    summary TEXT NOT NULL,
                    details_json TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_timeline_awb ON timeline_events(awb);

                CREATE TABLE IF NOT EXISTS idempotency_ledger (
                    idempotency_key TEXT PRIMARY KEY,
                    awb TEXT NOT NULL,
                    action TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL, -- pending | succeeded | failed
                    response_json TEXT,
                    attempts INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS brand_configs (
                    brand TEXT PRIMARY KEY,
                    config_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS opt_outs (
                    phone_hash TEXT PRIMARY KEY,
                    awb TEXT,
                    reason TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            now = utc_now_iso()
            for brand, cfg in SEEDED_BRAND_CONFIGS.items():
                conn.execute(
                    """
                    INSERT OR IGNORE INTO brand_configs (brand, config_json, updated_at)
                    VALUES (?, ?, ?)
                    """,
                    (brand, json.dumps(cfg), now),
                )
            conn.commit()
        finally:
            conn.close()


def log_timeline(
    awb: str,
    event_type: str,
    actor: str,
    summary: str,
    conversation_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> None:
    with _lock:
        conn = get_conn(db_path)
        try:
            conn.execute(
                """
                INSERT INTO timeline_events (awb, conversation_id, event_type, actor, summary, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    awb,
                    conversation_id,
                    event_type,
                    actor,
                    summary,
                    json.dumps(details or {}, ensure_ascii=False),
                    utc_now_iso(),
                ),
            )
            conn.commit()
        finally:
            conn.close()


def get_brand_config(brand: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT config_json FROM brand_configs WHERE brand = ?", (brand,)).fetchone()
        if row:
            cfg = dict(DEFAULT_BRAND_CONFIG)
            cfg.update(json.loads(row["config_json"]))
            return cfg
        return dict(DEFAULT_BRAND_CONFIG)
    finally:
        conn.close()


def upsert_brand_config(brand: str, cfg: Dict[str, Any], db_path: Optional[str] = None) -> Dict[str, Any]:
    merged = dict(DEFAULT_BRAND_CONFIG)
    merged.update(cfg)
    with _lock:
        conn = get_conn(db_path)
        try:
            conn.execute(
                """
                INSERT INTO brand_configs (brand, config_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(brand) DO UPDATE SET config_json=excluded.config_json, updated_at=excluded.updated_at
                """,
                (brand, json.dumps(merged), utc_now_iso()),
            )
            conn.commit()
        finally:
            conn.close()
    return merged


def list_brand_configs(db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_conn(db_path)
    try:
        rows = conn.execute("SELECT brand, config_json, updated_at FROM brand_configs ORDER BY brand").fetchall()
        out = []
        for r in rows:
            item = {"brand": r["brand"], "updated_at": r["updated_at"]}
            item.update(json.loads(r["config_json"]))
            out.append(item)
        return out
    finally:
        conn.close()
