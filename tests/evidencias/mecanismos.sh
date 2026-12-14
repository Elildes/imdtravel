#!/usr/bin/env bash
#
# mecanismos.sh — para cada mecanismo de tolerância, acha nos logs de uma rodada uma compra
# (pelo X-Correlation-Id) em que ele agiu na FAULT-TOLERANT, e a mesma falha na BASELINE.
#
# Uso:   tests/evidencias/mecanismos.sh tests/evidencias/saidas/<rodada>
# Gera:  <rodada>/mecanismos-em-acao.md   (e mostra na tela)
#
# Só lê arquivos (logs/*.jsonl, compras/, brutos/, mecanismos.txt). Requer jq, awk.

set -u
export LC_ALL=C

R="${1:?uso: mecanismos.sh <diretorio-da-rodada>}"
B="$R/baseline"
F="$R/fault-tolerant"
for d in "$B" "$F"; do [ -d "$d/logs" ] || { echo "falta $d/logs" >&2; exit 2; }; done

# Primeiro cid de compra (não de leitura nem de /status) que satisfaz um filtro jq nos logs.
achar() {   # $1 = dir da versão, $2 = filtro jq sobre um evento
    cat "$1"/logs/*.jsonl | jq -r "select((.cid // \"\") | test(\"-[0-9]{3}\$\")) | select($2) | .cid" 2>/dev/null \
        | head -n 1
}

# Compras cujo corpo de resposta satisfaz um filtro jq; devolve o primeiro cid.
achar_resposta() {   # $1 = dir da versão, $2 = filtro jq sobre o corpo
    awk -F'\t' 'NR > 1 { print $1 "\t" $2 }' "$1/compras.tsv" | while IFS="$(printf '\t')" read -r n cid; do
        if jq -e "$2" "$1/compras/$n.json" >/dev/null 2>&1; then echo "$cid"; break; fi
    done
}

# O caminho de uma compra pelos logs dos quatro serviços, e a resposta que o cliente recebeu.
trilha() {   # $1 = dir da versão, $2 = cid
    local n
    [ -z "$2" ] && { echo "_(nenhuma compra com essa falha nesta rodada)_"; return; }
    n="$(awk -F'\t' -v c="$2" '$2 == c { print $1 }' "$1/compras.tsv")"
    echo "\`X-Correlation-Id: $2\` — resposta $(awk -F'\t' -v c="$2" '$2 == c { print "HTTP " $4 " em " $5 " s" }' "$1/compras.tsv")"
    echo
    echo '```text'
    cat "$1"/logs/*.jsonl | jq -sr --arg cid "$2" '
        [ .[] | select(.cid == $cid) ] | sort_by(.ts)[]
        | [ .ts[11:23], .svc, .event,
            (if .path then .path else empty end),
            (if .dependency then "dep=\(.dependency)" else empty end),
            (if .url then (.url | sub("^https?://[^/]+"; "")) else empty end),
            (if .status then "status=\(.status)" else empty end),
            (if .statusOmitido then "statusOmitido=\(.statusOmitido)" else empty end),
            (if .error then "error=\(.error)" else empty end),
            (if .variante then "variante=\(.variante) rateEnviado=\(.rateEnviado)" else empty end),
            (if (.ms // 0) > 0 then "ms=\(.ms)" else empty end) ]
        | join("  ")'
    if [ -n "$n" ] && [ -s "$1/compras/$n.json" ]; then
        echo "-- corpo da resposta:"
        jq -c '{status: (.status // .outcome // null), error, degradations, valueUSD, valueBRL, rate, bonus} | with_entries(select(.value != null))' \
            "$1/compras/$n.json" 2>/dev/null || cat "$1/compras/$n.json"
    fi
    echo '```'
}

secao() {   # $1 = título, $2 = texto, $3 = cid FT, $4 = cid BASELINE
    echo
    echo "## $1"
    echo
    echo "$2"
    echo
    echo "**FAULT-TOLERANT** — $(trilha "$F" "$3")"
    echo
    echo "**BASELINE**, mesma falha — $(trilha "$B" "$4")"
}

{
    echo "# Mecanismos em ação — rodada $(basename "$R")"
    echo
    echo "Cada seção mostra uma compra da FAULT-TOLERANT em que o mecanismo agiu e uma compra da"
    echo "BASELINE que sofreu a mesma falha. As linhas vêm dos logs dos quatro serviços, ligadas pelo"
    echo "\`X-Correlation-Id\`. Gerado por \`tests/evidencias/mecanismos.sh\`."

    secao "P1 — Tempo limite por chamada dentro do prazo total (Realistic Threshold)" \
        "Falha de Tempo no \`GET /flight\`: o IMDTravel desiste da chamada no tempo limite (\`chamada.falhou\`, \`ReadTimeout\`) e segue, em vez de esperar a janela inteira." \
        "$(achar "$F" '.svc == "imdtravel" and .event == "chamada.falhou" and ((.url // "") | test("/flight"))')" \
        "$(achar "$B" '.svc == "imdtravel" and (.event | test("^chamada\\.")) and ((.url // "") | test("/flight")) and ((.ms // 0) > 1000)')"

    secao "P2 — Validação da taxa (Complete Parameter Checking)" \
        "Falha de Resposta no \`GET /convert\`: a taxa corrompida (\`falha.corrupcao\`) é recusada e trocada pela última válida (\`exchange-cache\`) ou pela de contingência (\`exchange-fallback\`). Nenhum valor inválido chega à venda." \
        "$(achar "$F" '.svc == "exchange" and .event == "falha.corrupcao"')" \
        "$(achar "$B" '.svc == "exchange" and .event == "falha.corrupcao"')"

    secao "P3 e P4 — Venda sem resposta: nada de repetir, e resposta honesta (Limit Retries + Marked Data)" \
        "Falha de Omissão no \`POST /sell\`: o AirlinesHub vende mas não responde (\`resposta.omitida\`). A FAULT-TOLERANT chama o \`/sell\` uma vez só, responde 200 com \`sale-outcome-unknown\` e registra a venda como incerta em \`/sales\`." \
        "$(achar "$F" '.svc == "airlineshub" and .event == "resposta.omitida" and ((.path // "") | test("/sell"))')" \
        "$(achar "$B" '.svc == "airlineshub" and .event == "resposta.omitida" and ((.path // "") | test("/sell"))')"

    secao "P5 — Bônus adiado e reenviado (Defer Work + Riding Over Transients)" \
        "Crash do Fidelity no \`POST /bonus\`: a compra conclui com \`bonus-pending\` e o bônus fica na outbox; o worker reenvia (\`bonus.retentativa.agendada\`) até \`bonus.entregue\`." \
        "$(achar "$F" '.svc == "imdtravel" and (.event | test("^bonus\\.(retentativa|entregue)"))')" \
        "$(achar "$B" '.svc == "fidelity" and (.event | test("^falha\\.(aplicada|crash)|^resposta\\.omitida"))')"

    secao "P6 — Último dado bom (Checkpoint)" \
        "Sem resposta do \`GET /flight\` a tempo, o preço vem do último guardado (\`flight-cache\`) ou da fórmula do catálogo (\`flight-catalog\`)." \
        "$(achar_resposta "$F" '(.degradations // []) | any(test("^flight-"))')" \
        "$(achar "$B" '.svc == "imdtravel" and (.event | test("^chamada\\.")) and ((.url // "") | test("/flight")) and ((.ms // 0) > 1000)')"

    echo
    echo "## P7 — Circuit breaker (Circuit Breaker / Quarantine)"
    echo
    echo "O disjuntor não escreve no log; o estado aparece no \`GET /status\`, amostrado a cada segundo durante a carga:"
    echo
    echo '```text'
    sed -n '/^Estado dos circuit breakers/,$p' "$F/mecanismos.txt" | tail -n +2
    echo '```'
    echo
    echo "Com o disjuntor aberto, a compra falha na hora, sem chamar a dependência (no log abaixo não há \`chamada.*\` para ela):"
    echo
    trilha "$F" "$(achar_resposta "$F" '.error == "dependency-unavailable"')"
} > "$R/mecanismos-em-acao.md"

cat "$R/mecanismos-em-acao.md"
