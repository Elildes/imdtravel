"""Entrega em segundo plano dos bônus pendentes na outbox SQLite."""
import threading
import time
import sqlite3

from .errors import BonusDeliveryError
from .logging_json import log_event


class BonusOutboxWorker:
    def __init__(self, store, deps, config):
        self.store = store
        self.deps = deps
        self.config = config
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name="bonus-outbox", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.thread.join(timeout=1)

    def _run(self) -> None:
        while not self.stop_event.is_set():
            try:
                due = self.store.due_bonuses(time.time())
            except sqlite3.Error as exc:
                log_event("bonus.outbox.falhou", error=type(exc).__name__, detail=str(exc))
                self.stop_event.wait(1)
                continue
            for item in due:
                try:
                    self.deps.add_bonus(
                        item["user"], item["bonus"], item["correlation_id"],
                        time.monotonic() + self.config.bonus_timeout_ms / 1000,
                    )
                except BonusDeliveryError as exc:
                    try:
                        if not exc.retryable:
                            self.store.mark_bonus_uncertain(item["transaction_id"], str(exc))
                            log_event("bonus.resultado.incerto", cid=item["correlation_id"],
                                      transactionId=item["transaction_id"])
                            continue
                        delay_ms = min(
                            self.config.bonus_retry_initial_ms * (2 ** min(item["attempts"], 30)),
                            self.config.bonus_retry_max_ms,
                        )
                        self.store.defer_bonus(
                            item["transaction_id"], time.time() + delay_ms / 1000, str(exc),
                        )
                        log_event("bonus.retentativa.agendada", cid=item["correlation_id"],
                                  transactionId=item["transaction_id"], delayMs=delay_ms)
                    except sqlite3.Error as db_exc:
                        log_event("bonus.outbox.falhou", cid=item["correlation_id"],
                                  transactionId=item["transaction_id"],
                                  error=type(db_exc).__name__, detail=str(db_exc))
                else:
                    try:
                        self.store.mark_bonus_delivered(item["transaction_id"])
                        log_event("bonus.entregue", cid=item["correlation_id"],
                                  transactionId=item["transaction_id"])
                    except sqlite3.Error as db_exc:
                        log_event("bonus.outbox.falhou", cid=item["correlation_id"],
                                  transactionId=item["transaction_id"],
                                  error=type(db_exc).__name__, detail=str(db_exc))
            self.stop_event.wait(0.25)
