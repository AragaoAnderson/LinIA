#!/bin/bash
# Cria um disco com Debian dentro de um volume LUKS2 com LVM, como o instalador faz, e
# deixa o kernel sem initramfs. A senha é "resgate do mar".
#
# Uso (como root): testes/criar-disco-luks.sh <arquivo.img>
set -euo pipefail

IMAGEM=${1:?informe o arquivo de saída}
PASTA=$(mktemp -d)
LACO=""
CIFRA=linia-teste-luks
LVM=()
limpar() {
    umount -R "$PASTA" 2>/dev/null || true
    vgchange "${LVM[@]}" -qq -an teste 2>/dev/null || true
    cryptsetup close "$CIFRA" 2>/dev/null || true
    [ -z "$LACO" ] || losetup -d "$LACO"
    rmdir "$PASTA"
}
trap limpar EXIT
export LVM_SUPPRESS_FD_WARNINGS=1
! vgs teste > /dev/null 2>&1 || { echo "já existe um grupo LVM chamado teste"; exit 1; }

rm -f "$IMAGEM"
truncate -s 4G "$IMAGEM"
printf 'label: gpt\nsize=1M, type=21686148-6449-6E6F-744E-656564454649\nsize=500M\ntype=L\n' | sfdisk -q "$IMAGEM"
LACO=$(losetup --find --show --partscan "$IMAGEM")
for _ in $(seq 50); do [ ! -b "${LACO}p3" ] || break; sleep 0.1; done
# A exigência de memória é a de um computador comum: 1 GB.
printf 'resgate do mar' | cryptsetup luksFormat -q --type luks2 --pbkdf argon2id --pbkdf-memory 1048576 \
    --pbkdf-force-iterations 4 --pbkdf-parallel 1 --key-file - "${LACO}p3"
printf 'resgate do mar' | cryptsetup open --key-file - "${LACO}p3" "$CIFRA"
# Só enxerga o disco de teste, nunca os outros discos do computador.
LVM=(--config "devices { filter=[\"a|^/dev/mapper/$CIFRA\$|\", \"r|.*|\"] use_devicesfile=0 } activation { udev_sync=0 udev_rules=0 verify_udev_operations=1 }")
pvcreate "${LVM[@]}" -qq -y "/dev/mapper/$CIFRA"
vgcreate "${LVM[@]}" -qq teste "/dev/mapper/$CIFRA"
lvcreate "${LVM[@]}" -qq -y -L 2800M -n raiz teste
lvcreate "${LVM[@]}" -qq -y -L 100M -n casa teste
mkfs.ext4 -q "${LACO}p2"
mkfs.ext4 -q /dev/teste/raiz
mkfs.ext4 -q /dev/teste/casa
mount /dev/teste/casa "$PASTA"
mkdir "$PASTA/ana"
echo SEGREDO > "$PASTA/ana/carta"
umount "$PASTA"
mount /dev/teste/raiz "$PASTA"
mkdir "$PASTA/boot"
mount "${LACO}p2" "$PASTA/boot"

debootstrap --variant=minbase --include=systemd-sysv,udev,initramfs-tools,linux-image-amd64,grub-pc,lvm2,cryptsetup-initramfs \
    trixie "$PASTA" http://deb.debian.org/debian > "$IMAGEM.log"
printf '/dev/mapper/teste-raiz / ext4 errors=remount-ro 0 1\nUUID=%s /boot ext4 defaults 0 2\n/dev/mapper/teste-casa /home ext4 defaults 0 2\n' \
    "$(blkid -s UUID -o value "${LACO}p2")" > "$PASTA/etc/fstab"
echo "cifrado UUID=$(blkid -s UUID -o value "${LACO}p3") none luks" > "$PASTA/etc/crypttab"
echo teste > "$PASTA/etc/hostname"
sed -i 's/^GRUB_CMDLINE_LINUX=.*/GRUB_CMDLINE_LINUX="console=ttyS0 console=tty0"/; s/^GRUB_CMDLINE_LINUX_DEFAULT=.*/GRUB_CMDLINE_LINUX_DEFAULT=""/
s/^GRUB_TIMEOUT=.*/GRUB_TIMEOUT=1/' "$PASTA/etc/default/grub"
for virtual in dev proc sys; do mount --rbind --make-rslave "/$virtual" "$PASTA/$virtual"; done
chroot "$PASTA" grub-install --target=i386-pc "$LACO" >> "$IMAGEM.log" 2>&1

# Defeitos
rm -f "$PASTA"/boot/initrd.img-*
echo "# menu incompleto" > "$PASTA/boot/grub/grub.cfg"
echo "disco pronto: $IMAGEM"
