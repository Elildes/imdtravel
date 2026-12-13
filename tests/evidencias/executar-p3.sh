#!/usr/bin/env bash
#
# executar-p3.sh — a execução completa da Parte 3: BASELINE e depois FAULT-TOLERANT, com os
# mesmos parâmetros (parametros.env), as quatro falhas ligadas e estado limpo em cada uma.
#
# Uso:   tests/evidencias/executar-p3.sh
#        COMPRAS=20 ESTABILIZACAO_S=10 tests/evidencias/executar-p3.sh      # ensaio rápido
#
# As saídas ficam em tests/evidencias/saidas/<rodada>/{baseline,fault-tolerant}/.
# Este script só executa e mede. A comparação e o relatório vêm depois.

set -u
cd "$(dirname "$0")/.." || exit 2

# shellcheck disable=SC1091
. evidencias/parametros.env
export P3_RODADA="${P3_RODADA:-$(date +%Y%m%d-%H%M%S)}"

echo "Rodada $P3_RODADA — $COMPRAS compras, $CONCORRENCIA simultâneas"
echo "Falhas: flight p=$FAULT_FLIGHT_P/$FAULT_FLIGHT_TTL_SEC s · sell p=$FAULT_SELL_P/$FAULT_SELL_TTL_SEC s · convert p=$FAULT_CONVERT_P/$FAULT_CONVERT_TTL_SEC s · bonus p=$FAULT_BONUS_P/$FAULT_BONUS_TTL_SEC s"

for versao in BASELINE FAULT-TOLERANT; do
    evidencias/executar-versao.sh "$versao" || { echo "A execução de $versao falhou; parando." >&2; exit 1; }
done

echo
echo "Concluído. Saídas em tests/evidencias/saidas/$P3_RODADA/"
