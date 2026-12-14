#!/usr/bin/env bash
#
# executar-versao.sh — executa UMA versão do IMDTravel (tag BASELINE ou FAULT-TOLERANT) com
# as quatro falhas ligadas, e guarda as evidências em tests/evidencias/saidas/<rodada>/<versao>/.
#
# Uso:   tests/evidencias/executar-versao.sh BASELINE
#        tests/evidencias/executar-versao.sh FAULT-TOLERANT
#
# Variáveis opcionais:
#   MANTER=1        não derruba os containers no fim (para inspecionar à mão)
#   P3_RODADA=...   nome da pasta da rodada (executar-p3.sh usa o mesmo nas duas versões)
#   Qualquer parâmetro de parametros.env (COMPRAS, CONCORRENCIA, FAULT_*...).
#
# O que o script faz, igual nas duas versões:
#   1. cria um git worktree da tag em tests/evidencias/.worktrees/ (o seu diretório de trabalho
#      não muda de branch e nenhum código é editado);
#   2. gera um compose de sobreposição com as imagens parte2 das dependências, o estoque e as
#      oito variáveis FAULT_* idênticas, e sobe tudo do zero (down -v: sem estado anterior);
#   3. confere que a injeção de falhas está ativa (4 eventos falha.configurada nos logs);
#   4. dispara as compras (carga.sh) enquanto amostra GET /status a cada segundo;
#   5. espera o Fidelity voltar, tira o balanço "imediato", espera ESTABILIZACAO_S e tira o
#      balanço "final" (estoque, /sales, pontos, /status);
#   6. guarda os logs dos quatro serviços e roda analisar.sh;
#   7. derruba os containers e o volume.
#
# Requer: docker compose v2, git, curl, jq, awk. Compatível com o bash 3.2 do macOS.

set -u
export LC_ALL=C

uso() { sed -n '3,30p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }
die() { echo "ERRO: $*" >&2; exit 1; }
titulo() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
linha()  { printf '   %s\n' "$*"; }

VERSAO="${1:-}"
case "$VERSAO" in
    BASELINE)       SLUG=baseline ;;
    FAULT-TOLERANT) SLUG=fault-tolerant ;;
    -h|--help)      uso 0 ;;
    *)              echo "versão desconhecida: '${VERSAO}' (use BASELINE ou FAULT-TOLERANT)" >&2; uso 2 ;;
esac

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT" || exit 2

for dep in docker git curl jq awk sort; do
    command -v "$dep" >/dev/null 2>&1 || die "falta o comando: $dep"
done
docker compose version >/dev/null 2>&1 || die "precisa do Docker Compose v2 (docker compose)"
git rev-parse --git-dir >/dev/null 2>&1 || die "rode dentro do repositório git do projeto"

# Nada herdado do terminal que mude o compose ou o projeto.
unset COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES

# shellcheck disable=SC1091
. "$ROOT/tests/evidencias/parametros.env"

RODADA="${P3_RODADA:-$(date +%Y%m%d-%H%M%S)}"
SAIDA="$ROOT/tests/evidencias/saidas/$RODADA/$SLUG"
WT="$ROOT/tests/evidencias/.worktrees/$SLUG"
PROJ="imdtravel-p3-$SLUG"
IMD="http://localhost:${IMDTRAVEL_HOST_PORT}"
USUARIO="p3-$SLUG-$(date +%s)"
CID_PREFIXO="p3-$SLUG-$RODADA"
SERVICOS="airlineshub exchange fidelity imdtravel"
SAMPLER_PID=""
LIMPO=0

mkdir -p "$SAIDA/brutos" "$SAIDA/logs"

dc() { docker compose -p "$PROJ" -f "$WT/docker-compose.yml" -f "$SAIDA/docker-compose.p3.yml" "$@"; }

limpar() {
    [ "$LIMPO" = 1 ] && return
    LIMPO=1
    rm -f "$SAIDA/brutos/.amostrando"
    [ -n "$SAMPLER_PID" ] && kill "$SAMPLER_PID" 2>/dev/null
    if [ "${MANTER:-0}" != 1 ] && [ -f "$SAIDA/docker-compose.p3.yml" ]; then
        dc down -v --remove-orphans >/dev/null 2>&1
    fi
}
trap 'limpar' EXIT
trap 'echo; echo "interrompido"; exit 130' INT TERM

# --- 1. a versão: um worktree da tag -----------------------------------------------------
titulo "Versão $VERSAO"
git rev-parse -q --verify "refs/tags/$VERSAO^{commit}" >/dev/null \
    || die "a tag $VERSAO não existe neste clone (git fetch --tags)"
COMMIT="$(git rev-parse "refs/tags/$VERSAO^{commit}")"
if [ -d "$WT" ]; then
    git -C "$WT" checkout -q -f --detach "$VERSAO" || die "não consegui posicionar o worktree em $VERSAO"
else
    git worktree add -q --detach "$WT" "$VERSAO" || die "não consegui criar o worktree de $VERSAO"
fi
[ -f "$WT/docker-compose.yml" ] || die "a tag $VERSAO não tem docker-compose.yml na raiz"
linha "tag $VERSAO = commit ${COMMIT}"
linha "saídas em ${SAIDA#"$ROOT"/}"

# --- 2. compose de sobreposição: o que é IGUAL nas duas versões --------------------------
cat > "$SAIDA/docker-compose.p3.yml" <<YML
# Gerado por executar-versao.sh. Só sobrepõe o que precisa ser idêntico nas duas versões:
# imagens das dependências, estoque e as oito variáveis FAULT_*. O resto vem do
# docker-compose.yml da tag $VERSAO, sem edição.
services:
  airlineshub:
    image: gibeonufrn/imdtravel-airlineshub:${TAG_DEPENDENCIAS}
    environment:
      CATALOG_SEATS: "${CATALOG_SEATS}"
      FAULT_FLIGHT_P: "${FAULT_FLIGHT_P}"
      FAULT_FLIGHT_TTL_SEC: "${FAULT_FLIGHT_TTL_SEC}"
      FAULT_SELL_P: "${FAULT_SELL_P}"
      FAULT_SELL_TTL_SEC: "${FAULT_SELL_TTL_SEC}"
  exchange:
    image: gibeonufrn/imdtravel-exchange:${TAG_DEPENDENCIAS}
    environment:
      FAULT_CONVERT_P: "${FAULT_CONVERT_P}"
      FAULT_CONVERT_TTL_SEC: "${FAULT_CONVERT_TTL_SEC}"
  fidelity:
    image: gibeonufrn/imdtravel-fidelity:${TAG_DEPENDENCIAS}
    environment:
      FAULT_BONUS_P: "${FAULT_BONUS_P}"
      FAULT_BONUS_TTL_SEC: "${FAULT_BONUS_TTL_SEC}"
  imdtravel:
    image: imdtravel-local:p3-${SLUG}
YML

{
    echo "VERSAO=$VERSAO"
    echo "COMMIT=$COMMIT"
    echo "RODADA=$RODADA"
    echo "USUARIO=$USUARIO"
    for v in COMPRAS CONCORRENCIA INTERVALO_S VOO DIA CATALOG_SEATS \
             FAULT_FLIGHT_P FAULT_FLIGHT_TTL_SEC FAULT_SELL_P FAULT_SELL_TTL_SEC \
             FAULT_CONVERT_P FAULT_CONVERT_TTL_SEC FAULT_BONUS_P FAULT_BONUS_TTL_SEC \
             PRAZO_MS MAX_TIME_COMPRA ESTABILIZACAO_S ESTABILIZACAO_MAX_S STATUS_INTERVALO_S \
             TAG_DEPENDENCIAS IMDTRAVEL_HOST_PORT; do
        eval "echo \"$v=\${$v}\""
    done
} > "$SAIDA/parametros-usados.env"

dc config -q 2>"$SAIDA/config-erro.log" || { cat "$SAIDA/config-erro.log" >&2; die "o compose da tag $VERSAO não é válido com a sobreposição"; }
rm -f "$SAIDA/config-erro.log"
SERVICOS_DO_COMPOSE="$(dc config --services | sort | tr '\n' ' ')"
for s in $SERVICOS; do
    case " $SERVICOS_DO_COMPOSE" in *" $s "*) ;; *) die "o compose da tag $VERSAO não tem o serviço '$s' (tem: $SERVICOS_DO_COMPOSE)";; esac
done

# --- 3. estado limpo e subida -----------------------------------------------------------
titulo "Subindo do zero (containers e volume recriados)"
dc down -v --remove-orphans >/dev/null 2>&1
if docker ps --format '{{.Names}} {{.Ports}}' | grep -q ":${IMDTRAVEL_HOST_PORT}->"; then
    die "a porta ${IMDTRAVEL_HOST_PORT} já está em uso por outro container. Derrube o outro sistema (docker compose down) ou use IMDTRAVEL_HOST_PORT=9090."
fi
linha "docker compose up --build --wait (o build do IMDTravel pode levar alguns minutos)"
dc up -d --build --wait >"$SAIDA/up.log" 2>&1 || { tail -n 25 "$SAIDA/up.log" >&2; die "os serviços não subiram; veja ${SAIDA#"$ROOT"/}/up.log"; }

CONFIGURADAS="$(dc logs --no-log-prefix airlineshub exchange fidelity 2>/dev/null \
    | jq -Rn '[inputs | fromjson? | select(.event == "falha.configurada")] | length')"
[ "$CONFIGURADAS" = 4 ] \
    || die "esperava 4 eventos falha.configurada e achei $CONFIGURADAS: as dependências precisam ser as imagens ${TAG_DEPENDENCIAS} e as quatro falhas precisam ter p > 0"
linha "injeção ativa: 4 falhas configuradas (tempo, omissão, resposta, crash)"

ASSENTOS_ANTES="$(dc exec -T airlineshub printenv CATALOG_SEATS | tr -d '\r')"
EXCHANGE_MIN="$(dc exec -T exchange printenv EXCHANGE_MIN | tr -d '\r')"
EXCHANGE_MAX="$(dc exec -T exchange printenv EXCHANGE_MAX | tr -d '\r')"
linha "estoque inicial de $VOO em $DIA: $ASSENTOS_ANTES assentos; taxa válida: [$EXCHANGE_MIN, $EXCHANGE_MAX]"

# --- 4. a carga, com amostragem do /status -----------------------------------------------
amostrar_status() {
    local tmp="$SAIDA/brutos/.status.tmp" code
    while [ -f "$SAIDA/brutos/.amostrando" ]; do
        code="$(curl -s --max-time 2 -o "$tmp" -w '%{http_code}' "$IMD/status" 2>/dev/null)"
        printf '%s\t%s\t%s\n' "$(date +%s)" "${code:-000}" "$(jq -c . "$tmp" 2>/dev/null || echo null)" \
            >> "$SAIDA/brutos/status-timeline.tsv"
        sleep "$STATUS_INTERVALO_S"
    done
    rm -f "$tmp"
}
: > "$SAIDA/brutos/status-timeline.tsv"
touch "$SAIDA/brutos/.amostrando"
amostrar_status &
SAMPLER_PID=$!

titulo "Carga: $COMPRAS compras, $CONCORRENCIA simultâneas, $VOO em $DIA"
INICIO_CARGA="$(date +%s)"
"$ROOT/tests/evidencias/carga.sh" "$IMD" "$SAIDA" "$CID_PREFIXO" "$USUARIO"
linha "carga terminada em $(( $(date +%s) - INICIO_CARGA )) s"

rm -f "$SAIDA/brutos/.amostrando"
wait "$SAMPLER_PID" 2>/dev/null
SAMPLER_PID=""

# --- 5. balanços -------------------------------------------------------------------------
aguardar_fidelity() {
    local limite=$(( FAULT_BONUS_TTL_SEC + 30 )) espera=0
    until dc exec -T imdtravel curl -sf --max-time 2 http://fidelity:8080/health >/dev/null 2>&1; do
        sleep 1; espera=$(( espera + 1 ))
        if [ "$espera" -gt "$limite" ]; then linha "o Fidelity não voltou em ${espera}s"; return 1; fi
    done
}

# Conteúdo de um arquivo como JSON, ou null se estiver vazio ou inválido.
json_ou_null() {
    local j
    j="$(jq -c . "$1" 2>/dev/null)"
    [ -n "$j" ] && echo "$j" || echo null
}

tirar_balanco() {   # $1 = imediato | final
    local f="$SAIDA/brutos/balanco-$1" seats status
    # A leitura do estoque passa pelo GET /flight, que também pode sofrer Tempo: o limite é largo.
    seats="$(dc exec -T airlineshub curl -s --max-time 180 -H "X-Correlation-Id: ${CID_PREFIXO}-leitura-$1" \
        "http://localhost:8080/flight?flight=$VOO&day=$DIA" | jq -r '.seatsAvailable // empty' 2>/dev/null)"
    curl -s --max-time 30 "$IMD/sales" > "$f.sales.json"
    dc exec -T imdtravel curl -s --max-time 10 "http://fidelity:8080/points?user=$USUARIO" > "$f.points.json" 2>/dev/null
    : > "$f.status.json"
    status=null
    if [ "$(curl -s --max-time 10 -o "$f.status.json" -w '%{http_code}' "$IMD/status" 2>/dev/null)" = 200 ]; then
        status="$(json_ou_null "$f.status.json")"
    fi
    jq -n --arg momento "$1" --argjson antes "$ASSENTOS_ANTES" --argjson depois "${seats:-null}" \
          --argjson sales "$(json_ou_null "$f.sales.json")" \
          --argjson points "$(json_ou_null "$f.points.json")" --argjson status "$status" \
          --argjson min "$EXCHANGE_MIN" --argjson max "$EXCHANGE_MAX" '
        { momento: $momento, assentosAntes: $antes, assentosDepois: $depois, sales: $sales,
          points: $points, status: $status, exchangeMin: $min, exchangeMax: $max }' \
        > "$SAIDA/brutos/balanco-$1.json"
    rm -f "$f.sales.json" "$f.points.json" "$f.status.json"
}

titulo "Balanço imediato (esperando o Fidelity voltar do Crash)"
aguardar_fidelity
tirar_balanco imediato
titulo "Estabilização: ${ESTABILIZACAO_S}s (o reenvio de bônus, se houver, acontece aqui)"
sleep "$ESTABILIZACAO_S"
# Bônus ainda pendente na outbox (só existe na versão com GET /status): espera até ESTABILIZACAO_MAX_S.
espera="$ESTABILIZACAO_S"
while [ "$espera" -lt "$ESTABILIZACAO_MAX_S" ]; do
    pendentes="$(curl -s --max-time 5 "$IMD/status" 2>/dev/null | jq -r '.bonusOutbox.pending // 0' 2>/dev/null)"
    [ "${pendentes:-0}" -gt 0 ] 2>/dev/null || break
    sleep 5; espera=$(( espera + 5 ))
done
linha "balanço final após ${espera}s"
echo "$espera" > "$SAIDA/brutos/estabilizacao-s.txt"
aguardar_fidelity
tirar_balanco final

# --- 6. logs, contêineres e análise -------------------------------------------------------
titulo "Guardando logs e analisando"
for s in $SERVICOS; do
    dc logs --no-log-prefix "$s" > "$SAIDA/logs/$s.log" 2>&1
    jq -cR 'fromjson? // empty' "$SAIDA/logs/$s.log" > "$SAIDA/logs/$s.jsonl"
done
dc ps -a > "$SAIDA/containers.txt" 2>&1
{
    echo "versao=$VERSAO commit=$COMMIT data=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "scripts_branch=$(git -C "$ROOT" rev-parse --abbrev-ref HEAD) scripts_commit=$(git -C "$ROOT" rev-parse --short HEAD)"
    echo "scripts_arvore_suja=$(git -C "$ROOT" status --porcelain -- tests/evidencias ':!tests/evidencias/saidas' | wc -l | tr -d ' ') (0 = scripts exatamente como no commit)"
    docker version --format 'docker={{.Server.Version}}' 2>/dev/null
    docker compose version 2>/dev/null
    uname -a
} > "$SAIDA/ambiente.txt"

"$ROOT/tests/evidencias/analisar.sh" "$SAIDA"

limpar
titulo "Pronto: ${SAIDA#"$ROOT"/}"
