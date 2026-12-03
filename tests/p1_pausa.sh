#!/usr/bin/env bash
#
# p1_pausa.sh — P1 com uma dependência pausada (docker compose pause).
#
# Pausa cada dependência, uma por vez, faz algumas compras e mostra status e tempo.
# A P1 exige que nenhuma compra responda depois de 5000 ms, inclusive nesse caso.
#
# Uso: bash tests/p1_pausa.sh [compras]   (padrão: 4 compras por dependência)
set -u
cd "$(dirname "$0")/.."

COMPRAS="${1:-4}"
IMDTRAVEL="http://localhost:${IMDTRAVEL_HOST_PORT:-8080}"
PRAZO=5.0
ACIMA=0

for svc in airlineshub exchange fidelity; do
    docker compose pause "$svc" >/dev/null 2>&1
    echo "== $svc pausado"
    for i in $(seq "$COMPRAS"); do
        saida="$(curl -s --max-time 30 -w '\n%{http_code} %{time_total}' -X POST "$IMDTRAVEL/buyTicket" \
            -H 'Content-Type: application/json' \
            -d '{"flight":"IMD300","day":"2026-12-06","user":"p1-pausa"}')"
        corpo="$(echo "$saida" | head -n 1)"
        read -r status tempo <<<"$(echo "$saida" | tail -n 1)"
        resumo="$(echo "$corpo" | jq -c '.degradations // .error' 2>/dev/null)"
        dentro="ok"
        if awk -v t="$tempo" -v p="$PRAZO" 'BEGIN { exit !(t >= p) }'; then
            dentro="ACIMA DO PRAZO"; ACIMA=$((ACIMA + 1))
        fi
        printf '   %s  HTTP %s  %8.3fs  %-14s %s\n' "$i" "$status" "$tempo" "$dentro" "$resumo"
    done
    docker compose unpause "$svc" >/dev/null 2>&1
    sleep 3
done

echo
if [ "$ACIMA" -eq 0 ]; then
    echo "P1 ok: nenhuma compra passou de ${PRAZO}s"
else
    echo "P1 FALHOU: $ACIMA compra(s) passaram de ${PRAZO}s"
    exit 1
fi
