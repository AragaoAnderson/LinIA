#!/bin/bash
# Cria um disco com Debian e defeitos comuns depois de uma atualização: pacote
# instalado pela metade, kernel sem initramfs, menu do GRUB sem o Linux e fstab com um disco que não existe.
#
# Uso (como root): testes/criar-disco-linux.sh <arquivo.img>
set -euo pipefail

IMAGEM=${1:?informe o arquivo de saída}
PASTA=$(mktemp -d)
LACO=""
limpar() {
    umount -R "$PASTA" 2>/dev/null || true
    [ -z "$LACO" ] || losetup -d "$LACO"
    rmdir "$PASTA"
}
trap limpar EXIT

rm -f "$IMAGEM"
truncate -s 3G "$IMAGEM"
echo "2048,,L,*" | sfdisk -q "$IMAGEM"
LACO=$(losetup --find --show --partscan "$IMAGEM")
mkfs.ext4 -q -L SISTEMA "${LACO}p1"
mount "${LACO}p1" "$PASTA"

debootstrap --variant=minbase --include=systemd-sysv,udev,initramfs-tools,linux-image-amd64,grub-pc \
    trixie "$PASTA" http://deb.debian.org/debian > "$IMAGEM.log"
echo "UUID=$(blkid -s UUID -o value "${LACO}p1") / ext4 errors=remount-ro 0 1" > "$PASTA/etc/fstab"
echo teste > "$PASTA/etc/hostname"
sed -i 's/^GRUB_CMDLINE_LINUX=.*/GRUB_CMDLINE_LINUX="console=ttyS0"/; s/^GRUB_TIMEOUT=.*/GRUB_TIMEOUT=1/' "$PASTA/etc/default/grub"
for virtual in dev proc sys; do mount --rbind --make-rslave "/$virtual" "$PASTA/$virtual"; done
chroot "$PASTA" grub-install --target=i386-pc "$LACO" >> "$IMAGEM.log" 2>&1
chroot "$PASTA" update-grub >> "$IMAGEM.log" 2>&1

# Defeitos
rm -f "$PASTA"/boot/initrd.img-*
echo "UUID=00000000-dead-beef-0000-000000000000 /dados ext4 defaults 0 2" >> "$PASTA/etc/fstab"
echo "# menu incompleto" > "$PASTA/boot/grub/grub.cfg"
# O kmod ficou pela metade. Sem ele, não dá para recriar o initramfs.
rm -f "$PASTA/usr/bin/kmod"
sed -i '/^Package: kmod$/,/^$/s/^Status: .*/Status: install reinstreq half-installed/' "$PASTA/var/lib/dpkg/status"
echo "disco pronto: $IMAGEM"
