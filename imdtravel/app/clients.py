"""Chamadas HTTP, limites de prazo, circuit breakers e dados de contingência."""
import errno
import time
from collections import deque
from datetime import date
from decimal import Decimal, InvalidOperation

import requests
from urllib3.exceptions import NewConnectionError

from .circuit_breaker import CircuitBreaker, CircuitOpen
from .config import Config
from .errors import (
    BonusDeliveryError,
    DependencyError,
    DependencyUnavailable,
    InvalidExchangeRate,
    NotFound,
    SaleOutcomeUnknown,
    SoldOut,
    UpstreamTimeout,
)
from .logging_json import log_event


class Dependencies:
    def __init__(self, config: Config, store):
        self.config = config
        self.store = store
        self.airlineshub = config.airlineshub_url
        self.exchange = config.exchange_url
        self.fidelity = config.fidelity_url
        self.breakers = {
            name: CircuitBreaker(config.cb_failure_threshold, config.cb_open_ms)
            for name in ("flight", "convert", "sell", "bonus")
        }

    def circuit_status(self) -> dict[str, str]:
        return {name: breaker.state() for name, breaker in self.breakers.items()}

    def _request(self, service: str, method: str, url: str, cid: str,
                 deadline: float, timeout_ms: int, **kwargs):
        remaining_ms = (deadline - time.monotonic()) * 1000
        if remaining_ms <= 0:
            raise UpstreamTimeout(service)
        budget_s = min(timeout_ms, remaining_ms) / 1000
        connect_s = min(self.config.connect_timeout_ms / 1000, budget_s / 2)
        headers = {"X-Correlation-Id": cid}
        inicio = time.perf_counter()
        try:
            resp = requests.request(method, url, headers=headers,
                                    timeout=(connect_s, budget_s - connect_s), **kwargs)
        except requests.Timeout as exc:
            log_event("chamada.falhou", cid=cid, ms=(time.perf_counter() - inicio) * 1000,
                      dependency=service, method=method, url=url, error=type(exc).__name__)
            sent = not isinstance(exc, requests.ConnectTimeout)
            raise UpstreamTimeout(service, outcome_unknown=sent) from exc
        except requests.RequestException as exc:
            log_event("chamada.falhou", cid=cid, ms=(time.perf_counter() - inicio) * 1000,
                      dependency=service, method=method, url=url, error=type(exc).__name__)
            raise DependencyError(service, f"{type(exc).__name__}: {exc}") from exc
        log_event("chamada.saida", cid=cid, ms=(time.perf_counter() - inicio) * 1000,
                  dependency=service, method=method, url=url, status=resp.status_code)
        return resp

    @staticmethod
    def _json(service: str, resp, *campos):
        try:
            corpo = resp.json(parse_float=Decimal)
        except ValueError as exc:
            raise DependencyError(service, "resposta não é JSON") from exc
        if not isinstance(corpo, dict) or any(c not in corpo for c in campos):
            raise DependencyError(service, f"resposta sem os campos esperados {campos}")
        return corpo

    @staticmethod
    def _valid_rate(value) -> Decimal:
        try:
            rate = Decimal(str(value))
        except (InvalidOperation, ValueError) as exc:
            raise InvalidExchangeRate("taxa não numérica") from exc
        if not rate.is_finite() or not Decimal("5.0") <= rate <= Decimal("6.0"):
            raise InvalidExchangeRate("taxa fora do intervalo permitido")
        return rate

    @staticmethod
    def _valid_price(value) -> Decimal:
        try:
            price = Decimal(str(value))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("preço não numérico") from exc
        if not price.is_finite() or price <= 0:
            raise ValueError("preço inválido")
        return price

    @staticmethod
    def _request_never_sent(error: BaseException) -> bool:
        """Conexão recusada ou nome que não resolve: o pedido nunca saiu daqui."""
        pending = deque([error])
        seen = set()
        while pending:
            current = pending.popleft()
            if id(current) in seen:
                continue
            seen.add(id(current))
            if isinstance(current, NewConnectionError):
                return True
            if isinstance(current, OSError) and current.errno == errno.ECONNREFUSED:
                return True
            message = str(current).lower()
            if "connection refused" in message or "actively refused" in message:
                return True
            for nested in (
                getattr(current, "__cause__", None),
                getattr(current, "__context__", None),
                getattr(current, "reason", None),
                *getattr(current, "args", ()),
            ):
                if isinstance(nested, BaseException):
                    pending.append(nested)
        return False

    def _flight_cache_key(self, flight: str, day: str) -> str:
        return f"flight:{flight}:{day}"

    def _configured_flight(self, flight: str, day: str) -> dict | None:
        try:
            day_value = date.fromisoformat(day)
        except ValueError:
            return None
        offset = (day_value - self.config.catalog_start_date).days
        if not 0 <= offset < self.config.catalog_days:
            return None
        try:
            index = self.config.catalog_flights.index(flight)
        except ValueError:
            return None
        price = (self.config.catalog_base_prices[index]
                 + self.config.catalog_price_step_per_day * offset)
        return {"priceUSD": price, "_degradation": "flight-catalog"}

    def get_flight(self, flight: str, day: str, cid: str, deadline: float) -> dict:
        breaker = self.breakers["flight"]
        try:
            breaker.before_call()
            resp = self._request(
                "airlineshub", "GET", f"{self.airlineshub}/flight", cid,
                deadline, self.config.flight_timeout_ms,
                params={"flight": flight, "day": day},
            )
            if resp.status_code == 404:
                breaker.succeeded()
                raise NotFound()
            if resp.status_code != 200:
                raise DependencyError("airlineshub", f"GET /flight devolveu {resp.status_code}")
            corpo = self._json("airlineshub", resp, "priceUSD")
            corpo["priceUSD"] = self._valid_price(corpo["priceUSD"])
            breaker.succeeded()
            self.store.cache_put(self._flight_cache_key(flight, day), corpo)
            return corpo
        except NotFound:
            raise
        except (CircuitOpen, DependencyError, UpstreamTimeout, ValueError) as exc:
            if not isinstance(exc, CircuitOpen):
                breaker.failed()
            cached = self.store.cache_get(
                self._flight_cache_key(flight, day), self.config.flight_cache_max_age_sec,
            )
            if cached is not None:
                cached["_degradation"] = "flight-cache"
                return cached
            configured = self._configured_flight(flight, day)
            if configured is not None:
                return configured
            if isinstance(exc, CircuitOpen):
                raise DependencyUnavailable("airlineshub") from exc
            if isinstance(exc, ValueError):
                raise DependencyError("airlineshub", str(exc)) from exc
            raise

    def get_rate(self, cid: str, deadline: float) -> dict:
        breaker = self.breakers["convert"]
        try:
            breaker.before_call()
            resp = self._request(
                "exchange", "GET", f"{self.exchange}/convert", cid,
                deadline, self.config.convert_timeout_ms,
            )
            if resp.status_code != 200:
                raise DependencyError("exchange", f"GET /convert devolveu {resp.status_code}")
            corpo = self._json("exchange", resp, "rate", "asOf")
            corpo["rate"] = self._valid_rate(corpo["rate"])
            breaker.succeeded()
            self.store.cache_put("exchange:rate", corpo)
            return corpo
        except (CircuitOpen, DependencyError, InvalidExchangeRate, UpstreamTimeout) as exc:
            if not isinstance(exc, CircuitOpen):
                breaker.failed()
            cached = self.store.cache_get(
                "exchange:rate", self.config.exchange_cache_max_age_sec,
            )
            if cached is not None:
                cached["_degradation"] = "exchange-cache"
                return cached
            fallback_rate = self._valid_rate(self.config.exchange_fallback_rate)
            return {
                "rate": fallback_rate,
                "asOf": None,
                "_degradation": "exchange-fallback",
            }

    def sell(self, flight: str, day: str, cid: str, deadline: float) -> dict:
        breaker = self.breakers["sell"]
        try:
            breaker.before_call()
        except CircuitOpen as exc:
            raise DependencyUnavailable("airlineshub") from exc
        try:
            resp = self._request(
                "airlineshub", "POST", f"{self.airlineshub}/sell", cid,
                deadline, self.config.sell_timeout_ms,
                json={"flight": flight, "day": day},
            )
        except UpstreamTimeout as exc:
            breaker.failed()
            if exc.outcome_unknown:
                raise SaleOutcomeUnknown() from exc
            raise
        except DependencyError as exc:
            breaker.failed()
            if self._request_never_sent(exc):
                raise DependencyUnavailable("airlineshub") from exc
            raise SaleOutcomeUnknown() from exc
        if resp.status_code == 409:
            breaker.succeeded()
            raise SoldOut()
        if resp.status_code not in (200, 201):
            breaker.failed()
            raise SaleOutcomeUnknown()
        try:
            result = self._json("airlineshub", resp, "transactionId")
        except DependencyError as exc:
            breaker.failed()
            raise SaleOutcomeUnknown() from exc
        breaker.succeeded()
        return result

    def add_bonus(self, user: str, bonus: int, cid: str, deadline: float) -> dict:
        breaker = self.breakers["bonus"]
        try:
            breaker.before_call()
            resp = self._request(
                "fidelity", "POST", f"{self.fidelity}/bonus", cid,
                deadline, self.config.bonus_timeout_ms,
                json={"user": user, "bonus": bonus},
            )
        except CircuitOpen as exc:
            raise BonusDeliveryError(retryable=True) from exc
        except UpstreamTimeout as exc:
            breaker.failed()
            raise BonusDeliveryError(retryable=not exc.outcome_unknown) from exc
        except DependencyError as exc:
            # Conexão recusada ou cortada: no Crash do Fidelity o bônus nunca é aplicado
            # (FALHAS.md do professor), então reenviar não credita duas vezes.
            breaker.failed()
            raise BonusDeliveryError(retryable=True) from exc
        if resp.status_code not in (200, 201):
            breaker.failed()
            raise BonusDeliveryError(retryable=False)
        try:
            result = self._json("fidelity", resp, "totalPoints")
        except DependencyError as exc:
            breaker.failed()
            raise BonusDeliveryError(retryable=False) from exc
        breaker.succeeded()
        return result
