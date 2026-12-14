#!/usr/bin/env bash
#
# comparar.sh — monta a tabela da seção 3.3 da spec, BASELINE ao lado de FAULT-TOLERANT, a
# partir dos medidas.json de uma rodada.
#
# Uso:   tests/evidencias/comparar.sh tests/evidencias/saidas/<rodada>
# Gera:  <rodada>/comparacao.md   (e mostra na tela)
#
# Só lê arquivos: pode ser rodado de novo sem subir nada. Requer jq.

set -u
export LC_ALL=C

R="${1:?uso: comparar.sh <diretorio-da-rodada>}"
B="$R/baseline/medidas.json"
F="$R/fault-tolerant/medidas.json"
for f in "$B" "$F"; do [ -f "$f" ] || { echo "falta $f (rode analisar.sh antes)" >&2; exit 2; }; done

jq -rn --slurpfile b "$B" --slurpfile f "$F" '
  ($b[0]) as $B | ($f[0]) as $F |
  def v(x): if x == null then "—" elif (x | type) == "number" then (x * 1000 | round / 1000 | tostring) else (x | tostring) end;
  def cod(m): m.respostasPorCodigo as $c
    | ["200","201","409","500","502","503","504","000"]
    | map(select(($c[.] // 0) > 0) | "\(if . == "000" then "sem resposta" else . end): \($c[.])")
    | join(" · ");
  def t(m): m.tempoRespostaS | "\(v(.medio)) / \(v(.p95)) / \(v(.maximo))";
  def lin(nome; x; y): "| \(nome) | \(x) | \(y) |";
  "# Comparação BASELINE × FAULT-TOLERANT — rodada \($B.rodada)",
  "",
  "Parâmetros (iguais nas duas): \($B.parametros.COMPRAS) compras, \($B.parametros.CONCORRENCIA) simultâneas no máximo, uma a cada \($B.parametros.INTERVALO_S // "0") s, \($B.parametros.CATALOG_SEATS) assentos;",
  "falhas: flight p=\($B.parametros.FAULT_FLIGHT_P) ttl=\($B.parametros.FAULT_FLIGHT_TTL_SEC)s · sell p=\($B.parametros.FAULT_SELL_P) ttl=\($B.parametros.FAULT_SELL_TTL_SEC)s · convert p=\($B.parametros.FAULT_CONVERT_P) ttl=\($B.parametros.FAULT_CONVERT_TTL_SEC)s · bonus p=\($B.parametros.FAULT_BONUS_P) ttl=\($B.parametros.FAULT_BONUS_TTL_SEC)s.",
  "",
  "Commits: BASELINE `\($B.commit[0:7])` · FAULT-TOLERANT `\($F.commit[0:7])`. Balanço final depois da estabilização: \($B.estabilizacaoS // $B.parametros.ESTABILIZACAO_S) s na BASELINE, \($F.estabilizacaoS // $F.parametros.ESTABILIZACAO_S) s na FAULT-TOLERANT (mínimo \($B.parametros.ESTABILIZACAO_S) s; mais, até \($B.parametros.ESTABILIZACAO_MAX_S // "—") s, enquanto o `/status` mostrar bônus pendente).",
  "",
  "| Medida | BASELINE | FAULT-TOLERANT |",
  "|---|---|---|",
  lin("Compras tentadas"; $B.comprasTentadas; $F.comprasTentadas),
  lin("Compras concluídas (201)"; $B.comprasConcluidas201; $F.comprasConcluidas201),
  lin("Compras incertas (200, `outcome: unknown`)"; v($B.comprasIncertas200); v($F.comprasIncertas200)),
  lin("Respostas por código"; cod($B); cod($F)),
  lin("Tempo de resposta (s): médio / p95 / máximo"; t($B); t($F)),
  lin("Compras acima do prazo total (\($B.prazoTotalMs) ms)"; $B.comprasAcimaDoPrazoTotal; $F.comprasAcimaDoPrazoTotal),
  lin("Vendas com valor inválido em `/sales`"; v($B.balancoFinal.vendasComValorInvalido); v($F.balancoFinal.vendasComValorInvalido)),
  lin("Assentos consumidos"; v($B.balancoFinal.assentosConsumidos); v($F.balancoFinal.assentosConsumidos)),
  lin("Assentos consumidos sem linha em `/sales`"; v($B.balancoFinal.assentosSemLinhaEmSales); v($F.balancoFinal.assentosSemLinhaEmSales)),
  lin("Assentos consumidos sem venda confirmada"; v($B.balancoFinal.assentosSemVendaConfirmada); v($F.balancoFinal.assentosSemVendaConfirmada)),
  lin("Bônus devidos (assentos) × creditados"; "\(v($B.balancoFinal.bonusDevidos)) × \(v($B.balancoFinal.bonusCreditados))"; "\(v($F.balancoFinal.bonusDevidos)) × \(v($F.balancoFinal.bonusCreditados))"),
  lin("Bônus de vendas confirmadas × creditados"; "\(v($B.balancoFinal.bonusDevidosPorVendaConfirmada)) × \(v($B.balancoFinal.bonusCreditados))"; "\(v($F.balancoFinal.bonusDevidosPorVendaConfirmada)) × \(v($F.balancoFinal.bonusCreditados))"),
  lin("Bônus creditados logo após a carga (antes da estabilização)"; v($B.balancoImediato.bonusCreditados); v($F.balancoImediato.bonusCreditados))
' | tee "$R/comparacao.md"
