#!/bin/bash
# Liga a ISO em uma máquina virtual e confere, com os serviços e usuários reais,
# que a IA só mexe na cópia e que só a pessoa grava e desfaz.
#
# Uso (como root): testes/testar-permissoes.sh <arquivo.iso> <disco.img> <pasta de saída>
set -euo pipefail

ISO=${1:?informe a ISO}
ORIGINAL=${2:?informe o disco criado por criar-disco-linux.sh}
SAIDA=${3:?informe a pasta de saída}
AQUI=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$SAIDA"
cd "$SAIDA"

cp --sparse=always "$ORIGINAL" linux.img
mkdir -p roteiro
cp "$AQUI/reparo-na-vm.py" roteiro/
truncate -s 16M roteiro.img
truncate -s 0 raid.img
truncate -s 64M raid.img
mkfs.ext4 -q -F -L ROTEIRO -d roteiro roteiro.img
xorriso -osirrox on -indev "$ISO" -extract /live live 2> /dev/null
KERNEL=(live/vmlinuz-*)
INITRD=(live/initrd.img-*)

VM=(qemu-system-x86_64 -m 4096 -smp 2 -display none -no-reboot -monitor none)
[ ! -w /dev/kvm ] || VM+=(-enable-kvm -cpu host)

timeout 2400 "${VM[@]}" -nic none -serial file:reparo.log -kernel "${KERNEL[0]}" -initrd "${INITRD[0]}" \
    -append "boot=live components username=linia live-config.nocomponents=sudo,policykit,locales,tzdata,keyboard-configuration console=ttyS0 systemd.run=\"/bin/sh -c 'mount -o ro -L ROTEIRO /mnt; exec python3 /mnt/reparo-na-vm.py >/dev/ttyS0 2>&1'\"" \
    -drive "if=virtio,format=raw,file=linux.img" \
    -drive "if=virtio,format=raw,readonly=on,file=roteiro.img" \
    -drive "if=virtio,format=raw,file=raid.img" \
    -device qemu-xhci -drive "if=none,id=pendrive,format=raw,readonly=on,file=$ISO" -device usb-storage,drive=pendrive
grep -aE '^(OK|FALHA|TESTE)' reparo.log || true
grep -qa '^TESTE COMPLETO' reparo.log || { tail -c 4000 reparo.log; exit 1; }
