"""Configuração do IMDTravel, lida das variáveis de ambiente."""
import os
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation


@dataclass(frozen=True)
class Config:
    port: int
    sales_dir: str
    airlineshub_url: str
    exchange_url: str
    fidelity_url: str
    purchase_deadline_ms: int = 5000
    flight_timeout_ms: int = 1200
    convert_timeout_ms: int = 400
    sell_timeout_ms: int = 1800
    bonus_timeout_ms: int = 400
    connect_timeout_ms: int = 200
    flight_cache_max_age_sec: int = 86400
    exchange_cache_max_age_sec: int = 60
    exchange_fallback_rate: Decimal = Decimal("5.50")
    cb_failure_threshold: int = 3
    cb_open_ms: int = 2000
    bonus_retry_initial_ms: int = 1000
    bonus_retry_max_ms: int = 30000
    bonus_worker_enabled: bool = True
    catalog_flights: tuple[str, ...] = ("IMD100", "IMD200", "IMD300")
    catalog_base_prices: tuple[Decimal, ...] = (
        Decimal("350.50"), Decimal("420.50"), Decimal("510.50"),
    )
    catalog_price_step_per_day: Decimal = Decimal("12.25")
    catalog_start_date: date = date(2026, 12, 1)
    catalog_days: int = 7

    @classmethod
    def from_env(cls) -> "Config":
        def positive_int(name: str, default: int) -> int:
            try:
                value = int(os.environ.get(name, str(default)))
            except ValueError as exc:
                raise ValueError(f"{name} precisa ser um inteiro positivo") from exc
            if value <= 0:
                raise ValueError(f"{name} precisa ser um inteiro positivo")
            return value

        try:
            fallback_rate = Decimal(os.environ.get("EXCHANGE_FALLBACK_RATE", "5.50"))
        except InvalidOperation as exc:
            raise ValueError("EXCHANGE_FALLBACK_RATE precisa ser decimal entre 5 e 6") from exc
        if not fallback_rate.is_finite() or not Decimal("5") <= fallback_rate <= Decimal("6"):
            raise ValueError("EXCHANGE_FALLBACK_RATE precisa estar entre 5 e 6")
        worker_setting = os.environ.get("BONUS_WORKER_ENABLED", "true").lower()
        if worker_setting not in {"true", "false"}:
            raise ValueError("BONUS_WORKER_ENABLED precisa ser true ou false")
        flights = tuple(
            flight.strip() for flight in
            os.environ.get("CATALOG_FLIGHTS", "IMD100,IMD200,IMD300").split(",")
            if flight.strip()
        )
        try:
            base_prices = tuple(
                Decimal(price.strip()) for price in
                os.environ.get("CATALOG_BASE_PRICES", "350.50,420.50,510.50").split(",")
            )
            price_step = Decimal(os.environ.get("CATALOG_PRICE_STEP_PER_DAY", "12.25"))
            start_date = date.fromisoformat(os.environ.get("CATALOG_START_DATE", "2026-12-01"))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("configuração do catálogo CATALOG_* inválida") from exc
        if (not flights or len(flights) != len(base_prices)
                or any(not price.is_finite() or price <= 0 for price in base_prices)
                or not price_step.is_finite() or price_step < 0):
            raise ValueError("CATALOG_FLIGHTS e CATALOG_BASE_PRICES precisam corresponder")

        config = cls(
            port=int(os.environ.get("PORT", "8080")),
            sales_dir=os.environ.get("SALES_DIR", "/data"),
            airlineshub_url=os.environ.get("AIRLINESHUB_URL", "http://airlineshub:8080").rstrip("/"),
            exchange_url=os.environ.get("EXCHANGE_URL", "http://exchange:8080").rstrip("/"),
            fidelity_url=os.environ.get("FIDELITY_URL", "http://fidelity:8080").rstrip("/"),
            purchase_deadline_ms=positive_int("PURCHASE_DEADLINE_MS", 5000),
            flight_timeout_ms=positive_int("FLIGHT_TIMEOUT_MS", 1200),
            convert_timeout_ms=positive_int("CONVERT_TIMEOUT_MS", 400),
            sell_timeout_ms=positive_int("SELL_TIMEOUT_MS", 1800),
            bonus_timeout_ms=positive_int("BONUS_TIMEOUT_MS", 400),
            connect_timeout_ms=positive_int("CONNECT_TIMEOUT_MS", 200),
            flight_cache_max_age_sec=positive_int("FLIGHT_CACHE_MAX_AGE_SEC", 86400),
            exchange_cache_max_age_sec=positive_int("EXCHANGE_CACHE_MAX_AGE_SEC", 60),
            exchange_fallback_rate=fallback_rate,
            cb_failure_threshold=positive_int("CB_FAILURE_THRESHOLD", 3),
            cb_open_ms=positive_int("CB_OPEN_MS", 2000),
            bonus_retry_initial_ms=positive_int("BONUS_RETRY_INITIAL_MS", 1000),
            bonus_retry_max_ms=positive_int("BONUS_RETRY_MAX_MS", 30000),
            bonus_worker_enabled=worker_setting == "true",
            catalog_flights=flights,
            catalog_base_prices=base_prices,
            catalog_price_step_per_day=price_step,
            catalog_start_date=start_date,
            catalog_days=positive_int("CATALOG_DAYS", 7),
        )
        if sum((config.flight_timeout_ms, config.convert_timeout_ms,
                config.sell_timeout_ms, config.bonus_timeout_ms)) > config.purchase_deadline_ms:
            raise ValueError("os timeouts das chamadas não podem exceder PURCHASE_DEADLINE_MS")
        if config.bonus_retry_max_ms < config.bonus_retry_initial_ms:
            raise ValueError("BONUS_RETRY_MAX_MS precisa ser >= BONUS_RETRY_INITIAL_MS")
        if config.bonus_retry_initial_ms < config.bonus_timeout_ms:
            raise ValueError("BONUS_RETRY_INITIAL_MS precisa ser >= BONUS_TIMEOUT_MS")
        return config
