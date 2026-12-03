"""Registro local das vendas concluídas (SQLite em um volume nomeado)."""
import os
import sqlite3
import time
from contextlib import closing

import simplejson

from .logging_json import log_event

# Espera pelo lock do SQLite. Venda e outbox não podem se perder: esperam até 2 s.
# O cache é só um atalho: espera pouco e, se o banco estiver ocupado, a compra segue sem ele.
LOCK_TIMEOUT_S = 2.0
CACHE_LOCK_TIMEOUT_S = 0.2


class SalesStore:
    def __init__(self, directory: str):
        self.directory = directory
        self.path = os.path.join(directory, "sales.db")

    def _conn(self, timeout: float = LOCK_TIMEOUT_S) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=timeout)
        conn.row_factory = sqlite3.Row
        return conn

    def init(self) -> None:
        os.makedirs(self.directory, exist_ok=True)
        with closing(self._conn()) as conn, conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS sales (
                       id             INTEGER PRIMARY KEY AUTOINCREMENT,
                       correlation_id TEXT NOT NULL,
                       transaction_id TEXT,
                       flight         TEXT NOT NULL,
                       day            TEXT NOT NULL,
                       user           TEXT NOT NULL,
                       value_usd      REAL NOT NULL,
                       value_brl      REAL NOT NULL,
                       ts             TEXT NOT NULL,
                       status         TEXT NOT NULL DEFAULT 'confirmed'
                   )"""
            )
            self._migrate_sales_status(conn)
            conn.execute(
                """CREATE TABLE IF NOT EXISTS dependency_cache (
                       cache_key  TEXT PRIMARY KEY,
                       payload    TEXT NOT NULL,
                       updated_at REAL NOT NULL
                   )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS bonus_outbox (
                       transaction_id TEXT PRIMARY KEY,
                       correlation_id TEXT NOT NULL,
                       user           TEXT NOT NULL,
                       bonus          INTEGER NOT NULL,
                       status         TEXT NOT NULL DEFAULT 'pending',
                       attempts       INTEGER NOT NULL DEFAULT 0,
                       next_attempt_at REAL NOT NULL,
                       last_error     TEXT
                   )"""
            )

    @staticmethod
    def _migrate_sales_status(conn: sqlite3.Connection) -> None:
        """Volume criado antes da coluna status: recria a tabela com transaction_id opcional."""
        colunas = {row["name"] for row in conn.execute("PRAGMA table_info(sales)")}
        if "status" in colunas:
            return
        conn.execute("ALTER TABLE sales RENAME TO sales_old")
        conn.execute(
            """CREATE TABLE sales (
                   id             INTEGER PRIMARY KEY AUTOINCREMENT,
                   correlation_id TEXT NOT NULL,
                   transaction_id TEXT,
                   flight         TEXT NOT NULL,
                   day            TEXT NOT NULL,
                   user           TEXT NOT NULL,
                   value_usd      REAL NOT NULL,
                   value_brl      REAL NOT NULL,
                   ts             TEXT NOT NULL,
                   status         TEXT NOT NULL DEFAULT 'confirmed'
               )"""
        )
        conn.execute(
            """INSERT INTO sales (id, correlation_id, transaction_id, flight, day, user,
                                  value_usd, value_brl, ts)
               SELECT id, correlation_id, transaction_id, flight, day, user,
                      value_usd, value_brl, ts FROM sales_old"""
        )
        conn.execute("DROP TABLE sales_old")

    def record_unknown_sale(self, correlation_id, flight, day, user,
                            value_usd, value_brl, ts) -> None:
        """Compra cujo /sell ficou sem resposta: pode ou não ter consumido assento."""
        with closing(self._conn()) as conn, conn:
            conn.execute(
                """INSERT INTO sales (correlation_id, transaction_id, flight, day, user,
                                      value_usd, value_brl, ts, status)
                   VALUES (?, NULL, ?, ?, ?, ?, ?, ?, 'unknown')""",
                (correlation_id, flight, day, user, value_usd, value_brl, ts),
            )

    def insert_sale(self, correlation_id, transaction_id, flight, day, user,
                    value_usd, value_brl, ts) -> None:
        with closing(self._conn()) as conn, conn:
            conn.execute(
                """INSERT INTO sales (correlation_id, transaction_id, flight, day, user,
                                      value_usd, value_brl, ts)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (correlation_id, transaction_id, flight, day, user, value_usd, value_brl, ts),
            )

    def record_sale_with_bonus(self, correlation_id, transaction_id, flight, day, user,
                               value_usd, value_brl, ts, bonus, retry_at) -> None:
        """Registra a venda e o bônus pendente atomicamente antes do POST ao Fidelity."""
        with closing(self._conn()) as conn, conn:
            conn.execute(
                """INSERT INTO sales (correlation_id, transaction_id, flight, day, user,
                                      value_usd, value_brl, ts)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (correlation_id, transaction_id, flight, day, user, value_usd, value_brl, ts),
            )
            conn.execute(
                """INSERT INTO bonus_outbox
                   (transaction_id, correlation_id, user, bonus, next_attempt_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (transaction_id, correlation_id, user, bonus, retry_at),
            )

    def mark_bonus_delivered(self, transaction_id: str) -> None:
        with closing(self._conn()) as conn, conn:
            conn.execute(
                "UPDATE bonus_outbox SET status = 'delivered', last_error = NULL "
                "WHERE transaction_id = ?",
                (transaction_id,),
            )

    def mark_bonus_uncertain(self, transaction_id: str, detail: str) -> None:
        with closing(self._conn()) as conn, conn:
            conn.execute(
                "UPDATE bonus_outbox SET status = 'uncertain', last_error = ? "
                "WHERE transaction_id = ?",
                (detail, transaction_id),
            )

    def defer_bonus(self, transaction_id: str, next_attempt_at: float, detail: str) -> None:
        with closing(self._conn()) as conn, conn:
            conn.execute(
                """UPDATE bonus_outbox
                   SET attempts = attempts + 1, next_attempt_at = ?, last_error = ?
                   WHERE transaction_id = ? AND status = 'pending'""",
                (next_attempt_at, detail, transaction_id),
            )

    def due_bonuses(self, now: float) -> list[dict]:
        with closing(self._conn()) as conn:
            rows = conn.execute(
                """SELECT transaction_id, correlation_id, user, bonus, attempts
                   FROM bonus_outbox
                   WHERE status = 'pending' AND next_attempt_at <= ?
                   ORDER BY next_attempt_at, transaction_id""",
                (now,),
            ).fetchall()
        return [dict(row) for row in rows]

    def bonus_counts(self) -> dict[str, int]:
        with closing(self._conn()) as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS count FROM bonus_outbox GROUP BY status"
            ).fetchall()
        return {row["status"]: row["count"] for row in rows}

    def cache_put(self, key: str, value: dict) -> None:
        payload = simplejson.dumps(value, use_decimal=True)
        try:
            with closing(self._conn(CACHE_LOCK_TIMEOUT_S)) as conn, conn:
                conn.execute(
                    """INSERT INTO dependency_cache (cache_key, payload, updated_at)
                       VALUES (?, ?, ?)
                       ON CONFLICT(cache_key) DO UPDATE SET
                           payload = excluded.payload, updated_at = excluded.updated_at""",
                    (key, payload, time.time()),
                )
        except sqlite3.Error as exc:
            log_event("cache.ignorado", key=key, operation="put", error=str(exc))

    def cache_get(self, key: str, max_age_sec: int) -> dict | None:
        try:
            with closing(self._conn(CACHE_LOCK_TIMEOUT_S)) as conn:
                row = conn.execute(
                    "SELECT payload, updated_at FROM dependency_cache WHERE cache_key = ?",
                    (key,),
                ).fetchone()
        except sqlite3.Error as exc:
            log_event("cache.ignorado", key=key, operation="get", error=str(exc))
            return None
        if row is None or time.time() - row["updated_at"] > max_age_sec:
            return None
        value = simplejson.loads(row["payload"], use_decimal=True)
        return value if isinstance(value, dict) else None

    def list_sales(self) -> list[dict]:
        with closing(self._conn()) as conn:
            rows = conn.execute("SELECT * FROM sales ORDER BY id").fetchall()
        return [
            {
                "correlationId": r["correlation_id"],
                "transactionId": r["transaction_id"],
                "flight": r["flight"],
                "day": r["day"],
                "user": r["user"],
                "valueUSD": r["value_usd"],
                "valueBRL": r["value_brl"],
                "ts": r["ts"],
                "status": r["status"],
            }
            for r in rows
        ]

    def ping(self) -> None:
        """Verificação real para o /health: o volume é gravável e o banco responde."""
        if not os.access(self.directory, os.W_OK):
            raise RuntimeError(f"diretório {self.directory} não é gravável")
        with closing(self._conn()) as conn:
            conn.execute("SELECT 1 FROM sales LIMIT 1").fetchall()
