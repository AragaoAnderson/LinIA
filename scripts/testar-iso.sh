#!/bin/bash
# Liga a ISO como pendrive em uma máquina virtual, captura a tela e confere
# se o disco interno continuou idêntico.
#
# Uso: scripts/testar-iso.sh <uefi|bios> <arquivo.iso> <pasta de saída> [limite em segundos]
set -euo pipefail

MODO=${1:?informe uefi ou bios}
ISO=${2:?informe o arquivo da ISO}
SAIDA=${3:?informe a pasta de saída}
LIMITE=${4:-240}

mkdir -p "$SAIDA"
DISCO="$SAIDA/disco-$MODO.img"
TELA="$SAIDA/tela-$MODO"

truncate -s 256M "$DISCO"
mkfs.ext4 -q -F -L DADOS "$DISCO"
ANTES=$(sha256sum "$DISCO" | cut -d' ' -f1)

ARGS=(-m 2048 -smp 2 -display none -vga std -no-reboot
    -drive "if=none,id=pendrive,format=raw,readonly=on,file=$ISO"
    -device qemu-xhci -device "usb-storage,drive=pendrive,bootindex=0"
    -drive "if=none,id=interno,format=raw,file=$DISCO"
    -device "virtio-blk-pci,drive=interno,bootindex=1"
    -nic "user,model=virtio-net-pci" -monitor stdio)
if [ -w /dev/kvm ]; then
    ARGS+=(-enable-kvm -cpu host)
fi

case "$MODO" in
    uefi)
        # Firmware com as chaves da Microsoft e o Secure Boot ligado.
        cp /usr/share/OVMF/OVMF_VARS_4M.ms.fd "$SAIDA/vars.fd"
        ARGS+=(-machine "q35,smm=on"
            -global "driver=cfi.pflash01,property=secure,value=on"
            -drive "if=pflash,format=raw,unit=0,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.secboot.fd"
            -drive "if=pflash,format=raw,unit=1,file=$SAIDA/vars.fd")
        ;;
    bios) ARGS+=(-machine q35) ;;
    *) echo "Modo inválido: $MODO" >&2; exit 1 ;;
esac

# O último ponto da imagem fica no rodapé da interface, que tem uma cor própria.
# Ela não aparece durante o carregador nem nas mensagens do boot.
esperar_tela() {
    sleep 15
    while [ "$SECONDS" -lt "$LIMITE" ]; do
        echo "screendump $TELA-boot.ppm"
        sleep 2
        if [ "$(tail -c 3 "$TELA-boot.ppm" 2>/dev/null | od -An -t x1 | tr -d " ")" = "07485e" ]; then
            echo "$SECONDS" > "$TELA-tempo.txt"
            sleep 3
            break
        fi
    done
    echo "screendump $TELA-inicio.png -f png"
}

rm -f "$TELA"-*
SECONDS=0
{
    esperar_tela
    # Aceita o primeiro idioma e espera a tela de rede.
    echo "sendkey ret"
    sleep 12
    echo "screendump $TELA-rede.png -f png"
    # Com o cabo conectado, continua para a escolha da IA.
    echo "sendkey ret"
    sleep 4
    echo "screendump $TELA-ia.png -f png"
    sleep 1
    echo "quit"
} | qemu-system-x86_64 "${ARGS[@]}" > "$SAIDA/qemu-$MODO.log" 2>&1

if [ ! -f "$TELA-tempo.txt" ]; then
    echo "FALHA ($MODO): a tela inicial não apareceu em $LIMITE segundos." >&2
    exit 1
fi

DEPOIS=$(sha256sum "$DISCO" | cut -d' ' -f1)
if [ "$ANTES" != "$DEPOIS" ]; then
    echo "FALHA ($MODO): o disco interno foi alterado." >&2
    exit 1
fi
echo "$MODO: tela inicial em até $(cat "$TELA-tempo.txt") s e disco interno intacto. Confira as telas em $TELA-*.png"
