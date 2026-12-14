# Mecanismos em ação — rodada final-20261214-0746

Cada seção mostra uma compra da FAULT-TOLERANT em que o mecanismo agiu e uma compra da
BASELINE que sofreu a mesma falha. As linhas vêm dos logs dos quatro serviços, ligadas pelo
`X-Correlation-Id`. Gerado por `tests/evidencias/mecanismos.sh`.

## P1 — Tempo limite por chamada dentro do prazo total (Realistic Threshold)

Falha de Tempo no `GET /flight`: o IMDTravel desiste da chamada no tempo limite (`chamada.falhou`, `ReadTimeout`) e segue, em vez de esperar a janela inteira.

**FAULT-TOLERANT** — `X-Correlation-Id: p3-fault-tolerant-final-20261214-0746-019` — resposta HTTP 200 em 1.910711 s

```text
10:49:05.748  imdtravel  requisicao.recebida  /buyTicket
10:49:05.750  airlineshub  requisicao.recebida  /flight?flight=IMD200&day=2026-12-05
10:49:05.750  airlineshub  falha.disparada
10:49:05.750  airlineshub  falha.aplicada  ms=3000
10:49:06.752  imdtravel  chamada.falhou  dep=airlineshub  /flight  error=ReadTimeout  ms=1004.5
10:49:06.761  exchange  requisicao.recebida  /convert
10:49:06.764  imdtravel  chamada.saida  dep=exchange  /convert  status=200  ms=9.1
10:49:06.764  exchange  resposta.enviada  /convert  status=200  ms=3
10:49:06.777  airlineshub  requisicao.recebida  /sell
10:49:07.648  airlineshub  falha.aplicada  statusOmitido=201
10:49:07.648  airlineshub  resposta.omitida  /sell  statusOmitido=201  ms=871
10:49:07.650  imdtravel  chamada.falhou  dep=airlineshub  /sell  error=ConnectionError  ms=875.3
10:49:07.655  imdtravel  resposta.enviada  /buyTicket  status=200  ms=1907.5
10:49:08.758  airlineshub  resposta.enviada  /flight?flight=IMD200&day=2026-12-05  status=200  ms=3008
-- corpo da resposta:
{"status":"unknown","degradations":["flight-cache","sale-outcome-unknown"],"valueUSD":469.50,"valueBRL":2575.40,"rate":5.4854,"bonus":0}
```

**BASELINE**, mesma falha — `X-Correlation-Id: p3-baseline-final-20261214-0746-022` — resposta HTTP 500 em 3.221126 s

```text
10:47:22.297  imdtravel  requisicao.recebida  /buyTicket
10:47:22.302  airlineshub  requisicao.recebida  /flight?flight=IMD200&day=2026-12-05
10:47:22.302  airlineshub  falha.aplicada  ms=2478
10:47:24.787  airlineshub  resposta.enviada  /flight?flight=IMD200&day=2026-12-05  status=200  ms=2484
10:47:24.788  imdtravel  chamada.saida  dep=airlineshub  /flight  status=200  ms=2491.0
10:47:24.795  exchange  requisicao.recebida  /convert
10:47:24.797  exchange  resposta.enviada  /convert  status=200  ms=2
10:47:24.798  imdtravel  chamada.saida  dep=exchange  /convert  status=200  ms=8.9
10:47:24.801  airlineshub  requisicao.recebida  /sell
10:47:25.509  airlineshub  falha.aplicada  statusOmitido=201
10:47:25.509  airlineshub  resposta.omitida  /sell  statusOmitido=201  ms=708
10:47:25.510  imdtravel  chamada.falhou  dep=airlineshub  /sell  error=ConnectionError  ms=711.9
10:47:25.511  imdtravel  resposta.enviada  /buyTicket  status=500  ms=3214.2
-- corpo da resposta:
{"error":"dependency-failure"}
```

## P2 — Validação da taxa (Complete Parameter Checking)

Falha de Resposta no `GET /convert`: a taxa corrompida (`falha.corrupcao`) é recusada e trocada pela última válida (`exchange-cache`) ou pela de contingência (`exchange-fallback`). Nenhum valor inválido chega à venda.

**FAULT-TOLERANT** — `X-Correlation-Id: p3-fault-tolerant-final-20261214-0746-002` — resposta HTTP 200 em 1.635486 s

```text
10:48:56.919  imdtravel  requisicao.recebida  /buyTicket
10:48:56.922  airlineshub  requisicao.recebida  /flight?flight=IMD200&day=2026-12-05
10:48:56.923  airlineshub  resposta.enviada  /flight?flight=IMD200&day=2026-12-05  status=200  ms=1
10:48:56.924  imdtravel  chamada.saida  dep=airlineshub  /flight  status=200  ms=5.2
10:48:56.932  exchange  requisicao.recebida  /convert
10:48:56.932  exchange  falha.disparada
10:48:56.941  exchange  falha.corrupcao  variante=nao_numerico rateEnviado=""
10:48:56.942  exchange  falha.aplicada
10:48:56.942  exchange  resposta.enviada  /convert  status=200  ms=10
10:48:56.943  imdtravel  chamada.saida  dep=exchange  /convert  status=200  ms=12.7
10:48:56.944  airlineshub  requisicao.recebida  /sell
10:48:57.676  airlineshub  falha.aplicada  statusOmitido=201  ms=3742
10:48:58.546  imdtravel  chamada.falhou  dep=airlineshub  /sell  error=ReadTimeout  ms=1603.2
10:48:58.551  imdtravel  resposta.enviada  /buyTicket  status=200  ms=1631.9
10:49:01.421  airlineshub  resposta.omitida  /sell  statusOmitido=201  ms=4476
-- corpo da resposta:
{"status":"unknown","degradations":["exchange-cache","sale-outcome-unknown"],"valueUSD":469.50,"valueBRL":2582.25,"rate":5.5000,"bonus":0}
```

**BASELINE**, mesma falha — `X-Correlation-Id: p3-baseline-final-20261214-0746-002` — resposta HTTP 500 em 0.894432 s

```text
10:47:11.919  imdtravel  requisicao.recebida  /buyTicket
10:47:11.922  airlineshub  requisicao.recebida  /flight?flight=IMD200&day=2026-12-05
10:47:11.925  imdtravel  chamada.saida  dep=airlineshub  /flight  status=200  ms=6.3
10:47:11.925  airlineshub  resposta.enviada  /flight?flight=IMD200&day=2026-12-05  status=200  ms=2
10:47:11.927  exchange  requisicao.recebida  /convert
10:47:11.928  exchange  falha.disparada
10:47:11.941  exchange  falha.corrupcao  variante=absurdo rateEnviado=5.498E+7
10:47:11.943  exchange  falha.aplicada
10:47:11.943  exchange  resposta.enviada  /convert  status=200  ms=16
10:47:11.944  imdtravel  chamada.saida  dep=exchange  /convert  status=200  ms=18.5
10:47:11.946  airlineshub  requisicao.recebida  /sell
10:47:12.804  airlineshub  resposta.enviada  /sell  status=201  ms=857
10:47:12.805  imdtravel  chamada.saida  dep=airlineshub  /sell  status=201  ms=860.4
10:47:12.808  imdtravel  chamada.falhou  dep=fidelity  /bonus  error=ConnectionError  ms=2.6
10:47:12.809  imdtravel  resposta.enviada  /buyTicket  status=500  ms=889.8
-- corpo da resposta:
{"error":"dependency-failure"}
```

## P3 e P4 — Venda sem resposta: nada de repetir, e resposta honesta (Limit Retries + Marked Data)

Falha de Omissão no `POST /sell`: o AirlinesHub vende mas não responde (`resposta.omitida`). A FAULT-TOLERANT chama o `/sell` uma vez só, responde 200 com `sale-outcome-unknown` e registra a venda como incerta em `/sales`.

**FAULT-TOLERANT** — `X-Correlation-Id: p3-fault-tolerant-final-20261214-0746-003` — resposta HTTP 200 em 1.622795 s

```text
10:48:57.426  imdtravel  requisicao.recebida  /buyTicket
10:48:57.429  airlineshub  requisicao.recebida  /flight?flight=IMD200&day=2026-12-05
10:48:57.430  imdtravel  chamada.saida  dep=airlineshub  /flight  status=200  ms=4.0
10:48:57.430  airlineshub  resposta.enviada  /flight?flight=IMD200&day=2026-12-05  status=200  ms=1
10:48:57.435  exchange  requisicao.recebida  /convert
10:48:57.436  imdtravel  chamada.saida  dep=exchange  /convert  status=200  ms=3.4
10:48:57.436  exchange  resposta.enviada  /convert  status=200  ms=1
10:48:57.440  airlineshub  requisicao.recebida  /sell
10:48:57.881  airlineshub  falha.aplicada  statusOmitido=201  ms=3537
10:48:59.043  imdtravel  chamada.falhou  dep=airlineshub  /sell  error=ReadTimeout  ms=1604.3
10:48:59.046  imdtravel  resposta.enviada  /buyTicket  status=200  ms=1619.7
10:49:01.420  airlineshub  resposta.omitida  /sell  statusOmitido=201  ms=3979
-- corpo da resposta:
{"status":"unknown","degradations":["sale-outcome-unknown"],"valueUSD":469.50,"valueBRL":2582.25,"rate":5.5000,"bonus":0}
```

**BASELINE**, mesma falha — `X-Correlation-Id: p3-baseline-final-20261214-0746-007` — resposta HTTP 500 em 3.983464 s

```text
10:47:14.498  imdtravel  requisicao.recebida  /buyTicket
10:47:14.501  airlineshub  requisicao.recebida  /flight?flight=IMD200&day=2026-12-05
10:47:14.504  imdtravel  chamada.saida  dep=airlineshub  /flight  status=200  ms=6.8
10:47:14.504  airlineshub  resposta.enviada  /flight?flight=IMD200&day=2026-12-05  status=200  ms=2
10:47:14.506  exchange  requisicao.recebida  /convert
10:47:14.507  exchange  falha.disparada
10:47:14.508  exchange  falha.corrupcao  variante=absurdo rateEnviado=5.498E+4
10:47:14.508  exchange  falha.aplicada
10:47:14.508  exchange  resposta.enviada  /convert  status=200  ms=2
10:47:14.509  imdtravel  chamada.saida  dep=exchange  /convert  status=200  ms=4.4
10:47:14.511  airlineshub  requisicao.recebida  /sell
10:47:15.262  airlineshub  falha.aplicada  statusOmitido=201  ms=3209
10:47:18.472  airlineshub  resposta.omitida  /sell  statusOmitido=201  ms=3962
10:47:18.477  imdtravel  chamada.falhou  dep=airlineshub  /sell  error=ConnectionError  ms=3968.2
10:47:18.478  imdtravel  resposta.enviada  /buyTicket  status=500  ms=3980.6
-- corpo da resposta:
{"error":"dependency-failure"}
```

## P5 — Bônus adiado e reenviado (Defer Work + Riding Over Transients)

Crash do Fidelity no `POST /bonus`: a compra conclui com `bonus-pending` e o bônus fica na outbox; o worker reenvia (`bonus.retentativa.agendada`) até `bonus.entregue`.

**FAULT-TOLERANT** — `X-Correlation-Id: p3-fault-tolerant-final-20261214-0746-031` — resposta HTTP 201 em 0.661284 s

```text
10:49:12.010  imdtravel  requisicao.recebida  /buyTicket
10:49:12.012  airlineshub  requisicao.recebida  /flight?flight=IMD200&day=2026-12-05
10:49:12.015  imdtravel  chamada.saida  dep=airlineshub  /flight  status=200  ms=5.3
10:49:12.015  airlineshub  resposta.enviada  /flight?flight=IMD200&day=2026-12-05  status=200  ms=2
10:49:12.020  exchange  requisicao.recebida  /convert
10:49:12.021  imdtravel  chamada.saida  dep=exchange  /convert  status=200  ms=2.9
10:49:12.021  exchange  resposta.enviada  /convert  status=200  ms=1
10:49:12.024  airlineshub  requisicao.recebida  /sell
10:49:12.652  imdtravel  chamada.saida  dep=airlineshub  /sell  status=201  ms=629.4
10:49:12.652  airlineshub  resposta.enviada  /sell  status=201  ms=627
10:49:12.662  fidelity  requisicao.recebida  /bonus
10:49:12.663  fidelity  falha.disparada
10:49:12.664  fidelity  falha.aplicada
10:49:12.666  fidelity  resposta.omitida  /bonus  statusOmitido=200  ms=3
10:49:12.667  imdtravel  chamada.falhou  dep=fidelity  /bonus  error=ConnectionError  ms=7.9
10:49:12.668  imdtravel  resposta.enviada  /buyTicket  status=201  ms=657.7
10:49:13.784  imdtravel  bonus.retentativa.agendada
10:49:14.826  imdtravel  bonus.retentativa.agendada
10:49:16.902  imdtravel  bonus.retentativa.agendada
10:49:21.009  imdtravel  bonus.retentativa.agendada
10:49:29.218  imdtravel  chamada.falhou  dep=fidelity  /bonus  error=ConnectionError  ms=1.3
10:49:29.222  imdtravel  bonus.retentativa.agendada
10:49:45.301  imdtravel  bonus.retentativa.agendada
10:50:15.313  fidelity  requisicao.recebida  /bonus
10:50:15.317  imdtravel  chamada.saida  dep=fidelity  /bonus  status=201  ms=10.3
10:50:15.317  fidelity  resposta.enviada  /bonus  status=201  ms=3
10:50:15.322  imdtravel  bonus.entregue
-- corpo da resposta:
{"degradations":["bonus-pending"],"valueUSD":469.50,"valueBRL":2575.40,"rate":5.4854,"bonus":469}
```

**BASELINE**, mesma falha — `X-Correlation-Id: p3-baseline-final-20261214-0746-001` — resposta HTTP 500 em 0.969910 s

```text
10:47:11.389  imdtravel  requisicao.recebida  /buyTicket
10:47:11.393  airlineshub  requisicao.recebida  /flight?flight=IMD200&day=2026-12-05
10:47:11.407  imdtravel  chamada.saida  dep=airlineshub  /flight  status=200  ms=18.0
10:47:11.407  airlineshub  resposta.enviada  /flight?flight=IMD200&day=2026-12-05  status=200  ms=13
10:47:11.410  exchange  requisicao.recebida  /convert
10:47:11.420  imdtravel  chamada.saida  dep=exchange  /convert  status=200  ms=12.5
10:47:11.420  exchange  resposta.enviada  /convert  status=200  ms=10
10:47:11.421  airlineshub  requisicao.recebida  /sell
10:47:12.343  airlineshub  resposta.enviada  /sell  status=201  ms=921
10:47:12.345  imdtravel  chamada.saida  dep=airlineshub  /sell  status=201  ms=924.9
10:47:12.351  fidelity  requisicao.recebida  /bonus
10:47:12.351  fidelity  falha.disparada
10:47:12.352  fidelity  falha.aplicada
10:47:12.354  fidelity  resposta.omitida  /bonus  statusOmitido=200  ms=3
10:47:12.356  imdtravel  chamada.falhou  dep=fidelity  /bonus  error=ConnectionError  ms=10.0
10:47:12.356  imdtravel  resposta.enviada  /buyTicket  status=500  ms=966.9
-- corpo da resposta:
{"error":"dependency-failure"}
```

## P6 — Último dado bom (Checkpoint)

Sem resposta do `GET /flight` a tempo, o preço vem do último guardado (`flight-cache`) ou da fórmula do catálogo (`flight-catalog`).

**FAULT-TOLERANT** — `X-Correlation-Id: p3-fault-tolerant-final-20261214-0746-019` — resposta HTTP 200 em 1.910711 s

```text
10:49:05.748  imdtravel  requisicao.recebida  /buyTicket
10:49:05.750  airlineshub  requisicao.recebida  /flight?flight=IMD200&day=2026-12-05
10:49:05.750  airlineshub  falha.disparada
10:49:05.750  airlineshub  falha.aplicada  ms=3000
10:49:06.752  imdtravel  chamada.falhou  dep=airlineshub  /flight  error=ReadTimeout  ms=1004.5
10:49:06.761  exchange  requisicao.recebida  /convert
10:49:06.764  imdtravel  chamada.saida  dep=exchange  /convert  status=200  ms=9.1
10:49:06.764  exchange  resposta.enviada  /convert  status=200  ms=3
10:49:06.777  airlineshub  requisicao.recebida  /sell
10:49:07.648  airlineshub  falha.aplicada  statusOmitido=201
10:49:07.648  airlineshub  resposta.omitida  /sell  statusOmitido=201  ms=871
10:49:07.650  imdtravel  chamada.falhou  dep=airlineshub  /sell  error=ConnectionError  ms=875.3
10:49:07.655  imdtravel  resposta.enviada  /buyTicket  status=200  ms=1907.5
10:49:08.758  airlineshub  resposta.enviada  /flight?flight=IMD200&day=2026-12-05  status=200  ms=3008
-- corpo da resposta:
{"status":"unknown","degradations":["flight-cache","sale-outcome-unknown"],"valueUSD":469.50,"valueBRL":2575.40,"rate":5.4854,"bonus":0}
```

**BASELINE**, mesma falha — `X-Correlation-Id: p3-baseline-final-20261214-0746-022` — resposta HTTP 500 em 3.221126 s

```text
10:47:22.297  imdtravel  requisicao.recebida  /buyTicket
10:47:22.302  airlineshub  requisicao.recebida  /flight?flight=IMD200&day=2026-12-05
10:47:22.302  airlineshub  falha.aplicada  ms=2478
10:47:24.787  airlineshub  resposta.enviada  /flight?flight=IMD200&day=2026-12-05  status=200  ms=2484
10:47:24.788  imdtravel  chamada.saida  dep=airlineshub  /flight  status=200  ms=2491.0
10:47:24.795  exchange  requisicao.recebida  /convert
10:47:24.797  exchange  resposta.enviada  /convert  status=200  ms=2
10:47:24.798  imdtravel  chamada.saida  dep=exchange  /convert  status=200  ms=8.9
10:47:24.801  airlineshub  requisicao.recebida  /sell
10:47:25.509  airlineshub  falha.aplicada  statusOmitido=201
10:47:25.509  airlineshub  resposta.omitida  /sell  statusOmitido=201  ms=708
10:47:25.510  imdtravel  chamada.falhou  dep=airlineshub  /sell  error=ConnectionError  ms=711.9
10:47:25.511  imdtravel  resposta.enviada  /buyTicket  status=500  ms=3214.2
-- corpo da resposta:
{"error":"dependency-failure"}
```

## P7 — Circuit breaker (Circuit Breaker / Quarantine)

O disjuntor não escreve no log; o estado aparece no `GET /status`, amostrado a cada segundo durante a carga:

```text
  10:48:56  status=ok  {"flight":"closed","convert":"closed","sell":"closed","bonus":"closed"}  outbox={"pending":0,"uncertain":0,"delivered":0}
  10:48:59  status=degraded  {"flight":"closed","convert":"closed","sell":"open","bonus":"closed"}  outbox={"pending":0,"uncertain":0,"delivered":0}
  10:49:02  status=degraded  {"flight":"closed","convert":"closed","sell":"half-open","bonus":"closed"}  outbox={"pending":0,"uncertain":0,"delivered":0}
  10:49:03  status=degraded  {"flight":"closed","convert":"closed","sell":"open","bonus":"closed"}  outbox={"pending":0,"uncertain":0,"delivered":0}
  10:49:07  status=degraded  {"flight":"open","convert":"closed","sell":"open","bonus":"closed"}  outbox={"pending":0,"uncertain":0,"delivered":0}
  10:49:09  status=degraded  {"flight":"open","convert":"closed","sell":"half-open","bonus":"closed"}  outbox={"pending":0,"uncertain":0,"delivered":0}
  10:49:10  status=ok  {"flight":"closed","convert":"closed","sell":"closed","bonus":"closed"}  outbox={"pending":0,"uncertain":0,"delivered":1}
  10:49:12  status=ok  {"flight":"closed","convert":"closed","sell":"closed","bonus":"closed"}  outbox={"pending":0,"uncertain":0,"delivered":2}
  10:49:13  status=degraded  {"flight":"closed","convert":"closed","sell":"closed","bonus":"closed"}  outbox={"pending":1,"uncertain":0,"delivered":3}
  10:49:14  status=degraded  {"flight":"closed","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":3,"uncertain":0,"delivered":3}
  10:49:15  status=degraded  {"flight":"closed","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":5,"uncertain":0,"delivered":3}
  10:49:16  status=degraded  {"flight":"closed","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":6,"uncertain":0,"delivered":3}
  10:49:18  status=degraded  {"flight":"closed","convert":"closed","sell":"open","bonus":"open"}  outbox={"pending":6,"uncertain":0,"delivered":3}
  10:49:21  status=degraded  {"flight":"open","convert":"closed","sell":"half-open","bonus":"open"}  outbox={"pending":6,"uncertain":0,"delivered":3}
  10:49:22  status=degraded  {"flight":"open","convert":"closed","sell":"closed","bonus":"closed"}  outbox={"pending":5,"uncertain":0,"delivered":5}
  10:49:23  status=degraded  {"flight":"open","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":6,"uncertain":0,"delivered":5}
  10:49:24  status=degraded  {"flight":"closed","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":8,"uncertain":0,"delivered":5}
  10:49:27  status=degraded  {"flight":"closed","convert":"closed","sell":"open","bonus":"open"}  outbox={"pending":8,"uncertain":0,"delivered":5}
  10:49:31  status=degraded  {"flight":"closed","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":9,"uncertain":0,"delivered":5}
  10:49:32  status=degraded  {"flight":"open","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":10,"uncertain":0,"delivered":5}
  10:49:33  status=degraded  {"flight":"open","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":13,"uncertain":0,"delivered":5}
  10:49:34  status=degraded  {"flight":"open","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":16,"uncertain":0,"delivered":5}
  10:49:35  status=degraded  {"flight":"closed","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":16,"uncertain":0,"delivered":5}
  10:49:37  status=degraded  {"flight":"closed","convert":"closed","sell":"open","bonus":"open"}  outbox={"pending":16,"uncertain":0,"delivered":5}
  10:49:40  status=degraded  {"flight":"closed","convert":"closed","sell":"open","bonus":"closed"}  outbox={"pending":15,"uncertain":0,"delivered":6}
  10:49:41  status=degraded  {"flight":"open","convert":"closed","sell":"open","bonus":"closed"}  outbox={"pending":14,"uncertain":0,"delivered":7}
  10:49:42  status=degraded  {"flight":"open","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":16,"uncertain":0,"delivered":7}
  10:49:43  status=degraded  {"flight":"half-open","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":18,"uncertain":0,"delivered":7}
  10:49:44  status=degraded  {"flight":"closed","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":19,"uncertain":0,"delivered":7}
  10:49:45  status=degraded  {"flight":"closed","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":20,"uncertain":0,"delivered":7}
  10:49:46  status=degraded  {"flight":"open","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":23,"uncertain":0,"delivered":7}
  10:49:47  status=degraded  {"flight":"open","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":25,"uncertain":0,"delivered":7}
  10:49:48  status=degraded  {"flight":"half-open","convert":"closed","sell":"closed","bonus":"open"}  outbox={"pending":25,"uncertain":0,"delivered":7}
```

Com o disjuntor aberto, a compra falha na hora, sem chamar a dependência (no log abaixo não há `chamada.*` para ela):

`X-Correlation-Id: p3-fault-tolerant-final-20261214-0746-007` — resposta HTTP 503 em 0.013585 s

```text
10:48:59.514  imdtravel  requisicao.recebida  /buyTicket
10:48:59.517  airlineshub  requisicao.recebida  /flight?flight=IMD200&day=2026-12-05
10:48:59.518  imdtravel  chamada.saida  dep=airlineshub  /flight  status=200  ms=3.9
10:48:59.518  airlineshub  resposta.enviada  /flight?flight=IMD200&day=2026-12-05  status=200  ms=1
10:48:59.522  exchange  requisicao.recebida  /convert
10:48:59.522  exchange  falha.disparada
10:48:59.523  exchange  falha.corrupcao  variante=absurdo rateEnviado=5.5E+4
10:48:59.523  exchange  falha.aplicada
10:48:59.524  imdtravel  chamada.saida  dep=exchange  /convert  status=200  ms=3.6
10:48:59.524  exchange  resposta.enviada  /convert  status=200  ms=1
10:48:59.525  imdtravel  resposta.enviada  /buyTicket  status=503  ms=10.7
-- corpo da resposta:
{"error":"dependency-unavailable"}
```
