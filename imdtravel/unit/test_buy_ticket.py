import sqlite3
import time

import pytest
import requests
from urllib3.exceptions import NameResolutionError

from app.bonus_worker import BonusOutboxWorker
from conftest import EXC, FID, HUB, PEDIDO


def test_compra_ok(client, deps_ok):
    r = client.post("/buyTicket", json=PEDIDO, headers={"X-Correlation-Id": "cid-1"})
    assert r.status_code == 201
    corpo = r.get_json()
    assert set(corpo) == {"transactionId", "flight", "day", "user", "valueUSD",
                          "valueBRL", "rate", "rateAsOf", "bonus", "degraded", "degradations"}
    assert corpo["valueUSD"] == 350.5
    assert corpo["rate"] == 5.5
    assert corpo["valueBRL"] == 1927.75      # 350.50 x 5.50
    assert corpo["bonus"] == 350             # parte inteira do preço
    assert corpo["degraded"] is False
    assert corpo["degradations"] == []
    assert corpo["transactionId"] == "TX-1"
    assert r.headers["X-Correlation-Id"] == "cid-1"


def test_preco_sai_com_o_mesmo_texto_do_airlineshub(client, deps_ok):
    """O testes.sh compara o texto: 350.50 tem de sair 350.50, e não 350.5."""
    r = client.post("/buyTicket", json=PEDIDO)
    assert '"valueUSD":350.50' in r.get_data(as_text=True)


def test_valor_em_reais_arredonda_em_duas_casas(client, deps_ok):
    deps_ok.get(f"{EXC}/convert", json={"rate": 5.4757, "asOf": "2026-12-01T10:00:00Z"})
    corpo = client.post("/buyTicket", json=PEDIDO).get_json()
    assert str(corpo["valueBRL"]) == "1919.23"   # 350.50 x 5.4757 = 1919.232...


def test_as_quatro_chamadas_na_ordem_com_o_mesmo_cid(client, deps_ok):
    client.post("/buyTicket", json=PEDIDO, headers={"X-Correlation-Id": "cid-2"})
    historico = [(h.method, h.path) for h in deps_ok.request_history]
    assert historico == [("GET", "/flight"), ("GET", "/convert"),
                         ("POST", "/sell"), ("POST", "/bonus")]
    assert all(h.headers["X-Correlation-Id"] == "cid-2" for h in deps_ok.request_history)


def test_bonus_enviado_ao_fidelity(client, deps_ok):
    client.post("/buyTicket", json=PEDIDO)
    bonus = [h for h in deps_ok.request_history if h.path == "/bonus"][0]
    assert bonus.json() == {"user": "ana", "bonus": 350}


def test_todas_as_chamadas_tem_timeout_limitado(client, deps_ok):
    client.post("/buyTicket", json=PEDIDO)
    assert all(isinstance(h.timeout, tuple) and len(h.timeout) == 2
               for h in deps_ok.request_history)


def test_leitura_do_sell_usa_quase_todo_o_limite(client, deps_ok, app):
    client.post("/buyTicket", json=PEDIDO)
    sell = next(h for h in deps_ok.request_history if h.path == "/sell")
    connect, read = sell.timeout
    assert connect <= 0.2
    assert connect + read == pytest.approx(app.extensions["deps"].config.sell_timeout_ms / 1000)


def test_cid_gerado_quando_ausente(client, deps_ok):
    r = client.post("/buyTicket", json=PEDIDO)
    cid = r.headers["X-Correlation-Id"]
    assert cid
    assert client.get("/sales").get_json()[0]["correlationId"] == cid


def test_status_informa_circuitos_e_outbox(client):
    response = client.get("/status")
    assert response.status_code == 200
    assert response.get_json() == {
        "status": "ok",
        "dependencies": {
            "flight": "closed",
            "convert": "closed",
            "sell": "closed",
            "bonus": "closed",
        },
        "bonusOutbox": {"pending": 0, "uncertain": 0, "delivered": 0},
    }


def test_compra_gravada_em_sales(client, deps_ok):
    client.post("/buyTicket", json=PEDIDO, headers={"X-Correlation-Id": "cid-3"})
    linhas = client.get("/sales").get_json()
    assert len(linhas) == 1
    linha = linhas[0]
    assert linha["correlationId"] == "cid-3"
    assert linha["transactionId"] == "TX-1"
    assert (linha["flight"], linha["day"], linha["user"]) == ("IMD100", "2026-12-01", "ana")
    assert linha["valueUSD"] == 350.5 and linha["valueBRL"] == 1927.75 and linha["ts"]
    assert linha["status"] == "confirmed"


@pytest.mark.parametrize("corpo", [
    {"flight": "IMD100", "user": "ana"},                       # sem day
    {"flight": "IMD100", "day": "2026-12-01", "user": ""},     # user vazio
    {"flight": "IMD100", "day": "2026-12-01", "user": "   "},  # user só com espaços
    {"flight": 10, "day": "2026-12-01", "user": "ana"},        # tipo errado
    ["não", "é", "objeto"],
])
def test_pedido_invalido_400(client, deps_ok, corpo):
    r = client.post("/buyTicket", json=corpo)
    assert r.status_code == 400
    assert r.get_json() == {"error": "invalid-request"}
    assert deps_ok.call_count == 0               # nada foi chamado
    assert client.get("/sales").get_json() == []


def test_json_malformado_400(client, deps_ok):
    r = client.post("/buyTicket", data="{malformado", content_type="application/json")
    assert r.status_code == 400
    assert deps_ok.call_count == 0


def test_voo_inexistente_404(client, deps_ok):
    deps_ok.get(f"{HUB}/flight", status_code=404, json={"error": "not-found"})
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 404
    assert r.get_json() == {"error": "not-found"}
    assert not any(h.path == "/sell" for h in deps_ok.request_history)


def test_esgotado_409_sem_bonus(client, deps_ok):
    deps_ok.post(f"{HUB}/sell", status_code=409, json={"error": "sold-out"})
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 409
    assert r.get_json() == {"error": "sold-out"}
    assert not any(h.path == "/bonus" for h in deps_ok.request_history)
    assert client.get("/sales").get_json() == []


def test_fidelity_com_erro_nao_derruba_a_compra(client, deps_ok):
    deps_ok.post(f"{FID}/bonus", status_code=500)
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201
    assert "bonus-outcome-unknown" in r.get_json()["degradations"]
    assert len(client.get("/sales").get_json()) == 1


def test_exchange_fora_do_ar_usa_fallback_valido(client, deps_ok):
    deps_ok.get(f"{EXC}/convert", exc=requests.ConnectionError("recusada"))
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201
    assert r.get_json()["rate"] == 5.5
    assert "exchange-fallback" in r.get_json()["degradations"]
    assert any(h.path == "/sell" for h in deps_ok.request_history)


def test_resposta_que_nao_e_json_usa_fallback_valido(client, deps_ok):
    deps_ok.get(f"{EXC}/convert", text="<html>erro</html>")
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201
    assert "exchange-fallback" in r.get_json()["degradations"]


def test_taxa_invalida_nao_chega_a_venda(client, deps_ok):
    deps_ok.get(f"{EXC}/convert", json={"rate": "NaN", "asOf": "2026-12-01T10:00:00Z"})
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201
    assert r.get_json()["rate"] == 5.5
    assert "exchange-fallback" in r.get_json()["degradations"]
    assert client.get("/sales").get_json()[0]["valueBRL"] == 1927.75


def test_cache_de_voo_e_usado_depois_de_timeout(client, deps_ok, app):
    store = app.extensions["store"]
    store.cache_put("flight:IMD100:2026-12-01", {"priceUSD": 350.50})
    deps_ok.get(f"{HUB}/flight", exc=requests.Timeout("lento"))
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201
    assert "flight-cache" in r.get_json()["degradations"]


def test_catalogo_permite_compra_de_voo_lento_sem_cache_previo(client, deps_ok):
    deps_ok.get(f"{HUB}/flight", exc=requests.Timeout("lento"))
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201
    assert r.get_json()["valueUSD"] == 350.5
    assert "flight-catalog" in r.get_json()["degradations"]


def test_sell_sem_resposta_nao_e_repetido_e_nao_confirma_venda(client, deps_ok):
    deps_ok.post(f"{HUB}/sell", exc=requests.Timeout("resposta omitida"))
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 200
    corpo = r.get_json()
    assert corpo["outcome"] == "unknown"
    assert corpo["transactionId"] is None
    assert corpo["degraded"] is True
    assert corpo["degradations"] == ["sale-outcome-unknown"]
    assert sum(h.path == "/sell" for h in deps_ok.request_history) == 1
    assert not any(h.path == "/bonus" for h in deps_ok.request_history)
    linhas = client.get("/sales").get_json()
    assert len(linhas) == 1
    assert linhas[0]["status"] == "unknown"
    assert linhas[0]["transactionId"] is None
    assert linhas[0]["correlationId"] == r.headers["X-Correlation-Id"]


def test_banco_antigo_ganha_coluna_status(tmp_path):
    from app.storage import SalesStore
    with sqlite3.connect(tmp_path / "sales.db") as conn:
        conn.execute(
            """CREATE TABLE sales (id INTEGER PRIMARY KEY AUTOINCREMENT,
               correlation_id TEXT NOT NULL, transaction_id TEXT NOT NULL,
               flight TEXT NOT NULL, day TEXT NOT NULL, user TEXT NOT NULL,
               value_usd REAL NOT NULL, value_brl REAL NOT NULL, ts TEXT NOT NULL)"""
        )
        conn.execute("INSERT INTO sales VALUES (1,'c','TX','IMD100','2026-12-01','ana',1,5,'t')")
    store = SalesStore(str(tmp_path))
    store.init()
    store.record_unknown_sale("c2", "IMD100", "2026-12-01", "ana", 1, 5, "t")
    assert [(v["transactionId"], v["status"]) for v in store.list_sales()] == [
        ("TX", "confirmed"), (None, "unknown"),
    ]


@pytest.mark.parametrize("status", [500, 502])
def test_sell_com_erro_do_hub_tambem_e_incerto(client, deps_ok, status):
    deps_ok.post(f"{HUB}/sell", status_code=status, json={"error": "x"})
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 200
    assert r.get_json()["outcome"] == "unknown"


def test_circuito_aberto_interrompe_chamadas_repetidas(app, deps_ok):
    deps_ok.get(f"{HUB}/flight", exc=requests.ConnectionError("indisponível"))
    deps = app.extensions["deps"]
    for _ in range(4):
        flight = deps.get_flight(
            PEDIDO["flight"], PEDIDO["day"], "cid-circuit", time.monotonic() + 5,
        )
        assert flight["_degradation"] == "flight-catalog"
    assert sum(h.path == "/flight" for h in deps_ok.request_history) == 3


def test_bonus_pendente_e_entregue_depois_da_recuperacao(client, deps_ok, app, monkeypatch):
    original_request = requests.request
    recusada = True

    def request_com_fidelity_indisponivel(method, url, *args, **kwargs):
        nonlocal recusada
        if url == f"{FID}/bonus" and recusada:
            recusada = False
            raise requests.ConnectionError("Connection refused")
        return original_request(method, url, *args, **kwargs)

    monkeypatch.setattr("app.clients.requests.request", request_com_fidelity_indisponivel)
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201
    assert "bonus-pending" in r.get_json()["degradations"]
    assert client.get("/status").get_json()["status"] == "degraded"

    worker = BonusOutboxWorker(
        app.extensions["store"], app.extensions["deps"], app.config["IMD"],
    )
    worker.start()
    try:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with sqlite3.connect(app.extensions["store"].path) as conn:
                status = conn.execute(
                    "SELECT status FROM bonus_outbox WHERE transaction_id = 'TX-1'"
                ).fetchone()[0]
            if status == "delivered":
                break
            time.sleep(0.05)
    finally:
        worker.stop()
    assert status == "delivered"
    assert sum(h.path == "/bonus" for h in deps_ok.request_history) == 1


def test_nenhuma_retentativa(client, deps_ok):
    deps_ok.post(f"{FID}/bonus", status_code=500)
    assert client.post("/buyTicket", json=PEDIDO).status_code == 201
    assert sum(1 for h in deps_ok.request_history if h.path == "/bonus") == 1


@pytest.mark.parametrize("erro", [
    requests.ConnectionError("Connection refused"),
    requests.ConnectionError(NameResolutionError("airlineshub", None, "Failed to resolve")),
])
def test_sell_que_nao_saiu_daqui_nao_e_incerto(client, deps_ok, erro):
    deps_ok.post(f"{HUB}/sell", exc=erro)
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 503
    assert r.get_json() == {"error": "dependency-unavailable", "service": "airlineshub"}
    assert client.get("/sales").get_json() == []


def test_disjuntor_volta_sozinho_quando_a_dependencia_se_recupera(client, deps_ok, app):
    deps = app.extensions["deps"]
    deps.breakers["flight"].open_seconds = 0.1
    ids = iter(range(100))
    deps_ok.post(f"{HUB}/sell", status_code=201,
                 json=lambda req, ctx: {"transactionId": f"TX-{next(ids)}"})
    deps_ok.get(f"{HUB}/flight", exc=requests.ConnectionError("indisponível"))

    for _ in range(3):
        r = client.post("/buyTicket", json=PEDIDO)
        assert r.status_code == 201
        assert r.get_json()["degradations"] == ["flight-catalog"]
    assert deps.circuit_status()["flight"] == "open"

    chamadas = sum(h.path == "/flight" for h in deps_ok.request_history)
    inicio = time.monotonic()
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201 and time.monotonic() - inicio < 1
    assert sum(h.path == "/flight" for h in deps_ok.request_history) == chamadas

    deps_ok.get(f"{HUB}/flight", json={"priceUSD": 350.50})
    time.sleep(0.15)
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201
    assert r.get_json()["degraded"] is False
    assert deps.circuit_status()["flight"] == "closed"


def test_sell_com_conexao_derrubada_depois_de_enviar_e_incerto(client, deps_ok):
    deps_ok.post(f"{HUB}/sell", exc=requests.ConnectionError("Connection reset by peer"))
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 200
    assert r.get_json()["outcome"] == "unknown"


@pytest.mark.parametrize("erro", [
    requests.ConnectionError("Connection refused"),
    requests.ConnectionError("Connection aborted: RemoteDisconnected"),
])
def test_crash_do_fidelity_deixa_o_bonus_pendente(client, deps_ok, erro):
    deps_ok.post(f"{FID}/bonus", exc=erro)
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201
    assert r.get_json()["degradations"] == ["bonus-pending"]
    assert client.get("/status").get_json()["bonusOutbox"]["pending"] == 1


def test_fidelity_sem_resposta_deixa_o_bonus_incerto(client, deps_ok):
    deps_ok.post(f"{FID}/bonus", exc=requests.ReadTimeout("sem resposta"))
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201
    assert r.get_json()["degradations"] == ["bonus-outcome-unknown"]


def test_sell_que_nem_conectou_responde_504_sem_venda(client, deps_ok):
    deps_ok.post(f"{HUB}/sell", exc=requests.ConnectTimeout("sem conexão"))
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 504
    assert client.get("/sales").get_json() == []


def test_banco_ocupado_por_pouco_tempo_nao_perde_a_venda(client, deps_ok, app):
    import os
    import threading
    caminho = os.path.join(app.extensions["store"].directory, "sales.db")
    trava = sqlite3.connect(caminho, check_same_thread=False)
    trava.execute("BEGIN IMMEDIATE")
    threading.Timer(0.5, trava.rollback).start()
    r = client.post("/buyTicket", json=PEDIDO)
    trava.close()
    assert r.status_code == 201
    assert len(client.get("/sales").get_json()) == 1


def test_cache_indisponivel_nao_derruba_a_compra(client, deps_ok, app, monkeypatch):
    def banco_travado(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")
    store = app.extensions["store"]
    original = store._conn
    monkeypatch.setattr(store, "_conn", lambda timeout=2.0: (
        banco_travado() if timeout < 1 else original(timeout)))
    r = client.post("/buyTicket", json=PEDIDO)
    assert r.status_code == 201
    assert len(client.get("/sales").get_json()) == 1
