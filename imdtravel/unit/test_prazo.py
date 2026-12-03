"""P1 com chamadas HTTP de verdade: dependências que travam não seguram a compra."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import create_app
from app.config import Config
from conftest import PEDIDO

TRAVA_S = 6
PRAZO_S = 5


def _servidor(lentos: set[str]):
    class Handler(BaseHTTPRequestHandler):
        def _responder(self, corpo, status=200):
            path = self.path.split("?")[0]
            if path in lentos:
                time.sleep(TRAVA_S)
            dados = json.dumps(corpo).encode()
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            if self.path.startswith("/flight"):
                self._responder({"priceUSD": 350.50})
            else:
                self._responder({"rate": 5.5, "asOf": "2026-12-01T10:00:00Z"})

        def do_POST(self):
            if self.path == "/sell":
                self._responder({"transactionId": "TX-P1"}, 201)
            else:
                self._responder({"totalPoints": 350}, 201)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def compra(tmp_path):
    servidores = []

    def _compra(lentos: set[str]):
        server = _servidor(lentos)
        servidores.append(server)
        url = f"http://127.0.0.1:{server.server_port}"
        cfg = Config(port=8080, sales_dir=str(tmp_path), airlineshub_url=url,
                     exchange_url=url, fidelity_url=url, bonus_worker_enabled=False)
        client = create_app(cfg).test_client()
        inicio = time.monotonic()
        r = client.post("/buyTicket", json=PEDIDO)
        return r, time.monotonic() - inicio

    yield _compra
    for server in servidores:
        server.shutdown()
        server.server_close()


def test_p1_flight_travado_compra_responde_no_prazo(compra):
    r, duracao = compra({"/flight"})
    assert duracao < PRAZO_S
    assert r.status_code == 201
    assert r.get_json()["degradations"] == ["flight-catalog"]


def test_p1_todas_as_dependencias_travadas_compra_responde_no_prazo(compra):
    r, duracao = compra({"/flight", "/convert", "/sell", "/bonus"})
    assert duracao < PRAZO_S
    assert r.status_code == 200
    assert r.get_json()["degradations"] == [
        "flight-catalog", "exchange-fallback", "sale-outcome-unknown",
    ]
