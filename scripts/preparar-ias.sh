#!/bin/bash
# Baixa as ferramentas oficiais das IAs para dentro da ISO, sem modificações.
# Assim, a pessoa escolhe a IA e já entra na conta, sem esperar download.
#
# Uso (como root): scripts/preparar-ias.sh <pasta de saída> [todas|livres]
#   todas:  Claude Code, Codex, Antigravity e OpenCode. Para uma ISO de uso próprio.
#   livres: só Codex e OpenCode, que têm licença livre. As outras são baixadas na hora.
# Veja docs/decisoes/0002-login-e-agentes.md antes de distribuir uma ISO.
set -euo pipefail

SAIDA=${1:?informe a pasta de saída}
QUAIS=${2:-todas}
CACHE=/var/cache/linia/ias
declare -A INSTALAR=(
    [codex]="curl -fsSL https://chatgpt.com/codex/install.sh | sh"
    [opencode]="curl -fsSL https://opencode.ai/v2/install | bash"
    [claude]="curl -fsSL https://claude.ai/install.sh | bash"
    [agy]="curl -fsSL https://antigravity.google/cli/install.sh | bash"
)
case "$QUAIS" in
    todas) LISTA=(codex opencode claude agy) ;;
    livres) LISTA=(codex opencode) ;;
    *) echo "Use 'todas' ou 'livres'." >&2; exit 1 ;;
esac

# Os instaladores rodam sem privilégios, cada um em uma pasta própria, e sem
# terminal, porque alguns param para fazer perguntas.
baixar() {
    local nome=$1 casa="$CACHE/$1"
    # Reaproveita o que foi baixado nas últimas 24 horas.
    [ -z "$(find "$casa/pronto" -mmin -1440 2> /dev/null)" ] || return 0
    rm -rf "$casa"
    install -d -o nobody -g nogroup "$casa" "$casa/tmp"
    if ! (cd "$casa" && setsid --wait setpriv --reuid=nobody --regid=nogroup --clear-groups env -i HOME="$casa" TMPDIR="$casa/tmp" \
        PATH=/usr/bin:/bin LANG=C.UTF-8 bash -o pipefail -c "${INSTALAR[$nome]}") > "$CACHE/$nome.log" 2>&1 < /dev/null; then
        tail -5 "$CACHE/$nome.log" >&2
        return 1
    fi
    touch "$casa/pronto"
}

mkdir -p "$CACHE"
chmod 755 "$CACHE"
ESPERA=()
for nome in "${LISTA[@]}"; do
    baixar "$nome" &
    ESPERA+=($!)
done
for processo in "${ESPERA[@]}"; do
    wait "$processo"
done

rm -rf "$SAIDA"
mkdir -p "$SAIDA"
for nome in "${LISTA[@]}"; do
    for pasta in .local/bin .opencode/bin; do
        origem="$CACHE/$nome/$pasta/$nome"
        [ -e "$origem" ] && break
    done
    origem=$(readlink -e "$origem")
    if [ "$nome" = codex ]; then
        # O Codex usa outros arquivos da própria pasta.
        cp -r "$(dirname "$(dirname "$origem")")" "$SAIDA/codex.d"
        ln -s codex.d/bin/codex "$SAIDA/codex"
    else
        cp "$origem" "$SAIDA/$nome"
    fi
done
chown -R root:root "$SAIDA"
chmod -R u=rwX,go=rX "$SAIDA"
date +%s > "$SAIDA/data"
for nome in "${LISTA[@]}"; do
    versao=$(cd / && setpriv --reuid=nobody --regid=nogroup --clear-groups env -i HOME="$CACHE/$nome" PATH=/usr/bin:/bin \
        timeout 60 "$SAIDA/$nome" --version < /dev/null 2> /dev/null | head -n 1)
    echo "$nome ${versao:?o programa $nome não abriu}"
done | tee "$SAIDA/versoes"
