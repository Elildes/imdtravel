"""Circuit breaker simples, independente para cada chamada externa."""
import threading
import time


class CircuitOpen(Exception):
    pass


class CircuitBreaker:
    def __init__(self, failure_threshold: int, open_ms: int):
        self.failure_threshold = failure_threshold
        self.open_seconds = open_ms / 1000
        self.failures = 0
        self.opened_at: float | None = None
        self.probe_in_flight = False
        self.lock = threading.Lock()

    def before_call(self) -> None:
        with self.lock:
            if self.opened_at is None:
                return
            if time.monotonic() - self.opened_at < self.open_seconds:
                raise CircuitOpen()
            if self.probe_in_flight:
                raise CircuitOpen()
            self.probe_in_flight = True

    def succeeded(self) -> None:
        with self.lock:
            self.failures = 0
            self.opened_at = None
            self.probe_in_flight = False

    def failed(self) -> None:
        with self.lock:
            self.probe_in_flight = False
            self.failures += 1
            if self.failures >= self.failure_threshold:
                self.opened_at = time.monotonic()

    def state(self) -> str:
        with self.lock:
            if self.opened_at is None:
                return "closed"
            if time.monotonic() - self.opened_at < self.open_seconds or self.probe_in_flight:
                return "open"
            return "half-open"
