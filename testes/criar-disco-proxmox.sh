#!/bin/bash
# Cria um disco com Proxmox VE, nas partições e volumes que o instalador usa (LVM-thin),
# e quebra o sistema como uma atualização interrompida: kernel sem initramfs e sem menu do GRUB.
#
# Uso (como root): testes/criar-disco-proxmox.sh <arquivo.img>
# PACOTES="proxmox-ve postfix open-iscsi chrony" instala o Proxmox completo.
set -euo pipefail

IMAGEM=${1:?informe o arquivo de saída}
PASTA=$(mktemp -d)
LACO=""
LVM=()
limpar() {
    umount -R "$PASTA" 2>/dev/null || true
    vgchange "${LVM[@]}" -qq -an pve 2>/dev/null || true
    [ -z "$LACO" ] || losetup -d "$LACO"
    rm -f "$IMAGEM.gpg"
    rmdir "$PASTA"
}
trap limpar EXIT
export LVM_SUPPRESS_FD_WARNINGS=1
# O nome "pve" é o do instalador. Não mexe em um grupo que já exista neste computador.
! vgs pve > /dev/null 2>&1 || { echo "já existe um grupo LVM chamado pve"; exit 1; }

rm -f "$IMAGEM"
truncate -s 9G "$IMAGEM"
printf 'label: gpt\nfirst-lba: 34\nstart=34, size=1007K, type=21686148-6449-6E6F-744E-656564454649\nsize=256M, type=U\ntype=E6D6D379-F507-44C2-A23C-238F2A3DF928\n' | sfdisk -q "$IMAGEM"
LACO=$(losetup --find --show --partscan "$IMAGEM")
mkfs.vfat -F 32 "${LACO}p2" > /dev/null
# Só enxerga o disco de teste, nunca os outros discos do computador.
LVM=(--config "devices { filter=[\"a|^${LACO}p3\$|\", \"r|.*|\"] use_devicesfile=0 } activation { udev_sync=0 udev_rules=0 verify_udev_operations=1 }")
pvcreate "${LVM[@]}" -qq -y "${LACO}p3"
vgcreate "${LVM[@]}" -qq pve "${LACO}p3"
lvcreate "${LVM[@]}" -qq -y -L 256M -n swap pve
lvcreate "${LVM[@]}" -qq -y -L 6G -n root pve
lvcreate "${LVM[@]}" -qq -y -L 1G -T pve/data
lvcreate "${LVM[@]}" -qq -y -V 2G -T pve/data -n vm-100-disk-0
mkswap -q /dev/pve/swap
mkfs.ext4 -q /dev/pve/root
mount /dev/pve/root "$PASTA"

curl -fsSo "$IMAGEM.gpg" https://enterprise.proxmox.com/debian/proxmox-archive-keyring-trixie.gpg
echo "136673be77aba35dcce385b28737689ad64fd785a797e57897589aed08db6e45  $IMAGEM.gpg" | sha256sum -c --quiet
debootstrap --variant=minbase --include=systemd-sysv,udev,initramfs-tools,ca-certificates,lvm2,thin-provisioning-tools \
    trixie "$PASTA" http://deb.debian.org/debian > "$IMAGEM.log"
cp "$IMAGEM.gpg" "$PASTA/usr/share/keyrings/proxmox-archive-keyring.gpg"
chmod 644 "$PASTA/usr/share/keyrings/proxmox-archive-keyring.gpg"
echo "deb [signed-by=/usr/share/keyrings/proxmox-archive-keyring.gpg] http://download.proxmox.com/debian/pve trixie pve-no-subscription" \
    > "$PASTA/etc/apt/sources.list.d/pve.list"
printf '/dev/pve/root / ext4 errors=remount-ro 0 1\n/dev/pve/swap none swap sw 0 0\n' > "$PASTA/etc/fstab"
echo pve > "$PASTA/etc/hostname"
echo "192.0.2.10 pve.exemplo.test pve" >> "$PASTA/etc/hosts"
printf '#!/bin/sh\nexit 101\n' > "$PASTA/usr/sbin/policy-rc.d"
chmod 755 "$PASTA/usr/sbin/policy-rc.d"
for virtual in dev proc sys; do mount --rbind --make-rslave "/$virtual" "$PASTA/$virtual"; done
export DEBIAN_FRONTEND=noninteractive
read -ra MAIS <<< "${PACOTES:-}"
chroot "$PASTA" apt-get -qq update >> "$IMAGEM.log" 2>&1
chroot "$PASTA" apt-get -qq install -y --no-install-recommends grub-pc proxmox-default-kernel "${MAIS[@]}" >> "$IMAGEM.log" 2>&1
sed -i 's/^GRUB_CMDLINE_LINUX=.*/GRUB_CMDLINE_LINUX="console=ttyS0"/; s/^GRUB_TIMEOUT=.*/GRUB_TIMEOUT=1/' "$PASTA/etc/default/grub"
chroot "$PASTA" grub-install --target=i386-pc "$LACO" >> "$IMAGEM.log" 2>&1
chroot "$PASTA" update-grub >> "$IMAGEM.log" 2>&1
rm "$PASTA/usr/sbin/policy-rc.d"
chroot "$PASTA" apt-get clean

# Defeitos
rm -f "$PASTA"/boot/initrd.img-*
echo "# menu incompleto" > "$PASTA/boot/grub/grub.cfg"
sed -i '/^Package: proxmox-kernel-.*-pve-signed$/,/^$/s/^Status: .*/Status: install ok half-configured/' "$PASTA/var/lib/dpkg/status"
mkdir -p "$PASTA/var/lib/vz/images/101"
echo SEGREDO > "$PASTA/var/lib/vz/images/101/vm-101-disk-0.raw"
echo "disco pronto: $IMAGEM"
