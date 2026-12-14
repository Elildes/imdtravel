# Comparação BASELINE × FAULT-TOLERANT — rodada final-20261214-0746

Parâmetros (iguais nas duas): 100 compras, 10 simultâneas no máximo, uma a cada 0.5 s, 500 assentos;
falhas: flight p=0.10 ttl=3s · sell p=0.10 ttl=5s · convert p=0.20 ttl=0s · bonus p=0.25 ttl=8s.

Commits: BASELINE `1dc3fb8` · FAULT-TOLERANT `d46dd11`. Balanço final depois da estabilização: 40 s na BASELINE, 120 s na FAULT-TOLERANT (mínimo 40 s; mais, até 120 s, enquanto o `/status` mostrar bônus pendente).

| Medida | BASELINE | FAULT-TOLERANT |
|---|---|---|
| Compras tentadas | 100 | 100 |
| Compras concluídas (201) | 6 | 32 |
| Compras incertas (200, `outcome: unknown`) | 0 | 29 |
| Respostas por código | 201: 6 · 500: 94 | 200: 29 · 201: 32 · 503: 39 |
| Tempo de resposta (s): médio / p95 / máximo | 2.067 / 5.022 / 7.512 | 0.871 / 1.645 / 1.911 |
| Compras acima do prazo total (5000 ms) | 7 | 0 |
| Vendas com valor inválido em `/sales` | 1 | 0 |
| Assentos consumidos | 97 | 61 |
| Assentos consumidos sem linha em `/sales` | 91 | 0 |
| Assentos consumidos sem venda confirmada | 91 | 29 |
| Bônus devidos (assentos) × creditados | 97 × 6 | 61 × 27 |
| Bônus de vendas confirmadas × creditados | 6 × 6 | 32 × 27 |
| Bônus creditados logo após a carga (antes da estabilização) | 6 | 7 |
