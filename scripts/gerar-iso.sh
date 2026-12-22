#!/bin/bash
# Gera a ISO do LinIA. Precisa rodar como root em um Debian 13.
#
# Uso: scripts/gerar-iso.sh [pasta de trabalho]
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
chmod 755 auto/config config/hooks/normal/*.hook.* config/includes.chroot/usr/local/bin/*
chmod 644 config/includes.chroot/etc/profile.d/*
echo "$VERSAO" > config/includes.chroot/etc/linia-versao

lb config
lb build

mkdir -p "$RAIZ/dist"
cp linia-amd64.hybrid.iso "$RAIZ/dist/$ISO"
cd "$RAIZ/dist"
sha256sum "$ISO" > "$ISO.sha256"
echo "ISO gerada: dist/$ISO"
