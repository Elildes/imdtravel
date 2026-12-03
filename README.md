# IMDTravel — Parte 2: tolerância a falhas

Implementação da Parte 2 da especificação: só o IMDTravel muda; AirlinesHub, Exchange e
Fidelity continuam como caixas-pretas, com injeção de falhas nas imagens `parte2`. A tag
`BASELINE` da Parte 1 deve permanecer imutável para comparação.

## Subir e testar

Com Docker Compose v2:

```bash
docker compose up -d --build --wait
docker compose ps
curl http://localhost:8080/health
```

O Compose local constrói o IMDTravel deste repositório. Para executar as imagens publicadas:

```bash
docker compose -f docker-compose.hub.yml up -d --wait
```

As dependências usam `${IMAGE_TAG:-parte2}` nos dois arquivos. `IMDTRAVEL_HOST_PORT` altera
a única porta exposta ao host (padrão `8080`). O volume `sales-data` mantém vendas, cache e
outbox ao remover os containers; `docker compose down -v` também o apaga.

Testes:

```bash
cd imdtravel
uv run pytest -v
cd ..
bash -n testes.sh
docker compose config -q
docker compose -f docker-compose.hub.yml config -q
```

Com o sistema no ar, `./testes.sh` executa os testes funcionais e
`./testes.sh --com-falhas` inclui a indisponibilidade temporária do Fidelity e a entrega
posterior do bônus.

## Contrato de compra

`POST /buyTicket` valida o pedido antes de qualquer chamada e mantém a ordem externa:

1. `GET /flight` no AirlinesHub.
2. `GET /convert` no Exchange.
3. `POST /sell` no AirlinesHub — único passo que consome assento.
4. `POST /bonus` no Fidelity.

O mesmo `X-Correlation-Id` segue nas chamadas e volta na resposta. Valores monetários usam
`Decimal`; `valueBRL` é arredondado a duas casas com `ROUND_HALF_UP`, e o bônus é a parte
inteira de `valueUSD`.

`GET /health` verifica apenas o armazenamento local. `GET /status` informa os estados dos
circuit breakers e as contagens da outbox; indisponibilidade das dependências não torna o
healthcheck de armazenamento falso.

Uma resposta 201 sempre inclui `degraded` e `degradations`; para uma compra normal, são
`false` e `[]`. Os valores possíveis de degradação são:

| Valor | Significado |
|---|---|
| `flight-cache` | Usado preço em cache, dentro de `FLIGHT_CACHE_MAX_AGE_SEC`. |
| `flight-catalog` | Usado preço determinístico calculado do catálogo configurado no Compose. |
| `exchange-cache` | Usada taxa válida em cache, dentro de `EXCHANGE_CACHE_MAX_AGE_SEC`. |
| `exchange-fallback` | Usada a taxa configurada em `EXCHANGE_FALLBACK_RATE`; `rateAsOf` é `null`. |
| `bonus-pending` | Conexão recusada ou circuito aberto antes de o Fidelity receber o POST; outbox fará nova tentativa. |
| `sale-outcome-unknown` | Resposta do `/sell` perdida: não dá para saber se a venda aconteceu. A resposta é 200, com `"outcome":"unknown"` e `transactionId` nulo, e nenhum bônus é enviado. |
| `bonus-outcome-unknown` | O Fidelity pode ter recebido o POST, mas não houve confirmação; a outbox não repete para evitar crédito duplicado. |

Erros de domínio preservados e adicionados:

| HTTP | `error` | Quando |
|---:|---|---|
| 400 | `invalid-request` | Pedido inválido. |
| 404 | `not-found` | Voo ou dia inexistente, confirmado pelo AirlinesHub. |
| 409 | `sold-out` | AirlinesHub confirmou falta de assentos. |
| 500 | `dependency-failure` | Falha de dependência sem fallback seguro. |
| 502 | `invalid-exchange-rate` | Não há taxa válida de contingência. |
| 503 | `dependency-unavailable` | Circuito aberto e sem dado de contingência, ou `/sell` que não chegou a sair (conexão recusada ou nome que não resolve): a venda certamente não aconteceu. |
| 504 | `upstream-timeout` | Prazo excedido antes de uma operação irreversível ser enviada. |

O IMDTravel nunca repete `/sell`. Cada linha de `/sales` tem um `status`:

- `confirmed`: o AirlinesHub confirmou a venda; a resposta foi 201.
- `unknown`: o `/sell` ficou sem resposta (Omissão, tempo limite ou erro 5xx), e não dá para
  saber se o assento foi consumido. A resposta foi 200 com a degradação
  `sale-outcome-unknown`, como pede a P4. A linha fica com `transactionId` nulo, e nenhum
  bônus é enviado.

Esgotado (409) e circuito aberto antes do `/sell` não geram linha.
Depois de uma venda confirmada, venda e bônus pendente são gravados atomicamente no SQLite.
Falha do Fidelity não desfaz nem bloqueia a compra.

## Estratégias e rastreabilidade

| Propriedade | Estratégia e parâmetros | Código e evidência |
|---|---|---|
| **P1 — até 5000 ms** | Deadline monotônico de 5000 ms; limites das chamadas somam 3800 ms e deixam 1200 ms para processamento local. | `app/purchase.py`, `app/clients.py`; cada chamada usa até 200 ms para conectar e o resto do seu limite para ler. `unit/test_prazo.py` usa um servidor HTTP real que trava: com `/flight` travado a compra sai 201 em ~1 s, e com as quatro dependências travadas sai em ~2,8 s. |
| **P2 — sem valores inválidos** | Validar taxa finita dentro de `[5, 6]`; usar cache válido ou fallback `5.50`. | `app/clients.py`; testes para `NaN`, taxa inválida e resultado gravado. |
| **P3 — no máximo um assento** | Uma única tentativa de `/sell`; sem retry. Resposta perdida resulta em estado desconhecido. | `app/clients.py`; teste de timeout verifica uma chamada e ausência de venda local. |
| **P4 — resposta honesta** | Só retornar 201 após confirmação de `/sell`; 200 com `sale-outcome-unknown` quando o resultado é desconhecido; marcar degradações. | `app/purchase.py`, `app/errors.py`; testes de resposta degradada e ambígua. |
| **P5 — Fidelity não essencial** | Outbox persistente SQLite. Retentar apenas quando a conexão foi recusada antes do POST ou o circuito impediu a chamada. | `app/storage.py`, `app/bonus_worker.py`; teste de entrega após recuperação. |
| **P6 — preço e câmbio sob falha** | Cache de preço por voo/dia (máximo 24 h); catálogo determinístico local no Compose evita cache frio. Taxa em cache por até 60 s; depois fallback configurado e validado. | `app/clients.py`; testes com timeout sem cache e com cache. |
| **P7 — falha rápida e recuperação** | Circuit breaker independente por endpoint: abre após 3 falhas e permite nova sonda após 2000 ms. | `app/circuit_breaker.py`; `test_circuito_aberto_interrompe_chamadas_repetidas` (deixa de chamar) e `test_disjuntor_volta_sozinho_quando_a_dependencia_se_recupera` (volta ao normal). |

O catálogo (`CATALOG_*`) é passado igualmente ao AirlinesHub e ao IMDTravel, para que o
fallback de preço reproduza a fórmula determinística do serviço. Valores do catálogo devem
ser alterados para os dois simultaneamente.

**Limite de “exatamente uma vez”:** o Fidelity não oferece chave de idempotência. No Crash
especificado, conexão recusada significa que o POST não chegou e a outbox pode retentar. Se
uma resposta se perder depois de o Fidelity aplicar o bônus, não existe forma de provar o
resultado ou garantir exactly-once sem suporte do Fidelity; nesse caso o item fica
`uncertain` e não é repetido.

## Configuração do IMDTravel

Todos os valores abaixo são definidos no Compose e podem ser sobrescritos por ambiente:

| Variável | Padrão | Uso |
|---|---:|---|
| `PURCHASE_DEADLINE_MS` | `5000` | Prazo total da compra. |
| `FLIGHT_TIMEOUT_MS` | `1200` | Teto da consulta de voo. |
| `CONVERT_TIMEOUT_MS` | `400` | Teto da consulta de câmbio. |
| `SELL_TIMEOUT_MS` | `1800` | Teto da venda irreversível. |
| `BONUS_TIMEOUT_MS` | `400` | Teto da tentativa imediata de bônus. |
| `FLIGHT_CACHE_MAX_AGE_SEC` | `86400` | Idade máxima do preço em cache. |
| `EXCHANGE_CACHE_MAX_AGE_SEC` | `60` | Idade máxima da taxa em cache. |
| `EXCHANGE_FALLBACK_RATE` | `5.50` | Taxa de contingência; configuração fora de `[5, 6]` impede inicialização. |
| `CB_FAILURE_THRESHOLD` | `3` | Falhas para abrir cada circuito. |
| `CB_OPEN_MS` | `2000` | Tempo até nova sonda do circuito. |
| `BONUS_RETRY_INITIAL_MS` | `1000` | Espera antes da primeira tentativa da outbox. |
| `BONUS_RETRY_MAX_MS` | `30000` | Limite do backoff exponencial da outbox. |
| `BONUS_WORKER_ENABLED` | `true` | Habilita o worker persistente de bônus. |
| `CATALOG_FLIGHTS` | `IMD100,IMD200,IMD300` | Voos do AirlinesHub e do fallback local. |
| `CATALOG_BASE_PRICES` | `350.50,420.50,510.50` | Preços-base alinhados aos voos. |
| `CATALOG_PRICE_STEP_PER_DAY` | `12.25` | Variação diária do preço. |
| `CATALOG_START_DATE` | `2026-12-01` | Primeiro dia do catálogo. |
| `CATALOG_DAYS` | `7` | Dias disponíveis no catálogo. |

As falhas de dependência são configuradas nos containers das dependências, com padrão
desligado (`p=0`): `FAULT_FLIGHT_P` / `FAULT_FLIGHT_TTL_SEC`,
`FAULT_SELL_P` / `FAULT_SELL_TTL_SEC`, `FAULT_CONVERT_P` /
`FAULT_CONVERT_TTL_SEC` e `FAULT_BONUS_P` / `FAULT_BONUS_TTL_SEC`.

Também são configuráveis `PORT`, `SALES_DIR`, `AIRLINESHUB_URL`, `EXCHANGE_URL`,
`FIDELITY_URL` e `IMDTRAVEL_HOST_PORT`. O `/health` continua verificando o armazenamento
local, sem depender da saúde dos serviços externos.

## Estrutura

```text
docker-compose.yml             # dependências parte2 e build local
docker-compose.hub.yml         # imagens publicadas
imdtravel/app/config.py        # parâmetros e validação
imdtravel/app/clients.py       # chamadas, validação, cache e circuit breakers
imdtravel/app/circuit_breaker.py
imdtravel/app/purchase.py      # deadline e resposta degradada
imdtravel/app/storage.py       # vendas, cache e outbox SQLite
imdtravel/app/bonus_worker.py  # entrega eventual do bônus
imdtravel/app/errors.py        # tradução de erros para HTTP
imdtravel/unit/                # testes unitários
testes.sh                      # testes funcionais de sistema
```
