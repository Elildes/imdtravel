#!/usr/bin/env bash
#
# carga.sh — dispara N compras com concorrência fixa contra um IMDTravel já no ar e grava,
# para cada compra, o código HTTP, o tempo total e um detalhe (erro ou degradação).
#
# Uso:   carga.sh <url-do-imdtravel> <diretorio-de-saida> <prefixo-do-cid> <usuario>
# Lê do ambiente: COMPRAS CONCORRENCIA INTERVALO_S VOO DIA MAX_TIME_COMPRA   (veja parametros.env)
# Gera:  <saida>/compras.tsv   n  cid  epoch-inicio  http  tempo_s  detalhe
#        <saida>/compras/<n>.json   corpo bruto de cada resposta
#
# Não conhece versão nenhuma: é o MESMO procedimento para BASELINE e FAULT-TOLERANT.
# O curl tem --max-time só para o script não ficar preso: resposta que não chega nesse
# prazo vira código 000 ("sem resposta").
#
# Requer: curl, jq. Compatível com o bash 3.2 do macOS.

set -u
export LC_ALL=C

IMD="${1:?uso: carga.sh <url> <saida> <prefixo-cid> <usuario>}"
DIR="${2:?}"
PREFIXO="${3:?}"
USUARIO="${4:?}"
COMPRAS="${COMPRAS:-100}"
CONCORRENCIA="${CONCORRENCIA:-10}"
INTERVALO_S="${INTERVALO_S:-0.5}"
VOO="${VOO:-IMD200}"
DIA="${DIA:-2026-12-05}"
MAX_TIME_COMPRA="${MAX_TIME_COMPRA:-120}"

mkdir -p "$DIR/compras"

disparar() {
    local n="$1" cid inicio r
    cid="${PREFIXO}-$(printf '%03d' "$n")"
    inicio="$(date +%s)"
    r="$(curl -s --max-time "$MAX_TIME_COMPRA" -o "$DIR/compras/$n.json" \
            -w '%{http_code} %{time_total}' \
            -X POST "$IMD/buyTicket" -H 'Content-Type: application/json' \
            -H "X-Correlation-Id: $cid" \
            -d "{\"flight\":\"$VOO\",\"day\":\"$DIA\",\"user\":\"$USUARIO\"}")"
    [ -z "$r" ] && r="000 0"
    echo "$n $cid $inicio $r" > "$DIR/compras/$n.res"
}

# Uma compra começa a cada INTERVALO_S, desde que haja vaga entre as CONCORRENCIA em andamento.
# O subshell isola o `wait`: espera só as compras, não outros processos do chamador.
(
    i=1
    while [ "$i" -le "$COMPRAS" ]; do
        while [ "$(jobs -rp | wc -l | tr -d ' ')" -ge "$CONCORRENCIA" ]; do sleep 0.1; done
        disparar "$i" &
        sleep "$INTERVALO_S"
        i=$(( i + 1 ))
    done
    wait
)

detalhe() {   # $1 = código HTTP, $2 = arquivo do corpo
    if [ "$1" = "000" ]; then echo "sem-resposta"; return; fi
    jq -r 'if type == "object" then
             (if .error then .error
              elif ((.degradations // []) | length) > 0 then (.degradations | join(","))
              else "ok" end)
           else "corpo-nao-json" end' "$2" 2>/dev/null || echo "corpo-nao-json"
}

printf 'n\tcid\tinicio\thttp\ttempo_s\tdetalhe\n' > "$DIR/compras.tsv"
n=1
while [ "$n" -le "$COMPRAS" ]; do
    if [ -f "$DIR/compras/$n.res" ]; then
        read -r _ cid inicio codigo tempo < "$DIR/compras/$n.res"
    else
        cid="${PREFIXO}-$(printf '%03d' "$n")"; inicio=0; codigo=000; tempo=0
    fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$n" "$cid" "$inicio" "$codigo" "$tempo" \
        "$(detalhe "$codigo" "$DIR/compras/$n.json")" >> "$DIR/compras.tsv"
    n=$(( n + 1 ))
done
