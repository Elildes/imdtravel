#!/usr/bin/env bash
#
# analisar.sh — transforma as saídas brutas de UMA execução nas medidas da spec (seção 3.3).
#
# Uso:   tests/evidencias/analisar.sh tests/evidencias/saidas/<rodada>/<versao>
# Lê:    parametros-usados.env, compras.tsv, brutos/balanco-{imediato,final}.json,
#        brutos/status-timeline.tsv, logs/*.jsonl
# Gera:  medidas.json        todas as medidas, em JSON (insumo da comparação, que vem depois)
#        resumo.txt          as mesmas medidas, legíveis
#        falhas-injetadas.txt   prova de que cada falha aconteceu (eventos nos logs das dependências)
#        mecanismos.txt      eventos do IMDTravel e transições dos circuit breakers (/status)
#        exemplos-cid.txt    o caminho, pelos logs, de uma compra de cada tipo de resultado
#
# Pode ser rodado de novo, quantas vezes for preciso, sem subir nada: só lê arquivos.
# NÃO compara versões: cada execução é analisada sozinha.
#
# Requer: jq, awk, sort. Compatível com o bash 3.2 do macOS.

set -u
export LC_ALL=C

D="${1:?uso: analisar.sh <diretorio-da-execucao>}"
[ -f "$D/compras.tsv" ] || { echo "sem $D/compras.tsv" >&2; exit 2; }
# shellcheck disable=SC1090,SC1091
. "$D/parametros-usados.env"

# ---------------------------------------------------------------- 1. compras e tempos
TENTADAS="$(awk -F'\t' 'NR>1' "$D/compras.tsv" | wc -l | tr -d ' ')"

CODIGOS="$(awk -F'\t' 'NR>1 { c[$4]++ } END { for (k in c) print k, c[k] }' "$D/compras.tsv" \
    | jq -Rn '[inputs | split(" ") | {(.[0]): (.[1] | tonumber)}] | add // {}')"
CODIGOS="$(jq -c '{"200":0,"201":0,"400":0,"404":0,"409":0,"500":0,"502":0,"503":0,"504":0,"000":0} + .' <<<"$CODIGOS")"

# Tempos das compras que receberam resposta (código != 000), ordenados.
awk -F'\t' 'NR>1 && $4 != "000" { print $5 }' "$D/compras.tsv" | sort -n > "$D/.tempos"
COM_RESPOSTA="$(wc -l < "$D/.tempos" | tr -d ' ')"
if [ "$COM_RESPOSTA" -gt 0 ]; then
    MEDIO="$(awk '{ s += $1 } END { printf "%.3f", s / NR }' "$D/.tempos")"
    IDX95="$(awk -v n="$COM_RESPOSTA" 'BEGIN { i = int(0.95 * n); if (i < 0.95 * n) i++; if (i < 1) i = 1; print i }')"
    P95="$(sed -n "${IDX95}p" "$D/.tempos")"       # nearest-rank
    MAXIMO="$(tail -n 1 "$D/.tempos")"
else
    MEDIO=null; P95=null; MAXIMO=null
fi
rm -f "$D/.tempos"

# "Passou do prazo total": respondeu depois de PRAZO_MS ou nem respondeu.
ACIMA="$(awk -F'\t' -v p="$PRAZO_MS" 'NR>1 && ($4 == "000" || $5 * 1000 > p) { n++ } END { print n + 0 }' "$D/compras.tsv")"
SEM_RESPOSTA="$(jq -r '.["000"]' <<<"$CODIGOS")"

# ---------------------------------------------------------------- 2. balanços
# Um balanço = estoque, /sales, pontos do Fidelity e /status num instante.
balanco() {   # $1 = arquivo brutos/balanco-<momento>.json
    [ -f "$1" ] || { echo null; return; }
    jq -c --arg u "$USUARIO" '
        def tol: 0.001;
        . as $b
        | [ $b.sales | .. | objects | select(.user? == $u) ] as $v
        | (if ($b.assentosDepois | type) == "number" then $b.assentosAntes - $b.assentosDepois else null end) as $cons
        | ($v | length) as $reg
        | ([ $v[] | select((.status // "confirmed") == "confirmed") ] | length) as $conf
        | ([ $v[] | select(.status == "unknown") ] | length) as $inc
        | ([ $v[] | select(
              ((.valueBRL | type) != "number") or ((.valueUSD | type) != "number")
              or (.valueUSD <= 0) or (.valueBRL <= 0)
              or ((.valueBRL / .valueUSD) < ($b.exchangeMin - tol))
              or ((.valueBRL / .valueUSD) > ($b.exchangeMax + tol)) ) ] | length) as $inv
        | (($b.points // null) | if type == "object" then (.entries // null) else null end
              | if . == null then null else length end) as $cred
        | {
            momento: $b.momento,
            assentosConsumidos: $cons,
            vendasRegistradas: $reg,
            vendasConfirmadas: $conf,
            vendasIncertas: $inc,
            vendasComValorInvalido: $inv,
            assentosSemLinhaEmSales: (if $cons == null then null else ([$cons - $reg, 0] | max) end),
            assentosSemVendaConfirmada: (if $cons == null then null else ([$cons - $conf, 0] | max) end),
            bonusDevidos: $cons,
            bonusDevidosPorVendaConfirmada: $conf,
            bonusCreditados: $cred,
            bonusDevidosMenosCreditados: (if $cons == null or $cred == null then null else $cons - $cred end),
            outbox: (($b.status // null) | if type == "object" then .bonusOutbox else null end)
          }' "$1"
}
IMEDIATO="$(balanco "$D/brutos/balanco-imediato.json")"
FINAL="$(balanco "$D/brutos/balanco-final.json")"

# ---------------------------------------------------------------- 3. medidas.json
jq -n \
    --arg versao "$VERSAO" --arg commit "${COMMIT:-?}" --arg rodada "$RODADA" \
    --argjson tentadas "$TENTADAS" --argjson codigos "$CODIGOS" \
    --argjson comResposta "$COM_RESPOSTA" --argjson medio "$MEDIO" --argjson p95 "$P95" \
    --argjson maximo "$MAXIMO" --argjson acima "$ACIMA" --argjson prazoMs "$PRAZO_MS" \
    --argjson imediato "$IMEDIATO" --argjson final "$FINAL" \
    --argjson estab "$(cat "$D/brutos/estabilizacao-s.txt" 2>/dev/null || echo "$ESTABILIZACAO_S")" \
    --argjson params "$(jq -Rn '[inputs | select(test("^[A-Z_]+=")) | capture("^(?<k>[A-Z_]+)=(?<v>.*)$") | {(.k): .v}] | add' < "$D/parametros-usados.env")" '
    {
      versao: $versao, commit: $commit, rodada: $rodada,
      parametros: $params,
      comprasTentadas: $tentadas,
      comprasConcluidas201: $codigos["201"],
      comprasIncertas200: $codigos["200"],
      respostasPorCodigo: $codigos,
      tempoRespostaS: { comResposta: $comResposta, medio: $medio, p95: $p95, maximo: $maximo },
      prazoTotalMs: $prazoMs,
      comprasAcimaDoPrazoTotal: $acima,
      estabilizacaoS: $estab,
      balancoImediato: $imediato,
      balancoFinal: $final
    }' > "$D/medidas.json"

# ---------------------------------------------------------------- 4. resumo.txt
{
    echo "Versão: $VERSAO (commit ${COMMIT:-?})   rodada: $RODADA"
    echo
    printf '%-52s %s\n' "Compras tentadas" "$TENTADAS"
    printf '%-52s %s\n' "Compras concluídas (201)" "$(jq -r '.["201"]' <<<"$CODIGOS")"
    printf '%-52s %s\n' "Compras incertas (200, outcome unknown)" "$(jq -r '.["200"]' <<<"$CODIGOS")"
    printf '%-52s %s\n' "Respostas por código" \
        "$(jq -r 'to_entries | map(select(.value > 0) | "\(if .key == "000" then "sem resposta" else .key end)=\(.value)") | join("  ")' <<<"$CODIGOS")"
    printf '%-52s %s\n' "Tempo de resposta (s): médio / p95 / máximo" \
        "$(jq -rn --argjson m "$MEDIO" --argjson p "$P95" --argjson x "$MAXIMO" --arg n "$COM_RESPOSTA" '"\($m) / \($p) / \($x)  (só as \($n) com resposta)"')"
    printf '%-52s %s\n' "Compras que passaram do prazo total (${PRAZO_MS} ms)" "$ACIMA  (inclui $SEM_RESPOSTA sem resposta)"
    for momento in imediato final; do
        b="$IMEDIATO"; [ "$momento" = final ] && b="$FINAL"
        echo
        if [ "$momento" = imediato ]; then
            echo "Balanço logo depois da carga (Fidelity de volta, sem espera):"
        else
            echo "Balanço final (depois de $(cat "$D/brutos/estabilizacao-s.txt" 2>/dev/null || echo "$ESTABILIZACAO_S")s de estabilização):"
        fi
        jq -r '
            "  Assentos consumidos no AirlinesHub ........ \(.assentosConsumidos)",
            "  Linhas em /sales (do usuário da execução) . \(.vendasRegistradas)  (confirmadas \(.vendasConfirmadas), incertas \(.vendasIncertas))",
            "  Vendas com valor inválido em /sales ....... \(.vendasComValorInvalido)",
            "  Assentos consumidos sem linha em /sales ... \(.assentosSemLinhaEmSales)",
            "  Assentos consumidos sem venda confirmada .. \(.assentosSemVendaConfirmada)",
            "  Bônus devidos × creditados ................ \(.bonusDevidos) × \(.bonusCreditados)  (diferença \(.bonusDevidosMenosCreditados); devidos = assentos consumidos)",
            "  Bônus de vendas confirmadas ............... \(.bonusDevidosPorVendaConfirmada)",
            "  Outbox de bônus (/status) ................. \(.outbox // "não existe nesta versão")"' <<<"$b"
    done
} > "$D/resumo.txt"

# ---------------------------------------------------------------- 5. falhas injetadas
{
    echo "Eventos de injeção nos logs das dependências (prova de que cada falha aconteceu)."
    echo "Contagem por serviço e evento:"
    for s in airlineshub exchange fidelity; do
        [ -f "$D/logs/$s.jsonl" ] || continue
        jq -r --arg s "$s" 'select(.event | test("^falha\\.|^resposta\\.omitida$")) | "\($s)\t\(.event)"' "$D/logs/$s.jsonl"
    done | sort | uniq -c | awk '{ printf "  %5d  %-12s %s\n", $1, $2, $3 }'
    echo
    echo "Janelas abertas (falha.disparada), com o instante e o fim previsto:"
    for s in airlineshub exchange fidelity; do
        [ -f "$D/logs/$s.jsonl" ] || continue
        jq -r --arg s "$s" 'select(.event == "falha.disparada")
            | "  \(.ts[11:23])  \($s)  \(.endpoint // .path // "")  fimJanela=\(.fimJanela[11:23] // "-")"' "$D/logs/$s.jsonl"
    done | sort
} > "$D/falhas-injetadas.txt"

# ---------------------------------------------------------------- 6. mecanismos
{
    echo "Eventos do log do IMDTravel ligados a mecanismos de tolerância (contagem):"
    if [ -f "$D/logs/imdtravel.jsonl" ]; then
        jq -r 'select(.event | test("^chamada\\.falhou$|^bonus\\.|^cache\\.|^erro\\."))
               | [.event, (.dependency // ""), (.error // "")] | map(select(. != "")) | join("  ")' \
            "$D/logs/imdtravel.jsonl" | sort | uniq -c | awk '{ $1 = sprintf("  %5d ", $1); print }'
    fi
    echo
    echo "Estado dos circuit breakers, amostrado em GET /status (só as mudanças):"
    if [ -f "$D/brutos/status-timeline.tsv" ] \
       && awk -F'\t' '$2 == "200" { f = 1 } END { exit !f }' "$D/brutos/status-timeline.tsv"; then
        awk -F'\t' '$2 == "200" { print $1 "\t" $3 }' "$D/brutos/status-timeline.tsv" \
            | jq -Rc 'split("\t") | { t: (.[0] | tonumber), d: (.[1] | fromjson | {status, dependencies, bonusOutbox}) }' \
            | jq -sr '. as $a | [ range(0; length) | select(. == 0 or $a[.].d != $a[. - 1].d) | $a[.] ]
                      | .[] | "  \(.t | strftime("%H:%M:%S"))  status=\(.d.status)  \(.d.dependencies | tojson)  outbox=\(.d.bonusOutbox | tojson)"'
    else
        echo "  GET /status não existe nesta versão (nenhuma resposta 200 durante a carga)."
    fi
} > "$D/mecanismos.txt"

# ---------------------------------------------------------------- 7. exemplos por cid
{
    echo "Para cada tipo de resultado, o caminho da primeira compra pelos logs (X-Correlation-Id)."
    echo "Linhas: hora  serviço  evento  detalhes"
    awk -F'\t' 'NR > 1 { k = $4 " " $6; if (!(k in v)) { v[k] = 1; print $2 "\t" k } }' "$D/compras.tsv" | head -n 12 \
    | while IFS="$(printf '\t')" read -r cid tipo; do
        echo
        echo "== $tipo   (cid $cid)"
        cat "$D"/logs/*.jsonl 2>/dev/null | jq -sr --arg cid "$cid" '
            [ .[] | select(.cid == $cid) ] | sort_by(.ts)[]
            | [ .ts[11:23], .svc, .event,
                (if .path then .path else empty end),
                (if .dependency then "dep=\(.dependency)" else empty end),
                (if .status then "status=\(.status)" else empty end),
                (if .statusOmitido then "statusOmitido=\(.statusOmitido)" else empty end),
                (if .error then "error=\(.error)" else empty end),
                (if .variante then "variante=\(.variante) rateEnviado=\(.rateEnviado)" else empty end),
                (if (.ms // 0) > 0 then "ms=\(.ms)" else empty end) ]
            | "   " + join("  ")'
    done
} > "$D/exemplos-cid.txt"

cat "$D/resumo.txt"
