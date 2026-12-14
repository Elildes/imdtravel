# IMDTravel — Parte 2: tolerância a falhas

Implementação da Parte 2 da especificação: só o IMDTravel muda; AirlinesHub, Exchange e
Fidelity continuam como caixas-pretas, com injeção de falhas nas imagens `parte2`. A tag
`BASELINE` da Parte 1 deve permanecer imutável para comparação.

## Parte 3 — executar e comparar as duas versões

- **Relatório:** (a publicar, PDF)
- **Vídeo:** (a publicar)
- **Rodada final:** [`tests/evidencias/saidas/final-20261214-0746/`](tests/evidencias/saidas/final-20261214-0746/), com a
  [tabela de comparação](tests/evidencias/saidas/final-20261214-0746/comparacao.md) e os
  [mecanismos em ação](tests/evidencias/saidas/final-20261214-0746/mecanismos-em-acao.md)

O mesmo procedimento roda contra o IMDTravel da tag `BASELINE` e contra o da tag
`FAULT-TOLERANT`, com as quatro falhas ligadas ao mesmo tempo e os mesmos parâmetros. Trocar de
versão não edita código: o script cria um `git worktree` de cada tag e sobe o
`docker-compose.yml` dela com uma sobreposição que fixa, iguais nas duas, as imagens `parte2` das
dependências, o estoque e as oito variáveis `FAULT_*`. Antes de cada versão, containers e volume
são recriados (`down -v`), então o registro de vendas começa vazio.

### Pré-requisitos

| Ferramenta | Conferir |
|---|---|
| Docker com Compose v2 (≥ 4 GB de memória para o Docker) | `docker compose version` |
| git, curl, jq, awk | `git --version`, `jq --version` |
| As duas tags no clone | `git fetch --tags` |
| Porta 8080 livre | `docker compose down` no outro sistema, ou `IMDTRAVEL_HOST_PORT=9090` |
| Windows | terminal do WSL 2, com o clone dentro do WSL |

### Rodar

```bash
# as duas versões, uma depois da outra, na mesma rodada (BASELINE e depois FAULT-TOLERANT)
tests/evidencias/executar-p3.sh

# a tabela lado a lado e a evidência de cada mecanismo, da rodada
tests/evidencias/comparar.sh tests/evidencias/saidas/(rodada)
tests/evidencias/mecanismos.sh tests/evidencias/saidas/(rodada)

# só uma versão
tests/evidencias/executar-versao.sh BASELINE
tests/evidencias/executar-versao.sh FAULT-TOLERANT

# ensaio rápido (qualquer parâmetro de parametros.env pode ser sobrescrito assim)
COMPRAS=20 ESTABILIZACAO_S=10 tests/evidencias/executar-p3.sh
```

Cada versão leva alguns minutos: build do IMDTravel, a carga e 40 s de estabilização antes do
balanço final.

| Script | O que faz |
|---|---|
| `tests/evidencias/parametros.env` | Os parâmetros, únicos para as duas versões |
| `tests/evidencias/executar-p3.sh` | Roda as duas versões na mesma rodada |
| `tests/evidencias/executar-versao.sh` | Sobe uma versão do zero, confere que as 4 falhas estão ligadas (eventos `falha.configurada`), dispara a carga, amostra `GET /status` a cada segundo, tira os balanços e guarda os logs |
| `tests/evidencias/carga.sh` | As compras, com `curl`: `COMPRAS` no total, uma a cada `INTERVALO_S`, no máximo `CONCORRENCIA` ao mesmo tempo; grava código, tempo e corpo de cada uma |
| `tests/evidencias/mecanismos.sh` | Para cada mecanismo, uma compra da FAULT-TOLERANT em que ele agiu e uma da BASELINE com a mesma falha, pelos logs (`mecanismos-em-acao.md`) |
| `tests/evidencias/analisar.sh` | Transforma as saídas de uma versão nas medidas da spec |
| `tests/evidencias/comparar.sh` | Junta as medidas das duas versões numa tabela (`comparacao.md`) |

### Parâmetros

Os valores ficam em `tests/evidencias/parametros.env` e cada execução grava os que usou em
`parametros-usados.env`.

| Parâmetro | Valor | Por quê |
|---|---|---|
| `COMPRAS` / `CONCORRENCIA` | 100 / 10 | Mínimo da spec (≥ 100 compras, mais de uma simultânea) |
| `INTERVALO_S` | 0,5 s | Uma compra começa a cada meio segundo (sem passar de `CONCORRENCIA`): a carga dura ~50 s, e as janelas de falha (3 a 8 s) abrem e fecham várias vezes. Disparadas todas de uma vez, as 100 compras cabiam numa janela só |
| `CATALOG_SEATS` | 500 | Maior que `COMPRAS`: o 409 de esgotado não contamina a medida |
| `VOO` / `DIA` | `IMD200` / `2026-12-05` | Todas as compras no mesmo par, para o estoque contar assentos consumidos |
| Tempo (`FAULT_FLIGHT_P` / `_TTL_SEC`) | 0,10 / 3 s | Cada compra consulta o voo uma vez: em ~50 s de carga, a janela abre de 6 a 8 vezes. 3 s passa do tempo limite da chamada (1200 ms) e, somado às outras chamadas, pode estourar o prazo de 5 s na BASELINE |
| Omissão (`FAULT_SELL_P` / `_TTL_SEC`) | 0,10 / 5 s | Abre 4 ou 5 janelas na carga. 5 s é o prazo total inteiro: na BASELINE, cada venda nessa janela consome o assento e volta como erro |
| Resposta (`FAULT_CONVERT_P` / `_TTL_SEC`) | 0,20 / 0 | Cerca de 1 em cada 5 taxas vem corrompida (17 a 26 vezes por execução). `ttl 0`: só a requisição sorteada é corrompida |
| Crash (`FAULT_BONUS_P` / `_TTL_SEC`) | 0,25 / 8 s | Com 0,10, o Crash disparou só 1 ou 2 vezes, porque o `/bonus` só é chamado depois de uma venda. 0,25 faz o Fidelity cair várias vezes. 8 s é mais que o primeiro intervalo de reenvio do bônus, então o reenvio também é exercitado |
| `PRAZO_MS` | 5000 | Prazo total da compra (P1) |
| `MAX_TIME_COMPRA` | 120 s | Só para o `curl` não ficar preso; resposta que não chega conta como "sem resposta" |
| `ESTABILIZACAO_S` / `ESTABILIZACAO_MAX_S` | 40 s / 120 s | 40 s é maior que `BONUS_RETRY_MAX_MS` (30 s) e dá tempo ao reenvio do bônus. Se o `GET /status` ainda mostrar bônus pendente, o script espera mais, até 120 s. A BASELINE não tem `/status`, então não espera |
| `TAG_DEPENDENCIAS` | `parte2` | Mesmas imagens de dependência nas duas versões |

### Saídas

`tests/evidencias/saidas/(rodada)/{baseline,fault-tolerant}/`:

| Arquivo | Conteúdo |
|---|---|
| `resumo.txt`, `medidas.json` | As medidas da seção 3.3 da spec |
| `compras.tsv`, `compras/` | Cada compra: `X-Correlation-Id`, código HTTP, tempo, detalhe e corpo |
| `falhas-injetadas.txt` | Quantas vezes cada falha disparou, pelos logs das dependências |
| `mecanismos.txt` | Eventos de tolerância no log do IMDTravel e as mudanças dos circuit breakers em `GET /status` |
| `exemplos-cid.txt` | O caminho, pelos logs dos quatro serviços, de uma compra de cada tipo de resultado |
| `logs/` | Logs completos dos quatro serviços |
| `parametros-usados.env`, `ambiente.txt`, `docker-compose.p3.yml` | O que foi usado e onde rodou |

Como ler as medidas:

- Na FAULT-TOLERANT, **200** é compra incerta (`outcome: unknown`: a venda pode ter acontecido e
  ficou registrada em `/sales` como incerta); **201** é compra concluída.
- **Bônus devidos** = assentos consumidos no AirlinesHub (o cliente comprou). Ao lado vai a
  contagem por venda confirmada, porque a FAULT-TOLERANT não credita bônus de venda incerta.
- **Acima do prazo** conta também as compras sem resposta.

## Subir e testar

Com Docker Compose v2:

```bash
docker compose up -d --build --wait
docker compose ps
curl http://localhost:8080/health
```

O `docker-compose.yml` constrói o IMDTravel deste repositório; é ele que vale para a entrega.
O `docker-compose.hub.yml` usa a imagem publicada do IMDTravel **de referência do professor**
(`gibeonufrn/imdtravel-imdtravel`), e não o nosso; serve só para comparar.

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

Testes com as falhas do professor (um de cada vez, porque recriam os containers):

```bash
bash cenario.sh normal      # e tempo | omissao | resposta | crash
bash tests/p1_pausa.sh      # P1 com cada dependência pausada (docker compose pause)
```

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

Padrões do catálogo de HANMER, *Patterns for Fault Tolerant Software* (caps. 5, 6 e 7).
Os testes unitários ficam em `imdtravel/unit/` (`test_buy_ticket.py` e `test_prazo.py`); as
evidências com as falhas reais, em `tests/evidencias/parte2-fault-tolerant/`.

| Falha tolerada | Estratégia adotada (padrão do catálogo) | Onde está no código | Teste que demonstra |
|---|---|---|---|
| **P1** — prazo de 5000 ms | **Realistic Threshold**: tempo limite em cada chamada (1200 / 400 / 1800 / 400 ms) dentro de um prazo global de 5000 ms, contado desde a chegada da compra. | `app/purchase.py` (`deadline`), `app/clients.py` (`_request`) | `test_p1_flight_travado_compra_responde_no_prazo`, `test_p1_todas_as_dependencias_travadas_compra_responde_no_prazo`, `test_todas_as_chamadas_tem_timeout_limitado`; `cenario.sh tempo`; `tests/p1_pausa.sh` |
| **P2** — nenhum valor inválido | **Complete Parameter Checking**: a taxa só é aceita se for número finito em [5, 6]. Taxa ruim é trocada pela última válida (até 60 s) ou pela de contingência 5,50, antes de qualquer venda. | `app/clients.py` (`_valid_rate`, `get_rate`) | `test_taxa_invalida_nao_chega_a_venda`, `test_resposta_que_nao_e_json_usa_fallback_valido`, `test_exchange_fora_do_ar_usa_fallback_valido`; `cenario.sh resposta` |
| **P3** — no máximo um assento | **Limit Retries** com limite zero: o `/sell` não é idempotente, então nunca é repetido, nem pela compra nem por outra camada. | `app/clients.py` (`sell`) | `test_sell_sem_resposta_nao_e_repetido_e_nao_confirma_venda`, `test_nenhuma_retentativa`; `cenario.sh omissao` |
| **P4** — resposta honesta | **Marked Data**: 201 só com o `/sell` confirmado; 200 com `outcome: unknown` quando não dá para saber; toda compra degradada leva `degraded` e `degradations`. Compra incerta fica em `/sales` com `status: unknown`. | `app/purchase.py`, `app/routes.py`, `app/storage.py` | `test_sell_sem_resposta_nao_e_repetido_e_nao_confirma_venda`, `test_sell_com_erro_do_hub_tambem_e_incerto`, `test_sell_que_nao_saiu_daqui_nao_e_incerto`, `test_cache_de_voo_e_usado_depois_de_timeout`; `cenario.sh omissao` |
| **P5** — Fidelity não essencial | **Defer Work**: venda e bônus pendente gravados juntos no SQLite (outbox); um worker reenvia com espera crescente (**Riding Over Transients**) até o Fidelity voltar. | `app/storage.py` (`bonus_outbox`), `app/bonus_worker.py`, `app/clients.py` (`add_bonus`) | `test_bonus_pendente_e_entregue_depois_da_recuperacao`, `test_crash_do_fidelity_deixa_o_bonus_pendente`, `test_fidelity_com_erro_nao_derruba_a_compra`; `cenario.sh crash` e `crash-entrega-posterior.txt`; `testes.sh --com-falhas` |
| **P6** — compra possível sob Tempo e Resposta | **Checkpoint** do último dado bom: preço por voo/dia (até 24 h) e taxa (até 60 s) guardados no SQLite. Sem preço guardado, o preço vem da fórmula do catálogo, que é determinística. | `app/clients.py` (`get_flight`, `get_rate`, `_configured_flight`), `app/storage.py` (`dependency_cache`) | `test_cache_de_voo_e_usado_depois_de_timeout`, `test_catalogo_permite_compra_de_voo_lento_sem_cache_previo`, `test_exchange_fora_do_ar_usa_fallback_valido`; `cenario.sh tempo` e `resposta` |
| **P7** — falha rápida e volta sozinha | **Circuit Breaker** (**Quarantine** da dependência que falha): um disjuntor por chamada abre com 3 falhas seguidas, falha na hora por 2000 ms e então deixa passar uma sonda; se ela der certo, fecha. | `app/circuit_breaker.py`, `app/clients.py` (`breakers`) | `test_circuito_aberto_interrompe_chamadas_repetidas`, `test_disjuntor_volta_sozinho_quando_a_dependencia_se_recupera`; `cenario.sh tempo` e `omissao` (compras 4 e 5) |

## BASELINE × FAULT-TOLERANT

Os mesmos cenários do `cenario.sh` do professor, com os padrões dele (5 compras de IMD200 em
2026-12-05, uma por segundo), rodados nas duas versões. As saídas completas estão em
`tests/evidencias/parte2-baseline/` (a BASELINE sob falha, ponto de partida) e
`tests/evidencias/parte2-fault-tolerant/` (esta versão).

| Cenário | Versão | Status | Tempo das compras | Assentos / vendas / bônus | O que mudou |
|---|---|---|---|---|---|
| `normal` | BASELINE | 5 × 201 | 6,8 a 10,4 s | 5 / 5 / 5 | — |
| | FAULT-TOLERANT | 5 × 201 | 0,46 a 0,98 s | 5 / 5 / 5 | Tudo bate. |
| `tempo` (1, 3) | BASELINE | 5 × 201 | 3,6 a 7,3 s | 5 / 5 / 5 | Compras passam de 5 s (quebra a P1). |
| | FAULT-TOLERANT | 5 × 201 | 0,36 a 1,83 s | 5 / 5 / 5 | Preço guardado depois de 1,2 s; o disjuntor abre e as compras 4 e 5 nem esperam (P1, P6, P7). |
| `omissao` (1, 5) | BASELINE | 5 × 500 | 3,7 a 7,3 s | **5 / 0 / 0** | Assentos vendidos sem registro e respondidos como erro. |
| | FAULT-TOLERANT | 4 × 200 + 1 × 503 | 0,02 a 1,67 s | 4 / 4 / 0 | As incertas saem 200 `unknown` e ficam em `/sales`; o disjuntor abre e a 5ª nem tenta vender (P3, P4, P7). Sem bônus, porque a venda não foi confirmada. |
| `resposta` (1, 0) | BASELINE | 4 × 201 + 1 × 500 | 2,0 a 6,7 s | 4 / 4 / 4 | **Vendas com taxa 0; 5.477,7; 54.777 e 5,4 milhões** aceitas. |
| | FAULT-TOLERANT | 5 × 201 | 0,41 a 0,89 s | 5 / 5 / 5 | Taxa errada descartada; todas com taxa 5,5009, válida (P2, P6). |
| `crash` (1, 10) | BASELINE | 5 × 500 | 0,4 a 2,2 s | **5 / 0 / 0** | Assentos vendidos sem registro e sem bônus. |
| | FAULT-TOLERANT | 5 × 201 | 0,39 a 1,04 s | 5 / 5 / 0 → 5 | A compra não falha. O script conta os bônus assim que o Fidelity volta, antes do reenvio; a conferência logo depois mostra os 5 creditados uma vez cada (`crash-entrega-posterior.txt`) (P5). |

Também em `parte2-fault-tolerant/`:

- `p1-pausa.log`: P1 com cada dependência pausada (`tests/p1_pausa.sh`); a compra mais lenta levou 2,6 s.
- `pytest.log`, `testes-sh.log`, `testes-sh-com-falhas.log`: os testes unitários e funcionais.
- `containers.txt` e `docker.log`: os containers e os logs dos quatro serviços.

O catálogo (`CATALOG_*`) é passado igualmente ao AirlinesHub e ao IMDTravel, para que o
fallback de preço reproduza a fórmula determinística do serviço. Valores do catálogo devem
ser alterados para os dois simultaneamente.

**Quando o bônus é reenviado:** pelo modelo de falhas do professor (`FALHAS.md`), no Crash
o Fidelity recusa ou corta a conexão e o bônus **não** é creditado, nem o do pedido que
derrubou o serviço. Por isso conexão recusada ou cortada deixa o bônus `pending`, e a outbox
reenvia. Já uma resposta que não chega no tempo limite (Fidelity lento ou pausado) pode ter
sido aplicada; como o Fidelity não tem chave de idempotência, reenviar arriscaria creditar
duas vezes. Nesse caso o bônus fica `uncertain`, não é repetido, e aparece no `/status`.

**Compra incerta e bônus:** quando o resultado do `/sell` é desconhecido, o bônus não é
enviado, porque não se sabe se a venda existe.

## Configuração do IMDTravel

Todos os valores abaixo são definidos no Compose e podem ser sobrescritos por ambiente:

| Variável | Padrão | Uso | Por que esse valor |
|---|---:|---|---|
| `PURCHASE_DEADLINE_MS` | `5000` | Prazo total da compra. | É o limite da P1. |
| `FLIGHT_TIMEOUT_MS` | `1200` | Limite do `GET /flight`. | Sem falha ele responde em ~40 ms. Sob Tempo, a resposta só vem no fim da janela, então esperar não adianta: depois de 1,2 s a compra segue com o preço guardado. |
| `CONVERT_TIMEOUT_MS` | `400` | Limite do `GET /convert`. | Sem falha ele responde em ~25 ms, e a falha do Exchange é de Resposta, não de tempo. 400 ms cobre picos sem gastar o prazo. |
| `SELL_TIMEOUT_MS` | `1800` | Limite do `POST /sell`. | O `/sell` leva de 300 a 900 ms (`SELL_MAX_MS`). É o maior limite, 2 × o máximo, porque é a única chamada irreversível: desistir cedo transforma uma venda lenta em compra incerta. |
| `BONUS_TIMEOUT_MS` | `400` | Limite da tentativa imediata do `POST /bonus`. | O Fidelity responde em ~50 ms, e o Crash é recusa imediata. O bônus não é essencial: o que não sair agora a outbox entrega depois. |
| `CONNECT_TIMEOUT_MS` | `200` | Parte de cada limite usada para abrir a conexão; o resto é para a leitura. | Na rede do Compose a conexão é imediata. Dividir o limite ao meio fazia o `/sell` desistir em 900 ms. |
| `FLIGHT_CACHE_MAX_AGE_SEC` | `86400` | Idade máxima do preço guardado (P6). | O preço de um par voo/dia é determinístico (especificação, 3.1): o preço guardado é sempre o certo. 24 h só evita guardar para sempre. |
| `EXCHANGE_CACHE_MAX_AGE_SEC` | `60` | Idade máxima da taxa guardada (P6). | A taxa muda a cada 10 s, no máximo 0,3% (`EXCHANGE_TICK_S`, `EXCHANGE_MAX_STEP_PCT`). Em 60 s ela se move no máximo ~1,8%, e continua em [5, 6]. |
| `EXCHANGE_FALLBACK_RATE` | `5.50` | Taxa de contingência quando não há taxa boa guardada. | É a taxa inicial do Exchange (`EXCHANGE_INITIAL_RATE`) e o meio da faixa [5, 6]: o erro máximo é 0,50. Fora de [5, 6] o IMDTravel não sobe (P2). |
| `CB_FAILURE_THRESHOLD` | `3` | Falhas seguidas para abrir o disjuntor (P7). | Uma ou duas falhas podem ser passageiras. Três seguidas indicam falha persistente, e no pior caso custam 3 × 1,2 s no `/flight` antes de a compra passar a falhar rápido. |
| `CB_OPEN_MS` | `2000` | Tempo aberto antes de deixar passar uma sonda (P7). | As janelas de falha padrão do professor duram de 3 a 10 s. Uma sonda a cada 2 s custa uma chamada só e faz o sistema voltar poucos segundos depois da dependência. |
| `BONUS_RETRY_INITIAL_MS` | `1000` | Espera antes do primeiro reenvio do bônus (P5). | Tem de ser maior que o `BONUS_TIMEOUT_MS`, para um reenvio não cruzar com a tentativa anterior. |
| `BONUS_RETRY_MAX_MS` | `30000` | Espera máxima entre reenvios (dobra a cada tentativa). | O Crash padrão dura 10 s. Com espera de até 30 s, o bônus sai menos de 1 min depois da volta do Fidelity, sem martelar o serviço enquanto ele está fora. |
| `BONUS_WORKER_ENABLED` | `true` | Liga o worker da outbox. | Sem ele a P5 não vale; `false` só nos testes unitários. |
| `CATALOG_FLIGHTS` | `IMD100,IMD200,IMD300` | Voos do catálogo. | Iguais aos do AirlinesHub, para a fórmula local dar o mesmo preço. |
| `CATALOG_BASE_PRICES` | `350.50,420.50,510.50` | Preço-base de cada voo. | Idem. |
| `CATALOG_PRICE_STEP_PER_DAY` | `12.25` | Aumento do preço por dia. | Idem. |
| `CATALOG_START_DATE` | `2026-12-01` | Primeiro dia do catálogo. | Idem. |
| `CATALOG_DAYS` | `7` | Dias do catálogo. | Idem. |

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
docker-compose.hub.yml         # com o IMDTravel de referência do professor
imdtravel/app/config.py        # parâmetros e validação
imdtravel/app/clients.py       # chamadas, validação, cache e circuit breakers
imdtravel/app/circuit_breaker.py
imdtravel/app/purchase.py      # deadline e resposta degradada
imdtravel/app/storage.py       # vendas, cache e outbox SQLite
imdtravel/app/bonus_worker.py  # entrega eventual do bônus
imdtravel/app/errors.py        # tradução de erros para HTTP
imdtravel/unit/                # testes unitários
testes.sh                      # testes funcionais de sistema
cenario.sh                     # do professor: liga uma falha e mede o estrago
tests/p1_pausa.sh              # P1 com dependência pausada
tests/evidencias/              # evidências das Partes 1 e 2 e scripts da Parte 3 (executar-p3.sh, comparar.sh...)
```
