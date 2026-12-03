"""Orquestração da compra com prazo global e registro durável do bônus pendente."""
import time
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from .errors import BonusDeliveryError, SaleOutcomeUnknown


def buy_ticket(deps, store, flight: str, day: str, user: str, cid: str) -> dict:
    config = deps.config
    deadline = time.monotonic() + config.purchase_deadline_ms / 1000
    degradations = []

    voo = deps.get_flight(flight, day, cid, deadline)
    if "_degradation" in voo:
        degradations.append(voo["_degradation"])
    price_usd = Decimal(str(voo["priceUSD"]))

    cambio = deps.get_rate(cid, deadline)
    if "_degradation" in cambio:
        degradations.append(cambio["_degradation"])
    rate = Decimal(str(cambio["rate"]))
    value_brl = (price_usd * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    try:
        venda = deps.sell(flight, day, cid, deadline)
    except SaleOutcomeUnknown:
        degradations.append("sale-outcome-unknown")
        store.record_unknown_sale(
            correlation_id=cid,
            flight=flight,
            day=day,
            user=user,
            value_usd=float(price_usd),
            value_brl=float(value_brl),
            ts=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        )
        return {
            "outcome": "unknown",
            "transactionId": None,
            "flight": flight,
            "day": day,
            "user": user,
            "valueUSD": price_usd,
            "valueBRL": value_brl,
            "rate": rate,
            "rateAsOf": cambio["asOf"],
            "bonus": 0,
            "degraded": True,
            "degradations": degradations,
        }
    bonus = int(price_usd)
    ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    store.record_sale_with_bonus(
        correlation_id=cid,
        transaction_id=venda["transactionId"],
        flight=flight,
        day=day,
        user=user,
        value_usd=float(price_usd),
        value_brl=float(value_brl),
        ts=ts,
        bonus=bonus,
        retry_at=time.time() + config.bonus_retry_initial_ms / 1000,
    )

    try:
        deps.add_bonus(user, bonus, cid, deadline)
        store.mark_bonus_delivered(venda["transactionId"])
    except BonusDeliveryError as exc:
        if exc.retryable:
            degradations.append("bonus-pending")
        else:
            store.mark_bonus_uncertain(venda["transactionId"], str(exc))
            degradations.append("bonus-outcome-unknown")

    return {
        "transactionId": venda["transactionId"],
        "flight": flight,
        "day": day,
        "user": user,
        "valueUSD": price_usd,
        "valueBRL": value_brl,
        "rate": rate,
        "rateAsOf": cambio["asOf"],
        "bonus": bonus,
        "degraded": bool(degradations),
        "degradations": degradations,
    }
