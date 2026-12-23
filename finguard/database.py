from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS merchants (
    merchant_id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
    country TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY, segment TEXT NOT NULL, country TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY, device_type TEXT NOT NULL, first_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    transaction_id TEXT PRIMARY KEY, merchant_id TEXT NOT NULL REFERENCES merchants,
    customer_id TEXT NOT NULL REFERENCES customers, device_id TEXT NOT NULL REFERENCES devices,
    amount REAL NOT NULL, currency TEXT NOT NULL, status TEXT NOT NULL,
    created_at TEXT NOT NULL, payment_method TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS refunds (
    refund_id TEXT PRIMARY KEY, transaction_id TEXT NOT NULL REFERENCES payments,
    amount REAL NOT NULL, created_at TEXT NOT NULL, reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chargebacks (
    chargeback_id TEXT PRIMARY KEY, transaction_id TEXT NOT NULL REFERENCES payments,
    amount REAL NOT NULL, created_at TEXT NOT NULL, reason TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_payments_merchant_date ON payments(merchant_id, created_at);
CREATE INDEX IF NOT EXISTS idx_payments_customer ON payments(customer_id);
CREATE INDEX IF NOT EXISTS idx_payments_device ON payments(device_id);
CREATE INDEX IF NOT EXISTS idx_chargebacks_transaction ON chargebacks(transaction_id);
"""

ALLOWED_COLUMNS = {
    "merchants": {"merchant_id", "name", "category", "country"},
    "customers": {"customer_id", "segment", "country"},
    "devices": {"device_id", "device_type", "first_seen"},
    "payments": {
        "transaction_id", "merchant_id", "customer_id", "device_id", "amount",
        "currency", "status", "created_at", "payment_method",
    },
    "refunds": {"refund_id", "transaction_id", "amount", "created_at", "reason"},
    "chargebacks": {"chargeback_id", "transaction_id", "amount", "created_at", "reason"},
}


def connect(path: str | Path, *, readonly: bool = False, timeout: float = 3.0) -> sqlite3.Connection:
    db_path = Path(path).resolve()
    if readonly:
        connection = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True, timeout=timeout)
        connection.execute("PRAGMA query_only = ON")
    else:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(db_path, timeout=timeout)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize(path: str | Path) -> None:
    with connect(path) as connection:
        connection.executescript(SCHEMA)

