"""Exceções de domínio e sua tradução para respostas HTTP."""
from flask import jsonify
from werkzeug.exceptions import HTTPException

from .logging_json import log_event


class AppError(Exception):
    status = 500
    code = "internal-error"


class InvalidRequest(AppError):
    status = 400
    code = "invalid-request"


class NotFound(AppError):
    status = 404
    code = "not-found"


class SoldOut(AppError):
    status = 409
    code = "sold-out"


class DependencyError(AppError):
    """Uma dependência (AirlinesHub, Exchange ou Fidelity) falhou."""

    status = 500
    code = "dependency-failure"

    def __init__(self, service: str, detail: str = ""):
        super().__init__(f"{service}: {detail}")
        self.service = service
        self.detail = detail


class UpstreamTimeout(AppError):
    status = 504
    code = "upstream-timeout"

    def __init__(self, service: str, outcome_unknown: bool = False):
        super().__init__(f"{service}: prazo da dependência excedido")
        self.service = service
        self.outcome_unknown = outcome_unknown


class InvalidExchangeRate(AppError):
    status = 502
    code = "invalid-exchange-rate"


class DependencyUnavailable(AppError):
    status = 503
    code = "dependency-unavailable"

    def __init__(self, service: str):
        super().__init__(f"{service}: circuito aberto")
        self.service = service


class SaleOutcomeUnknown(AppError):
    status = 503
    code = "sale-outcome-unknown"


class BonusDeliveryError(Exception):
    """Falha na entrega do bônus; retry só é seguro se o POST não chegou ao Fidelity."""

    def __init__(self, retryable: bool):
        super().__init__("falha ao entregar bônus")
        self.retryable = retryable


def register_error_handlers(app):
    @app.errorhandler(AppError)
    def _app_error(exc):
        body = {"error": exc.code}
        if isinstance(exc, DependencyError):
            body["service"] = exc.service
        elif isinstance(exc, (UpstreamTimeout, DependencyUnavailable)):
            body["service"] = exc.service
        elif isinstance(exc, SaleOutcomeUnknown):
            body["outcome"] = "unknown"
        return jsonify(body), exc.status

    @app.errorhandler(HTTPException)
    def _http_error(exc):
        return jsonify({"error": exc.name.lower().replace(" ", "-")}), exc.code

    @app.errorhandler(Exception)
    def _unexpected(exc):
        log_event("erro.inesperado", error=type(exc).__name__, detail=str(exc))
        return jsonify({"error": "internal-error"}), 500
