#!/bin/bash
# Conserta um disco defeituoso com a ISO, em uma máquina virtual, e depois liga
# o próprio disco para confirmar que o Linux volta a iniciar.
#
# Uso (como root): testes/testar-reparo.sh <arquivo.iso> <disco.img> <pasta de saída>
set -euo pipefail

ISO=${1:?informe a ISO}
ORIGINAL=${2:?informe o disco criado por criar-disco-linux.sh}
SAIDA=${3:?informe a pasta de saída}
AQUI=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$SAIDA"
cd "$SAIDA"

cp --sparse=always "$ORIGINAL" linux.img
truncate -s 0 windows.img roteiro.img
truncate -s 600M windows.img
printf 'label: gpt\nsize=100M, type=U, name=EFI\ntype=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, name=WINDOWS\n' | sfdisk -q windows.img
mkdir -p roteiro
cp "$AQUI/reparo-na-vm.py" roteiro/
truncate -s 16M roteiro.img
mkfs.ext4 -q -F -L ROTEIRO -d roteiro roteiro.img
xorriso -osirrox on -indev "$ISO" -extract /live live 2> /dev/null
KERNEL=(live/vmlinuz-*)
INITRD=(live/initrd.img-*)

VM=(qemu-system-x86_64 -m 2048 -smp 2 -display none -no-reboot -monitor none)
[ ! -w /dev/kvm ] || VM+=(-enable-kvm -cpu host)

# Liga só o disco e espera o pedido de login na porta serial.
ligar_disco() {
    timeout "$2" "${VM[@]}" -nic none -drive "if=virtio,format=raw,snapshot=on,file=linux.img" -serial "file:$1" || true
    grep -qa 'teste login:' "$1"
}

if ligar_disco antes.log 25; then
    echo "FALHA: o disco deveria estar com defeito." >&2
    exit 1
fi
echo "OK: o disco não inicia antes do reparo"

timeout 600 "${VM[@]}" -nic none -serial file:reparo.log -kernel "${KERNEL[0]}" -initrd "${INITRD[0]}" \
    -append "boot=live components username=linia live-config.nocomponents=sudo,policykit,locales,tzdata,keyboard-configuration console=ttyS0 systemd.run=\"/bin/sh -c 'mount -o ro -L ROTEIRO /mnt; exec python3 /mnt/reparo-na-vm.py >/dev/ttyS0 2>&1'\"" \
    -drive "if=virtio,format=raw,file=linux.img" -drive "if=virtio,format=raw,file=windows.img" \
    -drive "if=virtio,format=raw,readonly=on,file=roteiro.img" \
    -device qemu-xhci -drive "if=none,id=pendrive,format=raw,readonly=on,file=$ISO" -device usb-storage,drive=pendrive
grep -aE '^(OK|FALHA|TESTE)' reparo.log || true
grep -qa '^TESTE COMPLETO' reparo.log || { tail -c 4000 reparo.log; exit 1; }

ligar_disco depois.log 60 || { echo "FALHA: o Linux não iniciou depois do reparo." >&2; tail -c 1500 depois.log; exit 1; }
echo "OK: o Linux voltou a iniciar pelo próprio disco"
