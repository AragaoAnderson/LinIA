#!/bin/bash
# Prepara o FreeBSD mínimo usado na oficina para reparar pfSense e parecidos.
# Baixa a imagem oficial, confere o SHA-256 e troca o início do instalador pelo atendente da oficina.
#
# Uso: scripts/preparar-freebsd.sh <arquivo de saída.iso>
set -euo pipefail

SAIDA=$(realpath -m "${1:?informe o arquivo de saída}")
VERSAO=15.2
NOME="FreeBSD-$VERSAO-RELEASE-amd64-bootonly.iso"
FONTE="https://download.freebsd.org/releases/amd64/amd64/ISO-IMAGES/$VERSAO"
CACHE=${CACHE:-/var/cache/linia}

mkdir -p "$CACHE" "$(dirname "$SAIDA")"
cd "$CACHE"
curl -fsSL -o "$NOME.sha256" "$FONTE/CHECKSUM.SHA256-FreeBSD-$VERSAO-RELEASE-amd64"
ESPERADO=$(sed -n "s/^SHA256 ($NOME) = //p" "$NOME.sha256")
[ "${#ESPERADO}" -eq 64 ] || { echo "SHA-256 oficial não encontrado." >&2; exit 1; }
if ! echo "$ESPERADO  $NOME" | sha256sum --check --status 2> /dev/null; then
    curl -fsSL "$FONTE/$NOME.xz" | xz -d > "$NOME"
    echo "$ESPERADO  $NOME" | sha256sum --check --quiet
fi

# A imagem fica como a original, exceto pelo início do instalador. No lugar dele,
# entra um carregador do atendente, que a oficina entrega em um disco auxiliar.
PASTA=$(mktemp -d)
trap 'rm -rf "$PASTA"' EXIT
NOVO="$PASTA/rc.local"
cat > "$NOVO" <<'FIM'
#!/bin/sh
mount -t tmpfs tmpfs /tmp
tr -d '\0' < /dev/vtbd0 > /tmp/atendente.sh
exec sh /tmp/atendente.sh
FIM
read -r INICIO TAMANHO < <(xorriso -indev "$NOME" -find /etc/rc.local -exec report_lba -- 2> /dev/null |
    sed -n "s/^File data lba: *0 , *\([0-9]*\) , *[0-9]* , *\([0-9]*\) .*/\1 \2/p")
if [ "$(stat -c %s "$NOVO")" -gt "$TAMANHO" ]; then
    echo "O atendente não cabe no espaço do instalador ($TAMANHO bytes)." >&2
    exit 1
fi
cp "$NOME" "$SAIDA"
CARREGADOR=$(stat -c %s "$NOVO")
{ cat "$NOVO"; printf "%$((TAMANHO - CARREGADOR))s" ''; } |
    dd of="$SAIDA" bs=2048 seek="$INICIO" conv=notrunc status=none
xorriso -osirrox on -indev "$SAIDA" -extract /etc/rc.local "$PASTA/conferir" 2> /dev/null
head -c "$(stat -c %s "$NOVO")" "$PASTA/conferir" | cmp - "$NOVO"
echo "FreeBSD $VERSAO pronto: $SAIDA"
