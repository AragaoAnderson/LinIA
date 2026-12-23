#!/bin/bash
# Gera a ISO do LinIA. Precisa rodar como root em um Debian 13.
#
# Uso: scripts/gerar-iso.sh [pasta de trabalho]
#   IAS=livres deixa de fora as ferramentas de IA que não têm licença livre.
#   ZFS=nao deixa de fora o módulo ZFS, cuja distribuição já compilado é discutida.
set -euo pipefail

RAIZ=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
TRABALHO=${1:-/var/tmp/linia-iso}
VERSAO=$(tr -d '[:space:]' < "$RAIZ/VERSAO")
ISO="linia-$VERSAO-amd64.iso"

if [ "$(id -u)" -ne 0 ]; then
    echo "Execute como root." >&2
    exit 1
fi
if ! command -v lb >/dev/null; then
    echo "Instale o live-build: apt install live-build" >&2
    exit 1
fi

# Só reaproveita uma pasta criada por este script.
if [ -e "$TRABALHO" ] && [ ! -e "$TRABALHO/.linia-iso" ]; then
    echo "A pasta $TRABALHO já existe e não foi criada por este script." >&2
    exit 1
fi
mkdir -p "$TRABALHO"
touch "$TRABALHO/.linia-iso"
cd "$TRABALHO"

# Mantém o cache de pacotes e descarta o resto da geração anterior.
if [ -d config ]; then
    lb clean
    rm -rf auto config
fi
cp -r "$RAIZ/iso/auto" "$RAIZ/iso/config" .
find config -name __pycache__ -prune -exec rm -r {} +
# Permissões fixas: em uma pasta do Windows, tudo aparece liberado para escrita.
find auto config -type d -exec chmod 755 {} +
find auto config -type f -exec chmod 644 {} +
chmod 755 auto/config config/hooks/normal/*.hook.* config/includes.chroot/usr/local/bin/* \
    config/includes.chroot/etc/initramfs-tools/hooks/linia \
    config/includes.chroot/usr/local/lib/linia/{servico,reparo,agente,mcp}.py \
    config/includes.chroot/usr/local/lib/linia/{agente,atendente,ocultar,cifra}.sh config/includes.chroot/usr/local/lib/linia/{abrir,fechado}/*
echo "$VERSAO" > config/includes.chroot/etc/linia-versao
install -D -m 644 "$RAIZ/interface/index.html" config/includes.chroot/usr/local/share/linia/index.html
"$RAIZ/scripts/preparar-freebsd.sh" "$PWD/config/includes.chroot/usr/local/share/linia/freebsd.iso"
"$RAIZ/scripts/preparar-ias.sh" "$PWD/config/includes.chroot/opt/linia-ia" "${IAS:-todas}"

[ "${ZFS:-sim}" = sim ] || rm config/hooks/normal/1200-linia-zfs.hook.chroot

# NIVEL=3 gera mais rápido, com uma ISO um pouco maior. Útil para testes.
lb config --chroot-squashfs-compression-level "${NIVEL:-15}"
lb build

mkdir -p "$RAIZ/dist"
cp linia-amd64.hybrid.iso "$RAIZ/dist/$ISO"
cd "$RAIZ/dist"
sha256sum "$ISO" > "$ISO.sha256"
echo "ISO gerada: dist/$ISO"
if [ "${IAS:-todas}" = todas ]; then
    echo "Ela inclui programas proprietários. Antes de distribuir, veja docs/decisoes/0002-login-e-agentes.md."
fi
if [ "${ZFS:-sim}" = sim ]; then
    echo "Ela inclui o módulo ZFS compilado. Antes de distribuir, veja docs/decisoes/0008-discos-criptografados-e-zfs.md."
fi
